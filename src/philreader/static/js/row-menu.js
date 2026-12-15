// Per-row controls (FR-029-032): regenerate with presets or a hint, regenerate one sentence,
// version arrows, sentence-by-sentence edit, copy with the AI note. Every action appends a version.

import { api } from "./api.js";
import { openResults } from "./checks.js";
import { clear, el, toast } from "./dom.js";
import { register } from "./keyboard.js";
import { currentRow, extensions, openStream, reader, redrawRow } from "./reader.js";

const PRESETS = [
  ["", "Fresh variant (no preset)"],
  ["more_literal", "More literal"],
  ["simpler", "Simpler"],
  ["keep_terms", "Keep more original terms"],
];
const versionCache = new Map(); // chunk_id -> [versions]
export const sentenceCursor = { row: -1, index: 0 }; // J/K stepping (views.js) sets this

function rowIndex(row) {
  return reader.rows.findIndex((r) => r.chunk_id === row.chunk_id);
}

function markPending(row) {
  row.status = "pending";
  row.failure_reason = null;
  row.regenerate_error = null;
  redrawRow(rowIndex(row));
}

async function versions(row) {
  if (!versionCache.has(row.chunk_id)) versionCache.set(row.chunk_id, await api.get(`/api/chunks/${row.chunk_id}/versions`));
  return versionCache.get(row.chunk_id);
}

async function stepVersion(row, delta) {
  if (!row || !row.shown_version) return;
  const list = await versions(row);
  const i = list.findIndex((v) => v.id === row.shown_version.id);
  const j = i + delta;
  if (j < 0 || j >= list.length) return;
  try {
    await api.put(`/api/chunks/${row.chunk_id}/shown-version`, { version_id: list[j].id });
    row.shown_version = await api.get(`/api/chunks/${row.chunk_id}/versions/${list[j].id}`);
    row.status = "ready";
    redrawRow(rowIndex(row));
  } catch (e) { toast(e.message); }
}

function versionPosition(row) {
  const v = row.shown_version;
  const list = versionCache.get(row.chunk_id);
  const n = list ? list.findIndex((x) => x.id === v.id) + 1 : v.seq;
  return [n || v.seq, list ? list.length : v.count];
}

function openRegenerate(row) {
  if (!row || row.status === "pending" || row.status === "streaming") return;
  const root = document.getElementById("dialog-root");
  const radios = PRESETS.map(([value, label], i) => el("label", { class: "preset" },
    el("input", { type: "radio", name: "preset", value, checked: i === 0 }), " ", label));
  const hint = el("textarea", { name: "hint", maxlength: "500", placeholder: "Optional style request, e.g. “shorter sentences” (style only; fidelity rules always apply)" });
  const go = el("button", { type: "submit", class: "primary" }, "Regenerate");
  const cancel = el("button", { type: "button" }, "Cancel");
  const form = el("form", { class: "dialog", id: "regenerate-dialog", role: "dialog", "aria-label": "Regenerate row" },
    el("h2", null, "Regenerate this row"), ...radios, el("label", null, "Custom hint", hint),
    el("div", { class: "actions" }, cancel, go));
  cancel.addEventListener("click", () => form.remove());
  form.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && e.target.tagName !== "BUTTON") { e.preventDefault(); form.requestSubmit(); }
  });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(form);
    const body = {};
    if (fd.get("preset")) body.preset = fd.get("preset");
    if (String(fd.get("hint") || "").trim()) body.hint = String(fd.get("hint")).trim();
    form.remove();
    await regenerate(row, body);
  });
  root.append(form);
  radios[0].querySelector("input").focus();
}

async function regenerate(row, body) {
  try {
    const res = await api.post(`/api/chunks/${row.chunk_id}/regenerate`, body);
    versionCache.delete(row.chunk_id);
    markPending(row);
    toast(`Regenerating (about $${Number(res.est_usd).toFixed(3)})…`);
    openStream();
  } catch (e) { toast(e.message); }
}

export function regenerateRow(row) { return regenerate(row, {}); }

async function regenerateSentence(row) {
  if (!row || !row.shown_version) return;
  const idx = sentenceCursor.row === rowIndex(row) ? sentenceCursor.index : 0;
  const s = row.shown_version.sentences[Math.min(idx, row.shown_version.sentences.length - 1)];
  try {
    await api.post(`/api/chunks/${row.chunk_id}/sentences/${s.id}/regenerate`, {});
    versionCache.delete(row.chunk_id);
    markPending(row);
    openStream();
  } catch (e) { toast(e.message); }
}

