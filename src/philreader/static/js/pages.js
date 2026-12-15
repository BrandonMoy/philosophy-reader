// Page markers and the original page image (FR-024, US6). The margin shows the printed page at the
// start of each row; a page break inside a paragraph gets an inline marker at the exact offset.
// "View original page" opens the page image in the side panel without moving the reading position.

import { blobUrl } from "./api.js";
import { el, toast } from "./dom.js";
import { register } from "./keyboard.js";
import { openPanel } from "./panel.js";
import { currentRow, extensions, reader, setCurrent } from "./reader.js";

let urls = [];
let breakObserver = null;

export function pageLabel(display) {
  if (!display) return "";
  const m = display.match(/^\[PDF p\. (\d+)\]$/);
  return m ? `PDF p. ${m[1]}` : `p. ${display}`;
}

export async function openPageImage(fileIndex, display, documentId) {
  const docId = documentId || reader.unit.document_id;
  let img;
  openPanel("page", fileIndex, (p) => {
    p.append(el("div", { class: "panel-label" }, "Original page"),
      el("h2", null, pageLabel(display) || `PDF page ${fileIndex + 1}`),
      el("p", { class: "muted" }, `PDF page ${fileIndex + 1}${display && !display.startsWith("[") ? ` · printed page ${display}` : ""}`));
    img = el("img", { class: "page-image", alt: `Page image, PDF page ${fileIndex + 1}` });
    p.append(img);
  });
  try {
    const url = await blobUrl(`/api/documents/${docId}/pages/${fileIndex}/image?dpi=150`);
    urls.push(url);
    img.src = url;
  } catch (e) { toast(e.message); }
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

// Margin positions of mid-paragraph page breaks: aligned to the line that holds the break offset.
// The marker is a margin element, never part of the text flow (FR-003, FR-020).
function placeBreakMarkers(grid) {
  for (const marker of grid.querySelectorAll(".margin-break")) {
    const idx = marker.dataset.row;
    const source = grid.querySelector(`.cell.source[data-row="${idx}"]`);
    const margin = marker.parentElement;
    if (!source || !margin) continue;
    const pos = textPosition(source, Number(marker.dataset.offset));
    if (!pos) continue;
    const range = document.createRange();
    range.setStart(pos[0], pos[1]);
    range.setEnd(pos[0], pos[1]);
    const rect = range.getClientRects()[0] || range.getBoundingClientRect();
    if (!rect || (!rect.height && !rect.top)) continue;
    marker.style.top = `${Math.max(0, rect.top - margin.getBoundingClientRect().top)}px`;
  }
}

// Footnote markers are drawn from the stored list, as CSS-generated superscripts, so they are not part of
// the source text content (FR-020). They are keyboard-reachable links to the note's row.
function drawFootnoteRefs(row, cell) {
  const refs = [...((row.source && row.source.footnote_refs) || [])].sort((a, b) => b.offset - a.offset);
  for (const r of refs) {
    const pos = textPosition(cell, r.offset);
    if (!pos) continue;
    const sup = el("sup", { class: `fn-ref${r.linked ? "" : " unlinked"}`, "data-marker": r.marker, tabindex: "0",
      role: "link", "aria-label": `Footnote ${r.marker}`, title: `Footnote ${r.marker}` });
    const go = () => {
      const target = r.note_chunk_id ? reader.rows.findIndex((x) => x.chunk_id === r.note_chunk_id) : -1;
      if (target >= 0) setCurrent(target, true);
    };
    sup.addEventListener("click", go);
    sup.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); go(); } });
    const after = pos[0].splitText(pos[1]);
    after.parentNode.insertBefore(sup, after);
  }
}

extensions.push({
  decorateHeader(header, data) {
    if (data.unit.document_kind !== "pdf") return;
    if (data.unit.page_numbering === "file_index") {
      header.append(el("p", { class: "notice pdf-fallback-notice" },
        "The book's printed page numbers could not be determined, so page markers show PDF page numbers (“PDF p. N”)."));
    } else if (data.unit.page_numbering === "inferred") {
      header.append(el("p", { class: "notice" }, "Printed page numbers were inferred from the running headers and footers."));
    }
  },
  decorateSourceCell(row, cell, ctx) {
    if (!ctx || !ctx.original) drawFootnoteRefs(row, cell);
  },
  onRowRedrawn() {
    if (reader.grid) requestAnimationFrame(() => placeBreakMarkers(reader.grid));
  },
  decorateMarginCell(row, idx, cell) {
    if (!row.page) return;
    cell.insertBefore(el("span", { class: "page-marker" }, pageLabel(row.page.display)), cell.firstChild);
    for (const l of (row.source.locators || []).filter((x) => x.offset > 0)) {
      cell.append(el("span", { class: "page-marker muted margin-break", "data-row": idx, "data-offset": l.offset,
        title: "Page break in the original" }, `→ ${pageLabel(l.display)}`));
    }
    for (const m of (row.source.margin_locators || [])) {
      cell.append(el("span", { class: "muted margin-break margin-locator", "data-row": idx, "data-offset": m.offset,
        title: "Marginal pagination printed in the original" }, m.display));
    }
  },
  buildControls(row, idx, cell) {
    const marker = cell.querySelector(".page-marker:not(.muted)");
    if (!row.page || !marker) return;
    const view = el("button", { type: "button", class: "view-page row-control", title: "View original page (p)" }, "view");
    view.addEventListener("click", () => openPageImage(row.page.file_index, row.page.display));
    marker.append(view);
  },
  onGrid(grid) {
    if (typeof ResizeObserver === "undefined") return;
    if (breakObserver) breakObserver.disconnect();
    breakObserver = new ResizeObserver(() => placeBreakMarkers(grid));
    breakObserver.observe(grid);
  },
  registerKeys(scope) {
    register("p", "View original page for the current row", () => {
      const row = currentRow();
      if (row && row.page) openPageImage(row.page.file_index, row.page.display);
      else toast("This row has no page (pasted text).");
    }, scope);
  },
  destroy() {
    if (breakObserver) breakObserver.disconnect();
    for (const u of urls) URL.revokeObjectURL(u);
    urls = [];
  },
});
