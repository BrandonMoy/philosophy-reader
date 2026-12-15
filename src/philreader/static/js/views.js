// Background notes (FR-012) and the sentence view (FR-025), US7.
//
// Background: flagged rows get a small "ⓘ" marker; the note opens only in the side panel, labeled
// "AI-generated background". Sentence view: each source sentence sits on its own sub-row with the
// rendered sentences that cover it, built from the stored alignment, with no new rendering.

import { api } from "./api.js";
import { highlightElement } from "./alignment-hover.js";
import { el, toast } from "./dom.js";
import { register } from "./keyboard.js";
import { app, saveSettings } from "./main.js";
import { openPanel } from "./panel.js";
import { buildMarginCell, currentRow, extensions, reader, redrawRow, toggleOverlay, toolbarToggle, updateToolbar } from "./reader.js";
import { sentenceCursor } from "./row-menu.js";

const sentenceView = () => app.settings && app.settings.view_mode === "sentence";

// ---------- background ----------

export async function openBackground(row) {
  if (!row || !row.background || !row.background.available) { toast("No background was flagged for this row."); return; }
  try {
    const { note } = await api.post(`/api/chunks/${row.chunk_id}/background`, {});
    openPanel("background", row.chunk_id, (p) => {
      p.append(el("div", { class: "panel-label" }, note.label),
        el("h2", null, note.topic),
        el("div", { class: "background-note" }, note.text),
        el("p", { class: "muted" }, "Background is kept apart from the rendering and never changes it."));
    });
  } catch (e) { toast(e.message); }
}

// ---------- sentence view ----------

function buildSentenceRows(row, idx, wrapper) {
  if (!sentenceView() || !row.shown_version) return false;
  const v = row.shown_version;
  const order = new Map(row.source.sentences.map((s, i) => [s.id, i]));
  const firstCover = (rs) => Math.min(...rs.covers.map((c) => order.get(c)));
  const shownAt = new Map(); // source index -> rendered sentences first shown there
  for (const rs of v.sentences) {
    const k = firstCover(rs);
    if (!shownAt.has(k)) shownAt.set(k, []);
    shownAt.get(k).push(rs);
  }
  const labelOf = new Map(row.source.sentences.map((s) => [s.id, s.label]));
  row.source.sentences.forEach((s, k) => {
    const sub = el("div", { class: `sentence-row${k === 0 ? " first-of-chunk" : ""}`, "data-chunk-row": idx });
    const margin = k === 0 ? buildMarginCell(row, idx) : el("div", { class: "cell margin", "data-row": idx });
    const src = el("div", { class: "cell source", "data-row": idx });
    const span = el("span", { class: "sentence", "data-sid": s.id, "data-label": s.label });
    span.append(document.createTextNode(row.source.text.slice(s.start, s.end)));
    src.append(span);
    const ren = el("div", { class: "cell rendering", "data-row": idx });
    const here = shownAt.get(k) || [];
    for (const rs of here) {
      const r = el("span", { class: `sentence${rs.covers.length > 1 ? " multi-bracket" : ""}`, "data-rid": rs.id,
        title: rs.covers.length > 1 ? `Covers ${rs.covers.map((c) => labelOf.get(c)).join(", ")}` : null });
      r.append(document.createTextNode(rs.text));
      ren.append(r, " ");
    }
    for (const ext of extensions) if (ext.decorateVersion) ext.decorateVersion(row, v, ren);
    if (!here.length) {
      const earlier = v.sentences.find((rs) => rs.covers.includes(s.id));
      const from = earlier ? labelOf.get(earlier.covers.slice().sort((a, b) => order.get(a) - order.get(b))[0]) : null;
      ren.append(el("span", { class: "muted" }, from ? `(continued from ${from})` : "(not covered)"));
    }
    sub.append(margin, src, ren);
    wrapper.append(sub);
  });
  return true;
}

async function toggleView() {
  await saveSettings({ view_mode: sentenceView() ? "paragraph" : "sentence" });
  for (let i = 0; i < reader.rows.length; i++) redrawRow(i);
  updateToolbar();
}

// ---------- J/K sentence stepping (keyboard equivalent of hover) ----------

function stepSentence(delta) {
  const i = reader.current;
  const cells = reader.cells[i];
  if (!cells) return;
  const rendered = [...cells.rendering.querySelectorAll(".sentence[data-rid]")];
  if (!rendered.length) return;
  if (sentenceCursor.row !== i) {
    sentenceCursor.row = i;
    sentenceCursor.index = 0;
  } else {
    sentenceCursor.index = Math.max(0, Math.min(rendered.length - 1, sentenceCursor.index + delta));
  }
  const target = rendered[sentenceCursor.index];
  highlightElement(target);
  target.scrollIntoView({ block: "nearest" });
}

extensions.push({
  buildRow: buildSentenceRows,
  decorateToolbar(bar) {
    if (reader.layout !== "side_by_side") return;
    bar.append(toolbarToggle("Sentence view", "v", sentenceView(), toggleView));
  },
  buildControls(row, idx, cell, box) {
    if (!row.background || !row.background.available) return;
    const b = el("button", { type: "button", class: "bg-marker", title: `Background: ${row.background.topic} (b)`,
      "aria-label": `Background note: ${row.background.topic}` }, "ⓘ");
    b.addEventListener("click", () => openBackground(row));
    box.append(b);
  },
  registerKeys(scope) {
    register("b", "Open background note for the current row", () => openBackground(currentRow()), scope);
    register("3", "Toggle background markers", () => toggleOverlay("background"), scope);
    if (reader.layout !== "side_by_side") return;
    register("v", "Toggle paragraph / sentence view", toggleView, scope);
    register("J", "Next sentence in the current row", () => stepSentence(1), scope);
    register("K", "Previous sentence in the current row", () => stepSentence(-1), scope);
  },
  onCurrentRow() { sentenceCursor.row = -1; },
});
