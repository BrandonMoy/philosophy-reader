// The panel beside the focus view (specs/004 contracts/ui-focus-view.md "Panel"): the rendering of the covered
// run, labeled as AI-generated. All source and model text goes in through Text nodes.

import { FLAGS } from "./checks.js";
import { contextSection, setRedraw } from "./focus-context.js";
import { clearWords, goBack, notesSection } from "./focus-notes.js";
import { coveredRun, focusSentence, focusState } from "./focus-store.js";
import { clear, el } from "./dom.js";
import { reader, regenerateStale, renderVersionInto, retryRow, startRender } from "./reader.js";
import { regenerateRow } from "./row-menu.js";

export function buildPanel() {
  const panel = el("aside", { class: "focus-panel", id: "focus-panel", "aria-label": "About the focused sentence",
    "aria-live": "polite" });
  panel.addEventListener("click", (e) => {
    const t = e.target.closest && e.target.closest(".term");
    if (t && reader.openTerm) { e.preventDefault(); reader.openTerm(t); }
  });
  return panel;
}

function renderingSection(row, rendered) {
  const section = el("section", { class: "focus-rendering" },
    el("div", { class: "panel-label" }, "Plain-English rendering — AI-generated"));
  const version = row.shown_version;
  if (row.status === "pending" || row.status === "streaming") {
    section.append(el("span", { class: `status-chip ${row.status}` }, row.status));
  }
  if (version) {
    const flags = (version.quality && version.quality.flags) || [];
    if (flags.length) {
      section.append(el("p", { class: "focus-flags" }, el("span", { class: "check-flag", "aria-hidden": "true" }),
        " ", flags.map((f) => FLAGS[f] || f).join(", ")));
    }
    if (row.stale) {
      section.append(el("p", { class: "muted" }, "Out of date: the source text changed after this rendering was made. ",
        el("button", { type: "button", class: "link", onclick: () => regenerateStale([row]) }, "Regenerate")));
    }
    const body = el("p", { class: "rendering-text" });
    renderVersionInto(body, row, { ...version, sentences: rendered });
    section.append(body);
    if (version.edited) section.append(el("span", { class: "edited-badge" }, "edited by you"));
  }
  if (row.partial && row.status !== "ready") {
    section.append(el("div", { class: "streaming-text" }, row.partial.join(" ")));
  }
  if (row.status === "failed") {
    section.append(el("div", { class: "failed-reason" }, row.failure_reason || "Rendering failed."),
      el("button", { type: "button", class: "retry", onclick: () => retryRow(row) }, "Retry"));
  }
  if (row.regenerate_error) section.append(el("div", { class: "failed-reason" }, row.regenerate_error));
  if (!version && row.status === "none") {
    section.append(el("p", { class: "muted" }, "This paragraph has not been rendered."),
      el("button", { type: "button", class: "primary render-offer", onclick: () => startRender(false) },
        "Render chapter"));
  }
  return section;
}

setRedraw(() => drawPanel());

export const goBackToOrigin = () => goBack(focusSentence);

export function drawPanel() {
  const panel = document.getElementById("focus-panel");
  if (!panel) return;
  clear(panel);
  clearWords();
  const row = reader.rows[focusState.rowIndex];
  panel.hidden = focusState.released || !row || !focusState.sentenceId;
  if (panel.hidden) return;
  if (focusState.returnStack.length) {
    panel.append(el("button", { type: "button", class: "link focus-back", title: "Back (Backspace)",
      onclick: goBackToOrigin }, "← Back"));
  }
  panel.append(renderingSection(row, coveredRun(row, focusState.sentenceId).rendered));
  const notes = notesSection(row, focusState.sentenceId, { focus: focusSentence, regenerate: regenerateRow });
  if (notes) panel.append(notes);
  panel.append(contextSection(row, focusState.sentenceId, { regenerate: regenerateRow }));
}
