// Notes under the rendering (specs/004 contracts/ui-focus-view.md, panel item 2): interpretation, labeled as
// such, tied to words of the focused source sentence. All note text goes in through Text nodes.

import { el, toast } from "./dom.js";
import { focusState, popReturn, pushReturn } from "./focus-store.js";
import { reader, showingOriginal } from "./reader.js";

export const KINDS = {
  term_sense: "Term sense", scare_quotes: "Scare quotes", ambiguity: "Ambiguity", etymology: "Etymology",
  cross_reference: "Cross-reference",
};

// ---------- highlighting the words ----------

// Drawn with the Highlight API, which leaves the source text nodes, and the marks on them, untouched.
export function clearWords() {
  if (window.CSS && CSS.highlights) CSS.highlights.delete("note-words");
}

function textPosition(root, offset) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let pos = 0;
  let node;
  while ((node = walker.nextNode())) {
    const len = node.nodeValue.length;
    if (offset <= pos + len) return [node, offset - pos];
    pos += len;
  }
  return null;
}

function showWords(row, note) {
  clearWords();
  if (note.start === null || showingOriginal() || !window.Highlight) return;
  const sentence = row.source.sentences.find((s) => s.id === note.sentence_id);
  const span = reader.grid.querySelector(`.cell.source .sentence[data-sid="${note.sentence_id}"]`);
  if (!sentence || !span) return;
  const a = textPosition(span, note.start - sentence.start);
  const b = textPosition(span, note.end - sentence.start);
  if (!a || !b) return;
  const range = document.createRange();
  range.setStart(a[0], a[1]);
  range.setEnd(b[0], b[1]);
  CSS.highlights.set("note-words", new Highlight(range));
}

// ---------- cross-references ----------

function firstSentenceOfBlock(blockId) {
  const row = reader.rows.find((r) => r.block_id === blockId) || reader.rows[0];
  return row && row.source.sentences[0] ? row.source.sentences[0].id : null;
}

function goTo(unitId, { blockId = null, sentenceId = null }, focus) {
  if (unitId === reader.unit.id) {
    focus(sentenceId || firstSentenceOfBlock(blockId));
    return;
  }
  focusState.pending = { blockId, sentenceId };
  window.location.hash = `#/units/${unitId}`;
}

export function follow(ref, focus) {
  pushReturn({ unitId: reader.unit.id, sentenceId: focusState.sentenceId });
  goTo(ref.unit_id, { blockId: ref.block_id }, focus);
}

export function goBack(focus) {
  const origin = popReturn();
  if (!origin) { toast("Nowhere to go back to."); return; }
  goTo(origin.unitId, { sentenceId: origin.sentenceId }, focus);
}

// ---------- the block ----------

// A version from before notes existed: no paragraph role, not the reader's own words, not out of date.
export function lacksNotes(row) {
  const v = row.shown_version;
  return !!v && row.status === "ready" && v.role_in_paragraph === null && !v.edited && !row.stale;
}

export function notesSection(row, sentenceId, { focus, regenerate }) {
  if (lacksNotes(row) && !(row.shown_version.notes || []).some((n) => n.sentence_id === sentenceId)) {
    return el("section", { class: "focus-notes" },
      el("button", { type: "button", class: "link add-notes-row", onclick: () => regenerate(row) },
        "Add notes (regenerate)"));
  }
  const notes = ((row.shown_version && row.shown_version.notes) || []).filter((n) => n.sentence_id === sentenceId);
  if (!notes.length) return null;
  const list = el("ul");
  for (const note of notes) {
    const item = el("li", { class: "note", tabindex: "0", "data-kind": note.kind },
      el("div", { class: "note-head" }, el("span", { class: "note-kind" }, KINDS[note.kind] || note.kind),
        note.disputed ? el("span", { class: "badge note-disputed" }, "disputed") : null),
      el("div", { class: "note-text" }, note.text));
    if (note.ref) {
      item.append(el("button", { type: "button", class: "link note-ref", onclick: () => follow(note.ref, focus) },
        `Go to ${note.ref.label}`));
    }
    item.addEventListener("mouseenter", () => showWords(row, note));
    item.addEventListener("focusin", () => showWords(row, note));
    item.addEventListener("mouseleave", clearWords);
    item.addEventListener("focusout", clearWords);
    list.append(item);
  }
  return el("section", { class: "focus-notes" },
    el("div", { class: "panel-label interpretation" }, "Interpretation · AI-generated"), list);
}
