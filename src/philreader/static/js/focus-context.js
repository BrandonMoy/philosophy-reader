// The three context levels under the notes (specs/004 contracts/ui-focus-view.md, panel item 3). All of it is
// interpretation: labeled, anchored to a source sentence, and never loaded without a click unless the reader has
// set a per-call limit.

import { api } from "./api.js";
import { el, formatUsd, toast } from "./dom.js";
import { lacksNotes } from "./focus-notes.js";
import { coveredRun, focusState } from "./focus-store.js";
import { app, saveSettings } from "./main.js";
import { reader } from "./reader.js";

export const LEVELS = ["paragraph", "section", "book"];
const TITLES = { paragraph: "In this paragraph", section: "In this section", book: "In the book" };
const REST_MS = 800;
const PREFETCH_RUNS = 2;

const layers = new Map();   // key -> stored layer
const states = new Map();   // key -> {estimate} | {loading} | {error} | {missing}
let seeded = null;          // the unit payload the layers were read from
let restTimer = null;
let redraw = () => {};

export function setRedraw(fn) {
  redraw = fn;
}

export function resetContext() {
  clearTimeout(restTimer);
  layers.clear();
  states.clear();
  seeded = null;
}

function seed() {
  if (seeded === reader.data) return;
  seeded = reader.data;
  for (const layer of reader.data.context || []) {
    layers.set(keyOf(layer.level, layer.first_sentence_id, layer.last_sentence_id), layer);
  }
}

const keyOf = (level, first, last) => `${level}|${first}|${last}`;

// The covered run as a first and last source sentence of the row.
export function runBounds(row, sentenceId) {
  const { ids } = coveredRun(row, sentenceId);
  const inRow = row.source.sentences.filter((s) => ids.has(s.id));
  return { first: inRow[0].id, last: inRow[inRow.length - 1].id };
}

const openLevels = () => app.settings["focus.open_levels"] || [];

function setOpen(level, open) {
  const next = LEVELS.filter((l) => (l === level ? open : openLevels().includes(l)));
  if (next.length === openLevels().length && next.every((l) => openLevels().includes(l))) return;
  app.settings["focus.open_levels"] = next;
  saveSettings({ "focus.open_levels": next });
  redraw();
}

export function openNextLevel() {
  const next = LEVELS.find((l) => !openLevels().includes(l));
  if (next) setOpen(next, true);
}

export function closeWidestLevel() {
  const widest = [...LEVELS].reverse().find((l) => openLevels().includes(l));
  if (widest) setOpen(widest, false);
}

// ---------- loading ----------

function body(level, bounds, regenerate) {
  return { level, first_sentence_id: bounds.first, last_sentence_id: bounds.last, regenerate };
}

function explain(e) {
  if (e.code === "instructions_missing") return "The instructions for this level have not been written yet.";
  if (e.code === "offline") return "This needs the network, and it is not reachable.";
  return e.message;
}

// Ask what it would cost; no model call. A stored layer comes back instead of a price.
async function price(level, bounds, regenerate = false) {
  const unitId = reader.unit.id;
  const key = keyOf(level, bounds.first, bounds.last);
  states.set(key, { asking: true });
  try {
    const res = await api.post(`/api/units/${unitId}/context/estimate`, body(level, bounds, regenerate));
    if (res.layer) {
      layers.set(key, res.layer);
      states.delete(key);
    } else {
      states.set(key, { estimate: res, regenerate });
    }
  } catch (e) {
    states.set(key, e.code === "book_material_missing" ? { missing: e.body.error } : { error: explain(e) });
  }
  redraw();
}

async function load(level, bounds) {
  const unitId = reader.unit.id;
  const key = keyOf(level, bounds.first, bounds.last);
  const { estimate, regenerate } = states.get(key) || {};
  if (!estimate) return;
  states.set(key, { loading: true });
  redraw();
  try {
    const res = await api.post(`/api/units/${unitId}/context`,
      { ...body(level, bounds, regenerate), estimate_id: estimate.estimate_id });
    layers.set(key, res.layer);
    states.delete(key);
  } catch (e) {
    if (e.code === "estimate_expired") { states.delete(key); redraw(); return; }
    states.set(key, { error: explain(e) });
  }
  redraw();
}

