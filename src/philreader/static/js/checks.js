// Rendering checks in the reading view (specs/003 contracts/ui-checks.md): the margin flag, inline glosses,
// reading marks and ambiguity notes, the check results panel, and the offer to render failing rows again.
// All text goes in through textContent or attributes. Glosses are drawn by CSS from an attribute, so they are
// never part of the rendering's text, a selection, or a copy.

import { api } from "./api.js";
import { el, formatUsd, toast } from "./dom.js";
import { register } from "./keyboard.js";
import { openPanel } from "./panel.js";
import { currentRow, extensions, openStream, reader, toggleOverlay, updateToolbar } from "./reader.js";

export const FLAGS = {
  too_close: "Too close to source", missing_gloss: "Missing gloss", term_changed: "Term changed",
  unmarked_reading: "Unmarked guess", unverified: "Unverified",
};
const dismissed = new Set(); // unit ids whose offer was closed in this session
let popover = null;
let refreshTimer = null;

// ---------- popover ----------

function hidePopover() {
  if (!popover || popover.hidden) return false;
  popover.hidden = true;
  return true;
}

function attachPopover(node, lines) {
  const show = () => {
    if (!popover) {
      popover = el("div", { class: "mark-popover", role: "tooltip", id: "check-popover", hidden: "" });
      document.body.append(popover);
    }
    popover.replaceChildren(...lines.map((line) => el("div", null, line)));
    popover.hidden = false;
    const r = node.getBoundingClientRect();
    popover.style.left = `${Math.max(8, Math.min(window.innerWidth - popover.offsetWidth - 8, r.left))}px`;
    popover.style.top = `${r.bottom + 6 + window.scrollY}px`;
    node.setAttribute("aria-describedby", "check-popover");
  };
  node.addEventListener("mouseenter", show);
  node.addEventListener("focus", show);
  node.addEventListener("mouseleave", hidePopover);
  node.addEventListener("blur", hidePopover);
}

// ---------- glosses, readings, notes ----------

function position(root, offset, after) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let pos = 0;
  let node;
  while ((node = walker.nextNode())) {
    const len = node.nodeValue.length;
    if (after ? offset <= pos + len : offset < pos + len) return [node, offset - pos];
    pos += len;
  }
  return null;
}

// A collapsed range after the word, outside a term element that ends there.
function pointAfter(span, end) {
  const at = position(span, end, true);
  if (!at) return null;
  let [node, offset] = at;
  const range = document.createRange();
  if (offset === node.nodeValue.length && node.parentNode !== span) {
    let outer = node.parentNode;
    while (outer.parentNode !== span) outer = outer.parentNode;
    range.setStartAfter(outer);
  } else range.setStart(node, offset);
  range.collapse(true);
  return range;
}

function wrapReading(span, r) {
  const a = position(span, r.r_start, false);
  const b = position(span, r.r_end, true);
  if (!a || !b) return;
  const range = document.createRange();
  range.setStart(a[0], a[1]);
  range.setEnd(b[0], b[1]);
  // A word that only partly covers a term element is marked over the whole element, which keeps the term intact.
  if (a[0] !== b[0]) {
    if (a[0].parentNode !== span) range.setStartBefore(a[0].parentNode);
    if (b[0].parentNode !== span) range.setEndAfter(b[0].parentNode);
  }
  const text = `Source has '${r.source}'; read as '${r.read_as}' · AI-inferred`;
  const mark = el("span", { class: "reading-mark", tabindex: "0", "aria-label": text });
  mark.append(range.extractContents());
  range.insertNode(mark);
  attachPopover(mark, [text]);
}

