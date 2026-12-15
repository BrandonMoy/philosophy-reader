// Focus view (specs/004 US1): one source column, the covered run at full contrast, everything else dimmed.
// The column is built from the same cells as side-by-side, so marks, page markers, and terms behave alike.

import { api } from "./api.js";
import { el, formatUsd, toast } from "./dom.js";
import { coveredRun, focusRow, focusSentence, focusState, release, resetFocus, setRows, step, subscribe,
  toggleContrast } from "./focus-store.js";
import { closeWidestLevel, focusMoved, openNextLevel, resetContext } from "./focus-context.js";
import { clearWords, lacksNotes } from "./focus-notes.js";
import { buildPanel, drawPanel, goBackToOrigin } from "./focus-panel.js";
import { register } from "./keyboard.js";
import { app, saveSettings } from "./main.js";
import { extensions, focusParagraph, openStream, reader, setCurrent, toggleOverlay, updateToolbar } from "./reader.js";
import { sentenceCursor } from "./row-menu.js";

const on = () => reader.layout === "focus";
const SAVE_MS = 250;
let saveTimer = null;
let controls = null; // kept across toolbar redraws so a slider being dragged is not replaced

export function applyDimming(grid = reader.grid) {
  if (!grid) return;
  grid.style.setProperty("--dim-sentence", String(app.settings["focus.dim_sentence"]));
  grid.style.setProperty("--dim-paragraph", String(app.settings["focus.dim_paragraph"]));
}

// ---------- drawing ----------

function paint() {
  if (!on() || !reader.grid) return;
  const row = reader.rows[focusState.rowIndex];
  if (!row) return;
  const { ids } = coveredRun(row, focusState.sentenceId);
  const dimmed = !focusState.released && !focusState.fullContrast;
  reader.grid.classList.toggle("undimmed", !dimmed);
  reader.cells.forEach((cells) => {
    if (!cells) return;
    const same = cells.row.block_id === row.block_id;
    cells.wrapper.classList.toggle("para-focus", same);
    cells.wrapper.classList.toggle("para-other", !same);
    for (const span of cells.source.querySelectorAll(".sentence[data-sid]")) {
      const lit = !focusState.released && ids.has(span.dataset.sid);
      span.classList.toggle("in-run", lit);
      span.classList.toggle("active", !focusState.released && span.dataset.sid === focusState.sentenceId);
    }
  });
}

function activeSpan() {
  return reader.grid && reader.grid.querySelector(".cell.source .sentence.active");
}

function reveal() {
  const span = activeSpan();
  if (!span) return;
  const tall = span.getBoundingClientRect().height > window.innerHeight * 0.7;
  span.scrollIntoView({ block: tall ? "start" : "nearest", behavior: "auto" });
}

function remember() {
  const position = { unit_id: reader.unit.id, sentence_id: focusState.sentenceId };
  app.settings.last_position = position;
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => api.patch("/api/settings", { last_position: position }).catch(() => null), SAVE_MS);
}

function onChange(change) {
  if (!on()) return;
  const row = reader.rows[focusState.rowIndex];
  if (change.moved) {
    if (reader.current !== focusState.rowIndex) setCurrent(focusState.rowIndex, false);
    // Row actions (redo sentence) act on the rendered sentence that covers the focused one.
    const { rendered } = coveredRun(row, focusState.sentenceId);
    sentenceCursor.row = focusState.rowIndex;
    sentenceCursor.index = rendered.length ? row.shown_version.sentences.indexOf(rendered[0]) : 0;
    remember();
    focusMoved();
  }
  paint();
  drawPanel();
  if (change.moved && change.scroll) reveal();
}

subscribe(onChange);

// ---------- building, called by reader.js ----------

export function mountFocus(view, grid) {
  applyDimming(grid);
  grid.addEventListener("click", (e) => {
    if (e.target.closest("button, a, .fn-ref, .term")) return;
    const span = e.target.closest(".sentence[data-sid]");
    if (!span || !focusSentence(span.dataset.sid, { scroll: false })) return;
    if (!e.target.closest(".mark")) focusParagraph(focusState.rowIndex);
  });
  view.append(el("div", { class: "focus-layout" }, grid, buildPanel()));
}

// The sentence to show when the focus layout appears: the one already focused if the row did not change,
// else the saved position for this unit, else the first sentence.
export function openFocus(rowIndex) {
  setRows(() => reader.rows);
  const target = focusState.pending;
  focusState.pending = null;
  if (target) {
    if (target.sentenceId && focusSentence(target.sentenceId)) return;
    const at = reader.rows.findIndex((r) => r.block_id === target.blockId);
    focusRow(Math.max(0, at));
    return;
  }
  const row = reader.rows[rowIndex];
  if (focusState.sentenceId && row && row.source.sentences.some((s) => s.id === focusState.sentenceId)) {
    focusSentence(focusState.sentenceId);
    return;
  }
  const saved = app.settings.last_position;
  if (rowIndex === 0 && saved && saved.unit_id === reader.unit.id && focusSentence(saved.sentence_id)) return;
  focusRow(rowIndex, { scroll: rowIndex > 0 });
}

export { resetFocus };

// ---------- controls ----------

