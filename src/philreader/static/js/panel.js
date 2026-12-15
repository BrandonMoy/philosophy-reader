// Right-hand side panel: glossary entries (US2), original page images (US6), background
// notes (US7). Term underlines in renderings and exact-source highlighting (FR-016, FR-020).

import { api } from "./api.js";
import { clear, el, toast } from "./dom.js";
import { register } from "./keyboard.js";
import { extensions, reader, showingOriginal, toggleOverlay } from "./reader.js";

const panel = () => document.getElementById("side-panel");
let showing = null; // {kind, id}
let gState = { row: -1, index: -1 };

export function openPanel(kind, id, build) {
  const p = panel();
  clear(p);
  p.append(el("button", { type: "button", class: "panel-close", "aria-label": "Close panel (Esc)", title: "Close (Esc)", onclick: closePanel }, "×"));
  build(p);
  p.hidden = false;
  showing = { kind, id };
}

export function closePanel() {
  const p = panel();
  if (!p || p.hidden) return false;
  p.hidden = true;
  clear(p);
  showing = null;
  clearSourceHighlight();
  return true;
}

export function panelShowing() {
  return showing;
}

// ---------- exact source highlighting ----------

export function clearSourceHighlight() {
  for (const hl of document.querySelectorAll(".term-hl")) {
    const parent = hl.parentNode;
    while (hl.firstChild) parent.insertBefore(hl.firstChild, hl);
    parent.removeChild(hl);
    parent.normalize();
  }
}

function textPosition(root, offset) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode: (n) => (n.parentElement && n.parentElement.closest(".inline-page") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT),
  });
  let pos = 0;
  let node;
  while ((node = walker.nextNode())) {
    const len = node.nodeValue.length;
    if (offset <= pos + len) return [node, offset - pos];
    pos += len;
  }
  return null;
}

// Highlights a term occurrence inside the given row's source cell. Offsets are chunk-relative and differ
// between the corrected text and the original-extraction view.
export function highlightSource(rowIdx, term, scroll = true) {
  clearSourceHighlight();
  const cells = reader.cells[rowIdx];
  if (!cells) return null;
  const row = reader.rows[rowIdx];
  const original = showingOriginal() && row.source.original_text !== undefined;
  const sentences = original ? row.source.original_sentences : row.source.sentences;
  const sStart = original ? term.orig_s_start : term.s_start;
  const sEnd = original ? term.orig_s_end : term.s_end;
  const sent = sentences.find((s) => s.id === term.source_sentence_id);
  const span = cells.source.querySelector(`.sentence[data-sid="${term.source_sentence_id}"]`);
  if (!sent || !span) return null;
  const a = textPosition(span, sStart - sent.start);
  const b = textPosition(span, sEnd - sent.start);
  if (!a || !b) return null;
  const range = document.createRange();
  range.setStart(a[0], a[1]);
  range.setEnd(b[0], b[1]);
  const mark = document.createElement("span");
  mark.className = "term-hl";
  mark.append(range.extractContents());
  range.insertNode(mark);
  if (scroll) mark.scrollIntoView({ block: "nearest" });
  return mark;
}

// ---------- glossary entry view ----------

function rowIndexOf(chunkId) {
  return reader.rows.findIndex((r) => r.chunk_id === chunkId);
}

const KINDS = [["term", "Term"], ["special_sense", "Special sense"], ["foreign", "Foreign word"]];

function originBadge(e) {
  if (e.state === "removed") return el("span", { class: "badge" }, "Removed");
  return el("span", { class: "badge" }, e.origin === "user" ? "Edited by you" : "AI-suggested");
}

export async function openEntry(entryId, occurrence) {
  let detail;
  try {
    detail = await api.get(`/api/glossary/${entryId}`);
  } catch (e) {
    toast(e.message);
    return;
  }
  openPanel("entry", entryId, (p) => buildEntry(p, detail));
  if (occurrence) showOccurrence(occurrence);
}

function showOccurrence(o) {
  const i = rowIndexOf(o.chunk_id);
  if (i < 0) return;
  highlightSource(i, o);
}

function buildEntry(p, d) {
  p.append(el("div", { class: "panel-label" }, "Glossary"));
  p.append(el("h2", null, d.term), originBadge(d));
  p.append(el("p", null, d.gloss || el("span", { class: "muted" }, "(no gloss)")));
  p.append(el("p", { class: "muted" }, `Rendered as “${d.rendered_as}” · source spellings: ${d.surface_forms.join(", ")}`));
  const kind = (KINDS.find(([value]) => value === d.kind) || KINDS[0])[1];
  p.append(el("p", { class: "muted" }, `Kind: ${kind}`,
    d.confusable_with.length ? ` · Must not be replaced by: ${d.confusable_with.join(", ")}` : ""));
  const occ = el("ul", { class: "occurrences" });
  const shownHere = d.occurrences.filter((o) => rowIndexOf(o.chunk_id) >= 0);
  for (const o of shownHere) {
    const i = rowIndexOf(o.chunk_id);
    const label = `${o.page_display ? `p. ${o.page_display} · ` : ""}row ${i + 1}`;
    occ.append(el("li", null, el("button", { type: "button", class: "link occurrence",
      onclick: () => { highlightSource(i, o); } }, label)));
  }
  p.append(el("h3", null, `Occurrences (${d.occurrences.length} rendered, ${d.source_matches.length} in the source)`), occ);

  const actions = el("div", { class: "actions" });
  const editBtn = el("button", { type: "button", class: "edit-entry" }, "Edit");
  const removeBtn = el("button", { type: "button", class: "remove-entry" }, "Remove");
  actions.append(editBtn, " ", removeBtn);
  p.append(actions);
  editBtn.addEventListener("click", () => buildEditForm(p, d));
  removeBtn.addEventListener("click", async () => {
    try {
      await api.del(`/api/glossary/${d.entry_id}`);
      await openEntry(d.entry_id);
    } catch (e) { toast(e.message); }
  });
  const versions = el("details", null, el("summary", null, `Versions (${d.versions.length})`));
  const vl = el("ol");
  for (const v of d.versions) {
    vl.append(el("li", null, `${v.origin === "user" ? "You" : "AI"}${v.state === "removed" ? " (removed)" : ""}: `,
      `“${v.rendered_as}” — ${v.gloss}`));
  }
  versions.append(vl);
  p.append(versions);
}

