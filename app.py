import os
import re
import json
import requests
from flask import Flask, render_template, request, jsonify
from google import genai
from dotenv import load_dotenv

# --------------------------------------------------------------------------
# Loads NEWS_API_KEY and GEMINI_API_KEY from a .env file in this folder.
# Requires: pip install -r requirements.txt
# --------------------------------------------------------------------------
load_dotenv()

NEWS_API_KEY = os.environ["NEWS_API_KEY"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]

NUM_OUTLETS = 6          # how many distinct outlets to compare
MIN_CONTENT_CHARS = 60   # skip articles with barely any text (dead links, paywalled stubs, etc.)

# NewsAPI's `domains` param restricts results to specific websites, regardless
# of how the source is categorized in NewsAPI's own directory. This is a
# starting list of major Indian outlets across the political/editorial
# spectrum — add or remove domains as you like.
INDIAN_NEWS_DOMAINS = [
    "timesofindia.indiatimes.com",
    "ndtv.com",
    "thehindu.com",
    "hindustantimes.com",
    "indianexpress.com",
    "news18.com",
    "livemint.com",
    "deccanherald.com",
    "indiatoday.in",
    "business-standard.com",
    "financialexpress.com",
    "theprint.in",
    "scroll.in",
    "thewire.in",
    "zeenews.india.com",
    "republicworld.com",
    "freepressjournal.in",
]

app = Flask(__name__)
client = genai.Client(api_key=GEMINI_API_KEY)


def fetch_articles(story_query: str, indian_only: bool = False) -> list[dict]:
    """Fetch recent articles about a story from NewsAPI.

    When indian_only is True, results are restricted to INDIAN_NEWS_DOMAINS
    via NewsAPI's `domains` filter, so only those outlets are considered.
    """
    url = "https://newsapi.org/v2/everything"
    params = {
        "q": story_query,
        "language": "en",
        "sortBy": "relevancy",   # relevancy > publishedAt — we want the *same* story, not just recent noise
        "pageSize": 50,
        "apiKey": NEWS_API_KEY
    }
    if indian_only:
        params["domains"] = ",".join(INDIAN_NEWS_DOMAINS)

    response = requests.get(url, params=params, timeout=15)
    response.raise_for_status()
    return response.json().get("articles", [])


def pick_distinct_outlets(articles: list[dict], n: int) -> list[dict]:
    """Pick up to n articles from n *different* outlets with enough text to compare."""
    seen_sources = set()
    selected = []
    for article in articles:
        source_name = article.get("source", {}).get("name")
        text_sample = (article.get("content") or "") + (article.get("description") or "")

        if not source_name or source_name in seen_sources:
            continue
        if len(text_sample) < MIN_CONTENT_CHARS:
            continue

        seen_sources.add(source_name)
        selected.append(article)

        if len(selected) >= n:
            break

    return selected


def build_comparison_prompt(story_query: str, articles: list[dict]) -> str:
    """
    Ask the model to return structured JSON (not freeform markdown) so the
    frontend can render distinct cards instead of one wall of text.
    """
    article_blocks = []
    for article in articles:
        source = article["source"]["name"]
        title = article.get("title", "")
        snippet = f"{article.get('description', '')} {article.get('content', '')}".strip()
        article_blocks.append(f"--- Source: {source} ---\nTitle: {title}\nExcerpt: {snippet}\n")

    joined_articles = "\n".join(article_blocks)

    return f"""
You are analyzing how different news outlets cover the same story: "{story_query}"

Below are excerpts from {len(articles)} outlets. Excerpts are short (truncated by the
news API), so base your analysis on framing, word choice, and what each outlet
leads with — not on subtle details.

{joined_articles}

Respond with ONLY valid JSON (no markdown fences, no commentary) matching exactly
this shape:

{{
  "sentiment_analysis": [
    {{
      "outlet": "Outlet Name",
      "sentiment": "positive | negative | neutral | mixed",
      "score": 0-100,
      "note": "one short sentence on WHY — what wording or angle signals this tone"
    }}
  ],
  "shared_facts": ["fact every outlet agrees on", "..."],
  "framing_differences": [
    {{"outlet": "Outlet Name", "note": "how its tone/framing differs from the others"}}
  ],
  "emphasis": [
    {{"outlet": "Outlet Name", "note": "what it leads with or downplays compared to others"}}
  ]
}}

Sentiment guidance:
- Judge the outlet's tone TOWARD THE SUBJECT OF THE STORY, not toward news in general.
- "score": 0 = very negative, 50 = strictly neutral/factual, 100 = very positive.
- Use "mixed" when an outlet shows both clearly positive and clearly negative framing.
- Include one sentiment entry for every outlet provided above — no skipping.

Only include an outlet in framing_differences or emphasis if there's a real,
specific difference worth noting — don't pad the list.
"""


def parse_llm_json(raw_text: str) -> dict:
    """Strip any accidental markdown fences and parse the model's JSON output."""
    cleaned = re.sub(r"^```json|```$", "", raw_text.strip(), flags=re.MULTILINE).strip()
    return json.loads(cleaned)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/compare", methods=["POST"])
def compare():
    payload = request.get_json(silent=True) or {}
    story_query = (payload.get("story") or "").strip()
    indian_only = bool(payload.get("indian_only", True))  # default to Indian outlets

    if not story_query:
        return jsonify({"error": "Enter a story or topic to compare."}), 400

    try:
        all_articles = fetch_articles(story_query, indian_only=indian_only)
    except requests.RequestException as e:
        return jsonify({"error": f"Couldn't reach NewsAPI: {e}"}), 502

    if not all_articles:
        scope_note = "Indian outlets" if indian_only else "any outlet"
        return jsonify({
            "error": f"No articles found for that story among {scope_note}. "
                     "Try a different query, or turn off 'Indian outlets only'."
        }), 404

    outlets = pick_distinct_outlets(all_articles, NUM_OUTLETS)

    if len(outlets) < 2:
        scope_note = " among Indian outlets" if indian_only else ""
        return jsonify({
            "error": f"Only found {len(outlets)} outlet(s) with enough text to compare{scope_note}. "
                     "Try a bigger story, or turn off 'Indian outlets only'."
        }), 404

    prompt = build_comparison_prompt(story_query, outlets)

    try:
        llm_response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt
        )
        analysis = parse_llm_json(llm_response.text)
    except Exception as e:
        return jsonify({"error": f"Couldn't generate or parse the comparison: {e}"}), 502

    outlet_list = [
        {
            "source": a["source"]["name"],
            "title": a.get("title", ""),
            "url": a.get("url", ""),
            "publishedAt": a.get("publishedAt", "")
        }
        for a in outlets
    ]

    return jsonify({"story": story_query, "outlets": outlet_list, "analysis": analysis})


if __name__ == "__main__":
    app.run(debug=True, port=5000)