function slider(id, key, min, label) {
  const input = el("input", { type: "range", id, min: String(min), max: "1", step: "0.05" });
  input.value = String(app.settings[key]);
  input.addEventListener("input", () => {
    app.settings[key] = Number(input.value);
    applyDimming();
  });
  input.addEventListener("change", () => saveSettings({ [key]: Number(input.value) }));
  return el("label", { for: id }, el("span", null, label), input);
}

function toolbarControls() {
  if (!controls) {
    controls = el("details", { class: "dim-controls" }, el("summary", { class: "toggle" }, "Dimming"),
      el("div", { class: "dim-menu" },
        el("p", { class: "muted" }, "How visible the dimmed text is."),
        slider("dim-sentence", "focus.dim_sentence", 0.2, "Rest of the paragraph"),
        slider("dim-paragraph", "focus.dim_paragraph", 0.1, "Other paragraphs")));
  }
  return controls;
}

function contrast() {
  toggleContrast();
  updateToolbar();
}

// ---------- notes for rows rendered before notes existed ----------

const dismissed = new Set(); // unit ids whose offer was closed in this session

function confirmAddNotes(est, unitId) {
  const confirm = el("button", { class: "primary", type: "button" }, "Add notes");
  const cancel = el("button", { type: "button" }, "Cancel");
  const range = est.est_usd_high === 0 ? "no cost (already cached)"
    : `${formatUsd(est.est_usd_low)} – ${formatUsd(est.est_usd_high)}`;
  const dlg = el("div", { class: "dialog", role: "dialog", "aria-label": "Confirm rendering cost", id: "estimate-dialog" },
    el("h2", null, "Render these paragraphs again with notes?"),
    el("div", { class: "panel-label" }, "Estimated cost"),
    el("p", { class: "estimate" }, range),
    el("p", { class: "muted" }, `${est.chunks_total} row${est.chunks_total === 1 ? "" : "s"}. Model: ${est.model}. `,
      "Current renderings are kept as earlier versions."),
    el("div", { class: "actions" }, cancel, confirm));
  cancel.addEventListener("click", () => dlg.remove());
  confirm.addEventListener("click", async () => {
    dlg.remove();
    try {
      await api.post(`/api/units/${unitId}/add-notes`, { estimate_id: est.estimate_id });
      openStream();
    } catch (e) { toast(e.message); }
  });
  document.getElementById("dialog-root").append(dlg);
  confirm.focus();
}

async function offerNotes() {
  const unitId = reader.unit.id;
  try {
    confirmAddNotes(await api.post(`/api/units/${unitId}/add-notes/estimate`), unitId);
  } catch (e) { toast(e.message); }
}

function syncNotesCue(bar) {
  const host = bar.parentElement;
  if (!host) return;
  const count = on() ? reader.rows.filter(lacksNotes).length : 0;
  let cue = host.querySelector(".notes-cue");
  if (!count || dismissed.has(reader.unit.id)) { if (cue) cue.remove(); return; }
  if (!cue) {
    cue = el("p", { class: "notice notes-cue", role: "status" });
    bar.after(cue);
  }
  const dismiss = el("button", { type: "button", class: "link notes-dismiss",
    onclick: () => { dismissed.add(reader.unit.id); cue.remove(); } }, "Dismiss");
  cue.replaceChildren(`${count} row${count === 1 ? " was" : "s were"} rendered without notes · `,
    el("button", { type: "button", class: "link notes-add", onclick: offerNotes }, "Add notes"), " · ", dismiss);
}

extensions.push({
  decorateToolbar(bar) {
    syncNotesCue(bar);
    if (!on()) return;
    const full = el("button", { type: "button", class: "toggle", "aria-pressed": String(focusState.fullContrast),
      title: "Show everything at full contrast (d)", onclick: contrast }, "Full contrast", el("kbd", null, "d"));
    bar.append(full, toolbarControls());
  },
  registerKeys(scope) {
    if (!on()) return;
    const move = (delta) => { step(delta); focusParagraph(focusState.rowIndex); };
    register("j", "Next sentence", () => move(1), scope);
    register("ArrowDown", "Next sentence", () => move(1), scope);
    register("k", "Previous sentence", () => move(-1), scope);
    register("ArrowUp", "Previous sentence", () => move(-1), scope);
    register("d", "Full contrast on / off", contrast, scope);
    register("n", "Show or hide notes", () => toggleOverlay("notes"), scope);
    register("z", "Open the next wider context level", openNextLevel, scope);
    register("Z", "Close the widest open context level", closeWidestLevel, scope);
    register("Backspace", "Back from a cross-reference", goBackToOrigin, scope);
  },
  onRowRedrawn() {
    paint();
    drawPanel();
  },
  // Something else moved the current row (a footnote link, a return jump): focus follows it.
  onCurrentRow(i) {
    if (on() && i !== focusState.rowIndex) focusRow(i);
  },
  // Registered after every other module, so Esc reaches it only when no panel or popover was open.
  onEscape() {
    if (!on() || focusState.released) return false;
    release();
    return true;
  },
  destroy() {
    clearTimeout(saveTimer);
    clearWords();
    resetContext();
    controls = null;
    resetFocus();
  },
});