function decorateVersion(row, version, container) {
  for (const span of container.querySelectorAll(".sentence[data-rid]")) {
    const here = (items) => (items || []).filter((x) => x.rendered_sentence_id === span.dataset.rid);
    for (const r of here(version.readings)) wrapReading(span, r);
    // From the end, so that earlier positions stay where they are.
    const after = [
      ...here(version.ambiguities).map((x) => ({ end: x.r_end, order: 1, node: () => {
        const label = `AI-generated interpretation: ${x.note}`;
        const node = el("span", { class: "ambiguity", tabindex: "0", "aria-label": label });
        attachPopover(node, ["AI-generated interpretation", x.note]);
        return node;
      } })),
      ...here(version.glosses).map((x) => ({ end: x.r_end, order: 0, node: () => {
        const label = `${x.source === "glossary_user" ? "Your gloss" : "AI-generated gloss"}: ${x.text}`;
        return el("span", { class: "gloss", "data-gloss": x.text, "aria-label": label, title: label });
      } })),
    ].sort((a, b) => b.end - a.end || b.order - a.order);
    for (const item of after) {
      const range = pointAfter(span, item.end);
      if (range) range.insertNode(item.node());
    }
  }
}

// Side-by-side: an ambiguity note is marked after its source words (spec 004). Focus view lists it in the panel.
function decorateSourceCell(row, cell, ctx) {
  if (reader.layout !== "side_by_side" || (ctx && ctx.original)) return;
  const notes = (row.shown_version && row.shown_version.notes) || [];
  for (const note of notes.filter((n) => n.kind === "ambiguity" && n.end !== null).sort((a, b) => b.end - a.end)) {
    const at = position(cell, note.end, true);
    if (!at) continue;
    const range = document.createRange();
    range.setStart(at[0], at[1]);
    range.collapse(true);
    const node = el("span", { class: "ambiguity", tabindex: "0", "aria-label": `AI-generated interpretation: ${note.text}` });
    attachPopover(node, ["AI-generated interpretation", note.text]);
    range.insertNode(node);
  }
}

// ---------- flag ----------

function decorateMarginCell(row, idx, cell) {
  const quality = row.shown_version && row.shown_version.quality;
  if (!quality || !quality.flags.length) return;
  const wording = quality.flags.map((f) => FLAGS[f] || f);
  const flag = el("span", { class: "check-flag", tabindex: "0", role: "img",
    "aria-label": `Failed checks: ${wording.join(", ")}` });
  attachPopover(flag, wording);
  cell.append(flag);
}

// ---------- results panel ----------

function list(title, items) {
  if (!items.length) return [];
  return [el("h3", null, title), el("ul", null, items.map((item) => el("li", null, item)))];
}

const percent = (value) => `${Math.round(value * 100)}%`;
const WAIVERS = { very_short: "not judged: the paragraph is very short",
  mostly_protected: "not judged: the paragraph is mostly terms and names" };

function buildResults(p, q, versionId) {
  p.append(el("div", { class: "panel-label" }, "This row"), el("h2", null, "Check results"));
  p.append(el("p", null, q.flags.length ? q.flags.map((f) => FLAGS[f] || f).join(", ") : "No check failed."));
  const overlap = q.waiver ? WAIVERS[q.waiver] || q.waiver
    : q.overlap === null ? "not measured" : `${percent(q.overlap)} (limit ${percent(q.overlap_threshold)})`;
  p.append(el("dl", { class: "kv" },
    el("dt", null, "Overlap with the source"), el("dd", null, overlap),
    el("dt", null, "Length"), el("dd", null, q.length_ratio === null ? "not measured"
      : `${q.length_ratio.toFixed(2)} × the source`)));
  p.append(
    ...list("Missing glosses", q.missing_glosses.map((m) => m.word)),
    ...list("Term violations", q.violations.map((v) => (v.found
      ? `expected “${v.expected}”, found “${v.found}”` : `“${v.expected}” is missing`))),
    ...list("Unmarked guesses", q.unreported_reading.map((u) => u.source)),
    ...list("Used in their ordinary sense", q.ordinary_sense),
    ...list("Declared not foreign", q.not_foreign),
    ...list("Entries with no gloss text", q.unglossed_entries));
  if (q.covers_uncertain) p.append(el("p", { class: "muted" }, "Covers source text that is uncertain."));
  const earlier = q.attempts.filter((a) => a.version_id !== versionId);
  p.append(el("h3", null, "Earlier attempts"));
  if (!earlier.length) p.append(el("p", { class: "muted" }, "None."));
  else {
    p.append(el("ul", null, earlier.map((a) => el("li", null,
      `Version ${a.seq}: ${a.flags.length ? a.flags.map((f) => FLAGS[f] || f).join(", ") : "no check failed"}`))));
  }
}