function focusedRun() {
  const row = reader.rows[focusState.rowIndex];
  return row && focusState.sentenceId ? runBounds(row, focusState.sentenceId) : null;
}

// The runs after the focused one, in reading order, without repeats.
function nextRuns(count) {
  const current = focusedRun();
  const seen = new Set(current ? [`${current.first}|${current.last}`] : []);
  const out = [];
  let past = false;
  for (const row of reader.rows) {
    for (const s of row.source.sentences) {
      if (s.id === focusState.sentenceId) { past = true; continue; }
      if (!past) continue;
      const bounds = runBounds(row, s.id);
      const id = `${bounds.first}|${bounds.last}`;
      if (seen.has(id)) continue;
      seen.add(id);
      out.push(bounds);
      if (out.length === count) return out;
    }
  }
  return out;
}

// Under the per-call limit only, and only after the focus has rested.
async function afterRest() {
  if (focusState.released) return;
  const current = focusedRun();
  if (!current) return;
  for (const level of openLevels().filter((l) => l !== "paragraph")) {
    const state = states.get(keyOf(level, current.first, current.last));
    if (state && state.estimate && state.estimate.auto && !state.regenerate) load(level, current);
  }
  if (!app.settings["context.prefetch"] || !app.settings["context.auto_limit_usd"]) return;
  for (const bounds of nextRuns(PREFETCH_RUNS)) {
    const key = keyOf("section", bounds.first, bounds.last);
    if (layers.has(key) || states.has(key)) continue;
    await price("section", bounds);
    const state = states.get(key);
    if (state && state.estimate && state.estimate.auto) await load("section", bounds);
  }
}

export function focusMoved() {
  clearTimeout(restTimer);
  restTimer = setTimeout(afterRest, REST_MS);
}

// ---------- the book level without enough material ----------

// The material changed: every "not enough" answer is asked again.
function forgetMissing() {
  for (const [key, state] of states) if (state.missing) states.delete(key);
  redraw();
}

function confirmSurvey(est, documentId) {
  const confirm = el("button", { class: "primary", type: "button" }, "Pre-read the contents");
  const cancel = el("button", { type: "button" }, "Cancel");
  const range = est.est_usd_high === 0 ? "no cost (already cached)"
    : `${formatUsd(est.est_usd_low)} – ${formatUsd(est.est_usd_high)}`;
  const dlg = el("div", { class: "dialog", role: "dialog", "aria-label": "Confirm cost", id: "estimate-dialog" },
    el("h2", null, "Pre-read the table of contents?"),
    el("div", { class: "panel-label" }, "Estimated cost"),
    el("p", { class: "estimate" }, range),
    el("p", { class: "muted" }, "Reads the unit titles and section headings only, once, for the book level."),
    el("div", { class: "actions" }, cancel, confirm));
  cancel.addEventListener("click", () => dlg.remove());
  confirm.addEventListener("click", async () => {
    dlg.remove();
    try {
      await api.post(`/api/documents/${documentId}/contents-survey`, { estimate_id: est.estimate_id });
      forgetMissing();
    } catch (e) { toast(explain(e)); }
  });
  document.getElementById("dialog-root").append(dlg);
  confirm.focus();
}

async function offerSurvey() {
  const documentId = reader.unit.document_id;
  try {
    confirmSurvey(await api.post(`/api/documents/${documentId}/contents-survey/estimate`), documentId);
  } catch (e) { toast(explain(e)); }
}

function missingMaterial(found) {
  if (found.units_total < 2) {
    return [el("p", { class: "muted context-missing" },
      "This document is a single unit, so there is no wider book to set it in.")];
  }
  return [el("p", { class: "muted context-missing" },
    `Too little of the book is known to say anything about it: ${found.units_read} of ${found.units_total} units `,
    "have been processed. Render more units, or let the contents be read."),
  found.has_survey ? null
    : el("button", { type: "button", class: "context-survey", onclick: offerSurvey },
      "Pre-read the contents and section titles")];
}