function buildEditForm(p, d) {
  const form = el("form", { class: "form entry-form" },
    el("label", null, "Term", el("input", { name: "term", value: d.term })),
    el("label", null, "Rendered as", el("input", { name: "rendered_as", value: d.rendered_as })),
    el("label", null, "Gloss", el("textarea", { name: "gloss" }, d.gloss)),
    el("label", null, "Source spellings (comma-separated)",
      el("input", { name: "surface_forms", value: d.surface_forms.join(", ") })),
    el("label", null, "Kind", el("select", { name: "kind" },
      KINDS.map(([value, label]) => el("option", { value, selected: d.kind === value }, label)))),
    el("label", null, "Must not be replaced by (comma-separated)",
      el("input", { name: "confusable_with", value: d.confusable_with.join(", ") })),
    el("div", { class: "actions" }, el("button", { type: "submit", class: "primary" }, "Save"),
      el("button", { type: "button", class: "cancel-edit" }, "Cancel")));
  form.querySelector(".cancel-edit").addEventListener("click", () => openEntry(d.entry_id));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(form);
    const words = (name) => String(fd.get(name) || "").split(",").map((s) => s.trim()).filter(Boolean);
    const body = {
      term: fd.get("term"), rendered_as: fd.get("rendered_as"), gloss: fd.get("gloss"),
      surface_forms: words("surface_forms"), kind: fd.get("kind"), confusable_with: words("confusable_with"),
    };
    try {
      await api.patch(`/api/glossary/${d.entry_id}`, body);
      await openEntry(d.entry_id);
      toast("Saved. Regenerate a row to use the edited form.");
    } catch (err) { toast(err.message); }
  });
  p.append(form);
  form.querySelector("textarea").focus();
}

// ---------- term underlines in renderings ----------

function termsFor(version, sentenceId) {
  return (version.terms || []).filter((t) => t.rendered_sentence_id === sentenceId)
    .sort((a, b) => a.r_start - b.r_start);
}

function decorateRenderedSentence(row, version, s, span) {
  const terms = termsFor(version, s.id);
  if (!terms.length) return false;
  let pos = 0;
  for (const t of terms) {
    if (t.r_start < pos) continue; // overlapping occurrences: keep the first
    if (t.r_start > pos) span.append(document.createTextNode(s.text.slice(pos, t.r_start)));
    const term = el("span", { class: "term", tabindex: "-1", "data-entry": t.entry_id, role: "button" });
    term.append(document.createTextNode(s.text.slice(t.r_start, t.r_end)));
    term.__occ = { ...t, chunk_id: row.chunk_id };
    span.append(term);
    pos = t.r_end;
  }
  if (pos < s.text.length) span.append(document.createTextNode(s.text.slice(pos)));
  return true;
}

function openTermElement(termEl) {
  const occ = termEl.__occ;
  if (!occ) return;
  openEntry(occ.entry_id, occ);
}

function cycleTerms() {
  const i = reader.current < 0 ? 0 : reader.current;
  const cells = reader.cells[i];
  if (!cells) return;
  const host = cells.rendering || document.getElementById("focus-panel"); // focus view has no rendering cell
  const terms = host ? [...host.querySelectorAll(".term")] : [];
  if (!terms.length) { toast("No glossary terms in this row."); return; }
  gState = gState.row === i ? { row: i, index: (gState.index + 1) % terms.length } : { row: i, index: 0 };
  openTermElement(terms[gState.index]);
}

reader.openTerm = openTermElement;

extensions.push({
  decorateRenderedSentence,
  onGrid(grid) {
    grid.addEventListener("click", (e) => {
      const t = e.target.closest && e.target.closest(".term");
      if (t) { e.preventDefault(); openTermElement(t); }
    });
  },
  registerKeys(scope) {
    register("g", "Open glossary entry for a term in the current row (again: next term)", cycleTerms, scope);
    register("1", "Toggle term underlines", () => toggleOverlay("terms"), scope);
  },
  onEscape: closePanel,
  onEvent(ev) {
    if (ev.type === "glossary_changed" && showing && showing.kind === "entry" && ev.entry_ids.includes(showing.id)) {
      openEntry(showing.id);
    }
    return false;
  },
  destroy() { closePanel(); gState = { row: -1, index: -1 }; },
});