export async function openResults(row) {
  if (!row || !row.shown_version) return;
  const versionId = row.shown_version.id;
  try {
    const q = await api.get(`/api/versions/${versionId}/quality`);
    openPanel("checks", row.chunk_id, (p) => buildResults(p, q, versionId));
  } catch (e) { toast(e.message); }
}

// ---------- offer to render failing rows again ----------

function confirmRerender(est, unitId) {
  const root = document.getElementById("dialog-root");
  const confirm = el("button", { class: "primary", type: "button" }, "Render again");
  const cancel = el("button", { type: "button" }, "Cancel");
  const range = est.est_usd_high === 0 ? "no cost (already cached)"
    : `${formatUsd(est.est_usd_low)} – ${formatUsd(est.est_usd_high)}`;
  const dlg = el("div", { class: "dialog", role: "dialog", "aria-label": "Confirm rendering cost", id: "estimate-dialog" },
    el("h2", null, "Render the failing rows again?"),
    el("div", { class: "panel-label" }, "Estimated cost"),
    el("p", { class: "estimate" }, range),
    el("p", { class: "muted" }, `${est.rows} row${est.rows === 1 ? "" : "s"}. Model: ${est.model}. `,
      "Current renderings are kept as earlier versions."),
    el("div", { class: "actions" }, cancel, confirm));
  cancel.addEventListener("click", () => dlg.remove());
  confirm.addEventListener("click", async () => {
    dlg.remove();
    try {
      await api.post(`/api/units/${unitId}/rerender-failed`, { estimate_id: est.estimate_id });
      openStream();
    } catch (e) { toast(e.message); }
  });
  root.append(dlg);
  confirm.focus();
}

async function offerRerender() {
  const unitId = reader.unit.id;
  try {
    confirmRerender(await api.post(`/api/units/${unitId}/rerender-failed/estimate`), unitId);
  } catch (e) { toast(e.message); }
}

function syncFailedCue(bar) {
  const host = bar.parentElement;
  if (!host) return;
  const count = (reader.data && reader.data.failed_count) || 0;
  let cue = host.querySelector(".failed-cue");
  if (!count || dismissed.has(reader.unit.id)) { if (cue) cue.remove(); return; }
  if (!cue) {
    cue = el("p", { class: "notice failed-cue", role: "status" });
    bar.after(cue);
  }
  const dismiss = el("button", { type: "button", class: "link failed-dismiss" }, "Dismiss");
  dismiss.addEventListener("click", () => { dismissed.add(reader.unit.id); cue.remove(); });
  cue.replaceChildren(`${count} paragraph${count === 1 ? "" : "s"} failed checks · `,
    el("button", { type: "button", class: "link failed-rerender", onclick: offerRerender }, "Render again"),
    " · ", dismiss);
}

// The count changes as rows are rendered; it is read again from the server.
function refreshCount() {
  clearTimeout(refreshTimer);
  refreshTimer = setTimeout(async () => {
    if (!reader.unit || !reader.data) return;
    const unitId = reader.unit.id;
    try {
      const data = await api.get(`/api/units/${unitId}`);
      if (reader.unit.id !== unitId) return;
      reader.data.failed_count = data.failed_count;
      updateToolbar();
    } catch (e) { /* the next event or reload reads it */ }
  }, 300);
}

extensions.push({
  decorateSourceCell,
  decorateVersion,
  decorateMarginCell,
  decorateToolbar: syncFailedCue,
  registerKeys(scope) {
    register("6", "Toggle glosses and notes", () => toggleOverlay("glosses"), scope);
    register("7", "Toggle check flags", () => toggleOverlay("flags"), scope);
    register("i", "Check results for the current row", () => openResults(currentRow()), scope);
  },
  onEvent(ev) {
    if (ev.type === "chunk_ready") refreshCount();
    return false;
  },
  onEscape() { return hidePopover(); },
  destroy() { hidePopover(); clearTimeout(refreshTimer); },
});