// ---------- drawing ----------

function anchorOf(row, sentenceId) {
  const s = row.source.sentences.find((x) => x.id === sentenceId);
  const words = row.source.text.slice(s.start, s.end).split(/\s+/);
  return `About ${s.label}: “${words.slice(0, 6).join(" ")}${words.length > 6 ? "…" : ""}”`;
}

function labelled(row, sentenceId, ...children) {
  return [el("div", { class: "panel-label interpretation" }, "Interpretation · AI-generated"),
    el("div", { class: "context-anchor muted" }, anchorOf(row, sentenceId)), ...children];
}

function paragraphBody(row, regenerate) {
  const version = row.shown_version;
  if (!version) return [el("p", { class: "muted" }, "Available once this paragraph is rendered.")];
  if (version.role_in_paragraph === null) {
    return [el("p", { class: "muted" }, "Not recorded for this rendering."),
      lacksNotes(row) ? el("button", { type: "button", class: "link context-regenerate",
        onclick: () => regenerate(row) }, "Regenerate to add") : null];
  }
  if (!version.role_in_paragraph) return [el("p", { class: "muted" }, "Nothing noted for these sentences.")];
  return labelled(row, focusState.sentenceId, el("p", { class: "context-text" }, version.role_in_paragraph));
}

function priceButton(state, level, bounds, label) {
  const { est_usd_low: low, est_usd_high: high } = state.estimate;
  return el("button", { type: "button", class: "context-load", onclick: () => load(level, bounds) },
    `${label} (≈${formatUsd((low + high) / 2)})`);
}

function callBody(level, row, bounds) {
  const key = keyOf(level, bounds.first, bounds.last);
  const layer = layers.get(key);
  const state = states.get(key);
  if (state && state.loading) return [el("p", { class: "muted context-loading" }, "Loading…")];
  if (layer && !(state && state.estimate)) {
    const drawn = level !== "book" ? null : el("p", { class: "muted context-units" }, `Draws on: ${
      layer.drawn_units.map((u) => u.title).join(", ") || "the table of contents and section titles"}`);
    return labelled(row, layer.first_sentence_id, el("p", { class: "context-text" }, layer.text), drawn,
      layer.earlier_text ? el("p", { class: "muted" }, "Made from earlier text of these sentences.") : null,
      el("button", { type: "button", class: "link context-regenerate", onclick: () => price(level, bounds, true) },
        "Regenerate"),
      state && state.error ? el("div", { class: "failed-reason" }, state.error) : null);
  }
  if (!state) {
    price(level, bounds);
    return [el("p", { class: "muted" }, "…")];
  }
  if (state.asking) return [el("p", { class: "muted" }, "…")];
  if (state.estimate) return [priceButton(state, level, bounds, state.regenerate ? "Regenerate" : "Load")];
  if (state.missing) return missingMaterial(state.missing);
  return [el("div", { class: "failed-reason" }, state.error),
    el("button", { type: "button", class: "retry", onclick: () => { states.delete(key); redraw(); } }, "Retry")];
}

export function contextSection(row, sentenceId, { regenerate }) {
  seed();
  const bounds = runBounds(row, sentenceId);
  const section = el("section", { class: "focus-context", "aria-label": "Context" });
  for (const level of LEVELS) {
    const open = openLevels().includes(level);
    const toggle = el("button", { type: "button", class: "context-toggle", "aria-expanded": String(open),
      onclick: () => setOpen(level, !openLevels().includes(level)) }, TITLES[level]);
    const box = el("div", { class: "context-level", "data-level": level }, el("h3", null, toggle));
    if (open) {
      const content = level === "paragraph" ? paragraphBody(row, regenerate)
        : callBody(level, row, bounds);
      box.append(el("div", { class: "context-body" }, ...content.filter(Boolean)));
    }
    section.append(box);
  }
  return section;
}
