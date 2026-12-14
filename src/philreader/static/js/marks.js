// Corrected and uncertain spans in the source text (FR-010..FR-013, specs/002-source-repair ui-repair-view).
// Marks are drawn over the effective text from the stored list; hovering or focusing one shows the original.
// All text goes in through textContent.

import { el } from "./dom.js";
import { register } from "./keyboard.js";
import { app, saveSettings } from "./main.js";
import { extensions, reader, redrawAll, showingOriginal, toolbarToggle, updateToolbar } from "./reader.js";

let popover = null;
let popoverFor = null;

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

export function markDescription(mk) {
  if (mk.kind === "uncertain") {
    return { head: "Could not be fixed with confidence", original: mk.original,
      body: mk.suggestion ? `Possible reading: ${mk.suggestion}` : "Left as extracted.", foot: mk.note || "" };
  }
  const who = mk.ai_generated ? `AI-corrected · ${mk.confidence}` : "Corrected by you";
  return { head: `Original: ${mk.original}`, original: mk.original, body: who, foot: mk.note || "" };
}

function ensurePopover() {
  if (popover) return popover;
  popover = el("div", { class: "mark-popover", role: "tooltip", id: "mark-popover", hidden: "" });
  document.body.append(popover);
  return popover;
}

function showPopover(span, mk) {
  const pop = ensurePopover();
  const d = markDescription(mk);
  pop.replaceChildren(el("strong", null, d.head), el("div", null, d.body));
  if (d.foot) pop.append(el("div", { class: "muted" }, d.foot));
  pop.hidden = false;
  const r = span.getBoundingClientRect();
  pop.style.left = `${Math.max(8, Math.min(window.innerWidth - pop.offsetWidth - 8, r.left))}px`;
  pop.style.top = `${r.bottom + 6 + window.scrollY}px`;
  span.setAttribute("aria-describedby", "mark-popover");
  popoverFor = span;
}

export function hidePopover() {
  if (!popover || popover.hidden) return false;
  popover.hidden = true;
  if (popoverFor) popoverFor.removeAttribute("aria-describedby");
  popoverFor = null;
  return true;
}

function drawMarks(row, cell) {
  const marks = [...((row.source && row.source.marks) || [])].sort((a, b) => b.start - a.start);
  for (const mk of marks) {
    const a = textPosition(cell, mk.start);
    const b = textPosition(cell, mk.end);
    if (!a || !b || mk.end <= mk.start) continue;
    const span = el("span", { class: `mark ${mk.kind}`, tabindex: "0", "data-mark": mk.id || "" });
    span.setAttribute("aria-label", `${mk.kind === "uncertain" ? "Uncertain text" : "Corrected text"}, original ${mk.original}`);
    try {
      const range = document.createRange();
      range.setStart(a[0], a[1]);
      range.setEnd(b[0], b[1]);
      span.append(range.extractContents());
      range.insertNode(span);
    } catch (e) { continue; }
    const show = () => showPopover(span, mk);
    span.addEventListener("mouseenter", show);
    span.addEventListener("focus", show);
    span.addEventListener("mouseleave", hidePopover);
    span.addEventListener("blur", hidePopover);
    span.addEventListener("click", () => openReview(span));
    span.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); openReview(span); } });
  }
}

async function setShowOriginal(on) {
  await saveSettings({ "view.show_original": on });
  hidePopover();
  redrawAll();
  updateToolbar();
}

async function setShowCorrections(on) {
  await saveSettings({ "view.show_corrections": on });
  updateToolbar();
}

async function openReview(span) {
  hidePopover();
  const mod = await import("./review.js");
  await mod.openReviewForMark(span);
}

async function reviewKey(decision) {
  const mod = await import("./review.js");
  if (mod.reviewKey(decision)) return;
  const a = document.activeElement;
  if (a && a.classList && a.classList.contains("mark")) await openReview(a);
}

