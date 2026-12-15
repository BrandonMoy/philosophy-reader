// Self-test mode (001 FR-026, US5; called "Focus mode" until spec 004), side-by-side only: every rendering hides behind a same-width "Reveal (Space)" placeholder;
// revealing shows one row and its role note. Optional self-check (SC-007, R15.5) asks "Got the main
// claim?" before and after the reveal; while that prompt shows, 1-3 answer it instead of toggling overlays.

import { api } from "./api.js";
import { el, toast } from "./dom.js";
import { register, setInterceptor } from "./keyboard.js";
import { app, saveSettings } from "./main.js";
import { currentRow, extensions, reader, redrawRow, toolbarToggle, updateToolbar } from "./reader.js";

const revealed = new Set();      // chunk ids revealed in this focus session
const pendingBefore = new Map(); // chunk id -> before answer (awaiting the after answer)
const ANSWERS = { 1: "yes", 2: "partly", 3: "no" };

const focusOn = () => reader.layout === "side_by_side" && !!(app.settings && app.settings.focus_mode);
const selfCheckOn = () => !!(app.settings && app.settings.self_check);

function idxOf(row) {
  return reader.rows.findIndex((r) => r.chunk_id === row.chunk_id);
}

function reveal(row, before) {
  if (!row || revealed.has(row.chunk_id)) return;
  revealed.add(row.chunk_id);
  if (before && row.shown_version) pendingBefore.set(row.chunk_id, before);
  redrawRow(idxOf(row));
}

async function answerAfter(row, after) {
  const before = pendingBefore.get(row.chunk_id);
  pendingBefore.delete(row.chunk_id);
  redrawRow(idxOf(row));
  try {
    await api.post(`/api/chunks/${row.chunk_id}/self-check`, { rendering_version_id: row.shown_version.id, before, after });
  } catch (e) { toast(e.message); }
}

function prompt(text) {
  return el("span", { class: "self-check", role: "group", "aria-label": "Self-check" },
    `${text} `, el("kbd", null, "1"), " yes · ", el("kbd", null, "2"), " partly · ", el("kbd", null, "3"), " no");
}

function replaceRenderingCell(row, idx, cell) {
  if (!focusOn() || revealed.has(row.chunk_id) || (!row.shown_version && row.status !== "streaming")) return false;
  const ph = el("button", { type: "button", class: "reveal-placeholder", "aria-label": `Reveal row ${idx + 1}` }, "Reveal (Space)");
  if (selfCheckOn() && row.shown_version) ph.append(el("br"), prompt("Got the main claim?"));
  ph.addEventListener("click", () => reveal(row, null));
  cell.append(ph);
  return true;
}

function decorateRenderingCell(row, idx, cell) {
  if (focusOn() && pendingBefore.has(row.chunk_id)) cell.append(prompt("And now — got the main claim?"));
}

// 1-3 answer the self-check prompt of the current row instead of toggling overlays.
function interceptor(e, key) {
  if (!focusOn() || !selfCheckOn() || !ANSWERS[key]) return false;
  const row = currentRow();
  if (!row || !row.shown_version) return false;
  if (pendingBefore.has(row.chunk_id)) {
    answerAfter(row, ANSWERS[key]);
    return true;
  }
  if (!revealed.has(row.chunk_id)) {
    reveal(row, ANSWERS[key]);
    return true;
  }
  return false;
}

async function toggleFocus() {
  revealed.clear();
  pendingBefore.clear();
  await saveSettings({ focus_mode: !app.settings.focus_mode });
  for (let i = 0; i < reader.rows.length; i++) redrawRow(i);
  updateToolbar();
}

extensions.push({
  replaceRenderingCell,
  decorateRenderingCell,
  decorateToolbar(bar) {
    if (reader.layout !== "side_by_side") return;
    bar.append(toolbarToggle("Self-test mode", "f", focusOn(), toggleFocus));
  },
  registerKeys(scope) {
    setInterceptor(interceptor);
    if (reader.layout !== "side_by_side") return;
    register("f", "Toggle self-test mode (hide renderings)", toggleFocus, scope);
    register("Space", "Reveal current row (self-test mode)", () => {
      const row = currentRow();
      if (!focusOn() || !row) return;
      if (pendingBefore.has(row.chunk_id)) { pendingBefore.delete(row.chunk_id); redrawRow(idxOf(row)); return; }
      reveal(row, null); // skipping the self-check records nothing
    }, scope);
  },
  destroy() {
    revealed.clear();
    pendingBefore.clear();
    setInterceptor(null);
  },
});