function openEditor(row) {
  if (!row || !row.shown_version) return;
  const root = document.getElementById("dialog-root");
  const fields = row.shown_version.sentences.map((s, i) =>
    el("label", null, `Sentence ${i + 1}`, el("textarea", { "data-rid": s.id }, s.text)));
  const save = el("button", { type: "submit", class: "primary" }, "Save as new version");
  const cancel = el("button", { type: "button" }, "Cancel");
  const form = el("form", { class: "dialog form", id: "edit-dialog", role: "dialog", "aria-label": "Edit rendering" },
    el("h2", null, "Edit this rendering"),
    el("p", { class: "muted" }, "Each sentence keeps its alignment to the source. Earlier versions are kept."),
    ...fields, el("div", { class: "actions" }, cancel, save));
  cancel.addEventListener("click", () => form.remove());
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const edits = [...form.querySelectorAll("textarea")].map((t) => ({ rendered_sentence_id: t.dataset.rid, text: t.value }))
      .filter((x, i) => x.text !== row.shown_version.sentences[i].text);
    if (!edits.length) { form.remove(); return; }
    try {
      const res = await api.post(`/api/chunks/${row.chunk_id}/versions`, { based_on_version_id: row.shown_version.id, sentence_edits: edits });
      versionCache.delete(row.chunk_id);
      row.shown_version = res.version;
      row.status = "ready";
      form.remove();
      redrawRow(rowIndex(row));
    } catch (err) { toast(err.message); }
  });
  root.append(form);
  form.querySelector("textarea").focus();
}

async function copyRow(row) {
  if (!row || !row.shown_version) return;
  try {
    const { text } = await api.get(`/api/chunks/${row.chunk_id}/copy-text?version_id=${row.shown_version.id}`);
    try {
      await navigator.clipboard.writeText(text);
    } catch (e) {
      const ta = el("textarea", null, text);
      document.body.append(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    window.__prLastCopy = text;
    toast("Copied (with the AI-generated note).");
  } catch (e) { toast(e.message); }
}

function buildControls(row, idx, cell, box) {
  if (row.status === "none" && !row.shown_version) return;
  const menu = el("div", { class: "row-menu", role: "group", "aria-label": `Row ${idx + 1} actions` });
  if (row.shown_version && versionPosition(row)[1] > 1) {
    const [n, total] = versionPosition(row);
    const prev = el("button", { type: "button", class: "prev", "aria-label": "Previous version", disabled: n <= 1 }, "‹");
    const next = el("button", { type: "button", class: "next", "aria-label": "Next version", disabled: n >= total }, "›");
    prev.addEventListener("click", () => stepVersion(row, -1));
    next.addEventListener("click", () => stepVersion(row, 1));
    menu.append(el("span", { class: "version-nav" }, prev, " ", el("span", { class: "count" }, `${n}/${total}`), " ", next));
  }
  const busy = row.status === "pending" || row.status === "streaming";
  const btn = (cls, label, fn, title) => {
    const b = el("button", { type: "button", class: cls, title, disabled: busy }, label);
    b.addEventListener("click", () => fn(row));
    return b;
  };
  menu.append(btn("regenerate", "Regenerate", openRegenerate, "Regenerate (r)"));
  if (row.shown_version) {
    menu.append(btn("regen-sentence", "Redo sentence", regenerateSentence, "Regenerate current sentence (s)"),
      btn("edit", "Edit", openEditor, "Edit (e)"), btn("copy", "Copy", copyRow, "Copy with AI note (c)"),
      btn("check-results", "Check results", openResults, "Check results (i)"));
  }
  box.append(menu);
}

extensions.push({
  buildControls,
  registerKeys(scope) {
    register("r", "Regenerate current row (preset or hint)", () => openRegenerate(currentRow()), scope);
    register("s", "Regenerate current sentence", () => regenerateSentence(currentRow()), scope);
    register("[", "Previous version of current row", () => stepVersion(currentRow(), -1), scope);
    register("]", "Next version of current row", () => stepVersion(currentRow(), 1), scope);
    register("e", "Edit current row", () => openEditor(currentRow()), scope);
    register("c", "Copy current rendering (with AI note)", () => copyRow(currentRow()), scope);
  },
  onEvent(ev) {
    if (ev.type === "chunk_ready") versionCache.delete(ev.chunk_id);
    return false;
  },
  destroy() { versionCache.clear(); },
});

export { clear };
