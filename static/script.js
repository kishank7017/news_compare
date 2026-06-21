const form = document.getElementById("compare-form");
const input = document.getElementById("story-input");
const indianOnlyToggle = document.getElementById("indian-only-toggle");
const submitBtn = document.getElementById("submit-btn");
const statusEl = document.getElementById("status");
const resultsEl = document.getElementById("results");

const sentimentGrid = document.getElementById("sentiment-grid");
const sharedFactsList = document.getElementById("shared-facts");
const framingGrid = document.getElementById("framing-cards");
const emphasisGrid = document.getElementById("emphasis-cards");
const sourceTableBody = document.getElementById("source-table-body");

function setStatus(message, isError = false) {
  statusEl.hidden = false;
  statusEl.classList.toggle("is-error", isError);
  statusEl.innerHTML = isError
    ? message
    : `<span class="status-dot"></span> ${message}`;
}

function clearStatus() {
  statusEl.hidden = true;
  statusEl.innerHTML = "";
}

function formatDate(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return "";
  return d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

function renderSentimentGrid(sentimentList) {
  sentimentGrid.innerHTML = "";
  if (!sentimentList || sentimentList.length === 0) {
    sentimentGrid.innerHTML = `<p class="empty-note">No sentiment data returned.</p>`;
    return;
  }

  sentimentList.forEach(item => {
    const label = (item.sentiment || "neutral").toLowerCase();
    const score = Math.max(0, Math.min(100, Number(item.score) ?? 50));

    const card = document.createElement("div");
    card.className = "sentiment-card";

    card.innerHTML = `
      <div class="sentiment-card-top">
        <span class="sentiment-outlet">${item.outlet}</span>
        <span class="sentiment-pill ${label}">${label}</span>
      </div>
      <div class="spectrum-track">
        <div class="spectrum-marker" style="left: ${score}%;"></div>
      </div>
      <p class="sentiment-note">${item.note || ""}</p>
    `;

    sentimentGrid.appendChild(card);
  });
}

function renderFactList(facts) {
  sharedFactsList.innerHTML = "";
  if (!facts || facts.length === 0) {
    sharedFactsList.innerHTML = `<li class="empty-note">No clearly shared facts identified — outlets may be telling fairly different stories here.</li>`;
    return;
  }
  facts.forEach(fact => {
    const li = document.createElement("li");
    li.textContent = fact;
    sharedFactsList.appendChild(li);
  });
}

function renderNoteCards(container, notes) {
  container.innerHTML = "";
  if (!notes || notes.length === 0) {
    container.innerHTML = `<p class="empty-note">No standout differences flagged here.</p>`;
    return;
  }
  notes.forEach(note => {
    const card = document.createElement("div");
    card.className = "note-card";
    card.innerHTML = `
      <div class="note-card-outlet">${note.outlet}</div>
      <div class="note-card-text">${note.note}</div>
    `;
    container.appendChild(card);
  });
}

function renderSourceTable(outlets) {
  sourceTableBody.innerHTML = "";
  outlets.forEach(o => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td class="outlet-cell">${o.source}</td>
      <td><a href="${o.url}" target="_blank" rel="noopener noreferrer">${o.title || o.url}</a></td>
      <td class="date-cell">${formatDate(o.publishedAt)}</td>
    `;
    sourceTableBody.appendChild(tr);
  });
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const story = input.value.trim();
  if (!story) return;

  submitBtn.disabled = true;
  resultsEl.hidden = true;
  setStatus("Pulling articles and analyzing coverage…");

  try {
    const res = await fetch("/api/compare", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ story, indian_only: indianOnlyToggle.checked })
    });

    const data = await res.json();

    if (!res.ok) {
      setStatus(data.error || "Something went wrong.", true);
      return;
    }

    clearStatus();
    renderSentimentGrid(data.analysis.sentiment_analysis);
    renderFactList(data.analysis.shared_facts);
    renderNoteCards(framingGrid, data.analysis.framing_differences);
    renderNoteCards(emphasisGrid, data.analysis.emphasis);
    renderSourceTable(data.outlets);
    resultsEl.hidden = false;

  } catch (err) {
    setStatus("Couldn't reach the server. Is app.py running?", true);
  } finally {
    submitBtn.disabled = false;
  }
});