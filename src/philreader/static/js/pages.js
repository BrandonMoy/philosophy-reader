// Page markers and the original page image (FR-024, US6). The margin shows the printed page at the
// start of each row; a page break inside a paragraph gets an inline marker at the exact offset.
// "View original page" opens the page image in the side panel without moving the reading position.

import { blobUrl } from "./api.js";
import { el, toast } from "./dom.js";
import { register } from "./keyboard.js";
import { openPanel } from "./panel.js";
import { currentRow, extensions, reader } from "./reader.js";

let urls = [];

export function pageLabel(display) {
  if (!display) return "";
  const m = display.match(/^\[PDF p\. (\d+)\]$/);
  return m ? `PDF p. ${m[1]}` : `p. ${display}`;
}

export async function openPageImage(fileIndex, display) {
  const docId = reader.unit.document_id;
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
  decorateSourceCell(row, cell) {
    const breaks = (row.source.locators || []).filter((l) => l.offset > 0);
    for (const l of breaks.sort((a, b) => b.offset - a.offset)) {
      const pos = textPosition(cell, l.offset);
      if (!pos) continue;
      const marker = el("span", { class: "inline-page", title: "Page break in the original" }, pageLabel(l.display));
      const after = pos[0].splitText(pos[1]);
      after.parentNode.insertBefore(marker, after);
    }
  },
  decorateMarginCell(row, idx, cell) {
    if (!row.page) return;
    const view = el("button", { type: "button", class: "view-page", title: "View original page (p)" }, "view");
    view.addEventListener("click", () => openPageImage(row.page.file_index, row.page.display));
    cell.insertBefore(el("span", { class: "page-marker" }, pageLabel(row.page.display), " ", view), cell.firstChild);
    for (const l of (row.source.locators || []).filter((x) => x.offset > 0)) {
      cell.insertBefore(el("span", { class: "page-marker muted" }, `→ ${pageLabel(l.display)}`), cell.children[1] || null);
    }
  },
  registerKeys(scope) {
    register("p", "View original page for the current row", () => {
      const row = currentRow();
      if (row && row.page) openPageImage(row.page.file_index, row.page.display);
      else toast("This row has no page (pasted text).");
    }, scope);
  },
  destroy() {
    for (const u of urls) URL.revokeObjectURL(u);
    urls = [];
  },
});
