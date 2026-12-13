// Chapter-boundary confirmation on page thumbnails (FR-003, US3). Boundaries always snap to block
// starts, so a boundary never splits a paragraph. Nothing renders until the reader confirms.

import { api, blobUrl } from "./api.js";
import { clear, el, toast } from "./dom.js";

export async function renderBoundaries(documentId) {
  const view = clear(document.getElementById("view"));
  const [doc, prop, pages] = await Promise.all([
    api.get(`/api/documents/${documentId}`),
    api.get(`/api/documents/${documentId}/boundaries/proposal`),
    api.get(`/api/documents/${documentId}/pages`),
  ]);
  const st = {
    boundaries: (prop.confirmed || prop.boundaries).map((b) => ({ ...b })),
    blocks: new Map(),
    urls: [],
    alive: true,
  };

  async function blocksOn(pageIndex) {
    if (!st.blocks.has(pageIndex)) st.blocks.set(pageIndex, await api.get(`/api/documents/${documentId}/pages/${pageIndex}/blocks`));
    return st.blocks.get(pageIndex);
  }

  const notice = el("div", { class: "notices" });
  if (prop.reextracted) {
    notice.append(el("p", { class: "notice reextracted-notice" },
      prop.source === "user"
        ? "The PDF was re-extracted. Your confirmed chapter boundaries were carried over to the new text; check them, then confirm to read the new extraction. Until then the chapters open as they were."
        : "The PDF was re-extracted. These boundaries are a fresh proposal; confirm them to read the new extraction. Until then the chapters open as they were."));
  }
  if (prop.inferred && !prop.confirmed) {
    notice.append(el("p", { class: "notice inferred-notice" },
      prop.source === "headings"
        ? "These chapter boundaries were inferred from headings (the PDF has no usable bookmarks). Check them before confirming."
        : "No chapter structure was found; the whole document is one unit. Add boundaries if you like."));
  }
  if (doc.page_numbering === "file_index") {
    notice.append(el("p", { class: "notice" }, "The book's printed page numbers could not be determined; pages are shown as PDF page numbers."));
  }

  const list = el("ol", { class: "boundary-list" });
  const grid = el("div", { class: "thumb-grid" });
  const confirmBtn = el("button", { class: "primary", type: "button", id: "confirm-boundaries" }, "Confirm boundaries");

  function sortBoundaries() {
    st.boundaries.sort((a, b) => (a.page_index - b.page_index) || ((a.seq ?? 0) - (b.seq ?? 0)));
  }

  function drawList() {
    clear(list);
    st.boundaries.forEach((b, i) => {
      const title = el("input", { class: "title", value: b.title || "", "aria-label": `Title of unit ${i + 1}` });
      title.addEventListener("input", () => { b.title = title.value; drawMarkers(); });
      const page = el("input", { class: "page", type: "number", min: "1", max: String(pages.length),
        value: String((b.page_index ?? 0) + 1), "aria-label": `PDF page of unit ${i + 1}` });
      const select = el("select", { class: "block", "aria-label": `Starting paragraph of unit ${i + 1}` });
      const fill = async () => {
        clear(select);
        const blocks = await blocksOn(b.page_index);
        for (const blk of blocks) {
          const opt = el("option", { value: blk.block_id }, blk.preview);
          if (blk.block_id === b.block_start_id) opt.selected = true;
          select.append(opt);
        }
        if (!blocks.some((x) => x.block_id === b.block_start_id) && blocks.length) {
          b.block_start_id = blocks[0].block_id;
          b.seq = blocks[0].seq;
        }
        drawMarkers();
      };
      page.addEventListener("change", async () => {
        const n = Math.max(1, Math.min(pages.length, Number(page.value) || 1));
        b.page_index = n - 1;
        await fill();
      });
      select.addEventListener("change", () => {
        b.block_start_id = select.value;
        drawMarkers();
      });
      const remove = el("button", { type: "button", class: "remove" }, "Remove");
      remove.addEventListener("click", () => { st.boundaries.splice(i, 1); drawList(); drawMarkers(); });
      list.append(el("li", null, el("span", { class: "muted" }, `Unit ${i + 1}`), title,
        el("label", null, "PDF page ", page), select, remove));
      fill();
    });
    confirmBtn.disabled = st.boundaries.length === 0;
  }

  function drawMarkers() {
    for (const t of grid.querySelectorAll(".thumb")) {
      for (const m of t.querySelectorAll(".boundary-marker")) m.remove();
      const pi = Number(t.dataset.page);
      st.boundaries.forEach((b, i) => {
        if (b.page_index === pi) t.insertBefore(el("div", { class: "boundary-marker" }, `▶ ${i + 1}. ${b.title || "Untitled"}`), t.firstChild);
      });
    }
  }

  for (const p of pages) {
    const img = el("img", { alt: `Page ${p.file_index + 1}`, loading: "lazy" });
    const add = el("button", { type: "button", class: "add-here" }, "Add boundary here");
    add.addEventListener("click", async () => {
      const blocks = await blocksOn(p.file_index);
      if (!blocks.length) { toast("No paragraph starts on this page."); return; }
      st.boundaries.push({ block_start_id: blocks[0].block_id, seq: blocks[0].seq, page_index: p.file_index,
        title: blocks[0].preview.slice(0, 60), level: 1 });
      sortBoundaries();
      drawList();
      drawMarkers();
    });
    const label = p.printed_label ? `PDF p. ${p.file_index + 1} · printed ${p.printed_label}` : `PDF p. ${p.file_index + 1}`;
    grid.append(el("div", { class: "thumb", "data-page": p.file_index }, img, el("div", { class: "label" }, label), add));
  }

  confirmBtn.addEventListener("click", async () => {
    confirmBtn.disabled = true;
    try {
      const res = await api.put(`/api/documents/${documentId}/boundaries`, {
        boundaries: st.boundaries.map((b) => ({ block_start_id: b.block_start_id, title: b.title || "Untitled", level: b.level || 1 })),
      });
      toast(`Confirmed ${res.reading_units.length} reading units.`);
      window.location.hash = res.reading_units.length ? `#/units/${res.reading_units[0].id}` : "#/library";
    } catch (e) {
      toast(e.message);
      confirmBtn.disabled = false;
    }
  });

  const page = el("div", { class: "page-wide" },
    el("nav", { class: "crumbs", "aria-label": "Breadcrumb" }, el("a", { href: "#/library" }, "Library"),
      el("span", { "aria-hidden": "true" }, "›"), el("span", null, doc.document.title)),
    el("h1", null, `Chapter boundaries: ${doc.document.title}`),
    el("p", { class: "lede" }, `Proposed from ${prop.source === "bookmarks" ? "the PDF's bookmarks" : prop.source === "headings" ? "heading cues" : "nothing (single unit)"}. `
      + "Rename, move, add, or remove boundaries, then confirm. Rendering is possible only after confirmation."),
    notice, list, el("div", { class: "boundaries-actions" }, confirmBtn),
    el("h2", null, "Pages"), el("p", { class: "card-sub" }, "Use “Add boundary here” on the page where a chapter starts."), grid);
  view.append(page);
  drawList();
  drawMarkers();

  // Thumbnails are fetched with the session token and shown via blob: URLs (four at a time).
  (async () => {
    const imgs = [...grid.querySelectorAll(".thumb")];
    let next = 0;
    async function worker() {
      while (st.alive && next < imgs.length) {
        const t = imgs[next++];
        try {
          const url = await blobUrl(`/api/documents/${documentId}/pages/${t.dataset.page}/thumbnail`);
          st.urls.push(url);
          t.querySelector("img").src = url;
        } catch (e) { /* leave blank */ }
      }
    }
    await Promise.all([worker(), worker(), worker(), worker()]);
  })();

  return {
    destroy() {
      st.alive = false;
      for (const u of st.urls) URL.revokeObjectURL(u);
    },
  };
}