function focusMark(delta) {
  const marks = [...document.querySelectorAll(".cell.source .mark")].filter((m) => m.offsetParent !== null);
  if (!marks.length) return;
  const at = marks.indexOf(document.activeElement);
  const next = at < 0 ? (delta > 0 ? 0 : marks.length - 1) : (at + delta + marks.length) % marks.length;
  marks[next].focus();
  marks[next].scrollIntoView({ block: "center" });
}

function syncNotice(bar) {
  const host = bar.parentElement;
  if (!host) return;
  let note = host.querySelector(".original-notice");
  if (showingOriginal()) {
    if (!note) {
      note = el("p", { class: "notice original-notice", role: "status" },
        "Showing the original extraction: no corrections are applied in this view.");
      bar.after(note);
    }
  } else if (note) note.remove();
}

async function regenerateStale(rows) {
  const { regenerateRow } = await import("./row-menu.js");
  for (const row of rows) await regenerateRow(row);
}

function syncStaleCue(bar) {
  const host = bar.parentElement;
  if (!host) return;
  const stale = reader.rows.filter((r) => r.stale);
  let cue = host.querySelector(".stale-cue");
  if (!stale.length) { if (cue) cue.remove(); return; }
  if (!cue) {
    cue = el("p", { class: "notice stale-cue", role: "status" });
    bar.after(cue);
  }
  cue.replaceChildren(`${stale.length} rendering${stale.length === 1 ? "" : "s"} out of date · `,
    el("button", { type: "button", class: "link stale-regenerate", onclick: () => regenerateStale(stale) }, "Regenerate"));
}

extensions.push({
  decorateRenderingCell(row, idx, cell) {
    const chips = [];
    if (row.stale) {
      cell.classList.add("stale");
      chips.push(el("span", { class: "chip chip-stale", title: "The source text changed after this rendering was made." },
        "Out of date ", el("button", { type: "button", class: "link", onclick: () => regenerateStale([row]) }, "Regenerate")));
    }
    if (row.covers_uncertain && row.covers_uncertain.length) {
      const spans = row.covers_uncertain.map((u) => u.original).join(", ");
      chips.push(el("span", { class: "chip chip-uncertain", tabindex: "0", title: `Covers uncertain source: ${spans}` },
        `Covers uncertain source: ${spans}`));
    }
    if (chips.length) cell.append(el("div", { class: "row-chips" }, ...chips));
  },
  decorateSourceCell(row, cell, ctx) {
    if (ctx && ctx.original) return;
    drawMarks(row, cell);
  },
  decorateToolbar(bar) {
    const hasMarks = reader.rows.some((r) => r.source && r.source.marks && r.source.marks.length);
    const orig = app.settings["view.show_original"] === true;
    const corr = app.settings["view.show_corrections"] !== false;
    // Words read from damaged text in a rendering are marked too, and follow the same toggle.
    const hasReadings = reader.rows.some((r) => r.shown_version && (r.shown_version.readings || []).length);
    if (hasMarks || orig) bar.append(toolbarToggle("Original text", "o", orig, () => setShowOriginal(!showingOriginal())));
    if (hasMarks || orig || hasReadings) {
      if (hasMarks || hasReadings) bar.append(toolbarToggle("Corrections", "5", corr, () => setShowCorrections(!(app.settings["view.show_corrections"] !== false))));
    }
    syncNotice(bar);
    syncStaleCue(bar);
  },
  registerKeys(scope) {
    register("o", "Show original extraction", () => setShowOriginal(!showingOriginal()), scope);
    register("5", "Toggle correction marks", () => setShowCorrections(!(app.settings["view.show_corrections"] !== false)), scope);
    register("a", "Accept the highlighted correction", () => reviewKey("accept"), scope);
    register("x", "Reject the highlighted correction", () => reviewKey("reject"), scope);
    register("}", "Next correction", () => focusMark(1), scope);
    register("{", "Previous correction", () => focusMark(-1), scope);
  },
  onEscape() { return hidePopover(); },
});
