// Library: documents with their reading units and rendering progress.

import { api } from "./api.js";
import { clear, el, progressBar } from "./dom.js";

function unitState(u) {
  if (u.chunks_total && u.chunks_ready === u.chunks_total) return "rendered";
  if (u.chunks_ready) return `${u.chunks_ready}/${u.chunks_total} rows rendered`;
  return "not rendered";
}

export async function renderLibrary() {
  const view = clear(document.getElementById("view"));
  const page = el("div", { class: "page" });
  view.append(page);
  const docs = await api.get("/api/documents");
  page.append(el("div", { class: "page-head" },
    el("div", null, el("h1", null, "Library"),
      el("p", { class: "muted" }, docs.length
        ? `${docs.length} document${docs.length === 1 ? "" : "s"} · open a chapter to read it side by side with its plain-English rendering.`
        : "Your documents and chapters appear here.")),
    docs.length ? el("a", { class: "button primary", href: "#/import" }, "+ Import") : null));
  if (!docs.length) {
    page.append(el("div", { class: "empty-state" },
      el("div", { class: "glyph", "aria-hidden": "true" }, "φ"),
      el("h2", null, "No documents yet"),
      el("p", null, "Import a PDF or paste a chapter to start reading."),
      el("a", { class: "button primary", href: "#/import" }, "Import a PDF or paste a chapter")));
    return null;
  }
  const list = el("ul", { class: "doc-list" });
  for (const d of docs) {
    const units = el("ul", { class: "units" });
    for (const u of d.units) {
      units.append(el("li", null,
        el("a", { href: `#/units/${u.id}`, "data-unit": u.id, title: u.title }, u.title),
        progressBar(u.chunks_ready || 0, u.chunks_total || 0, `${u.title}: rendering progress`),
        el("span", { class: "state" }, unitState(u))));
    }
    const meta = `${d.kind === "pdf" ? "PDF" : "Pasted text"} · ${d.units_rendered}/${d.units_total} units rendered`;
    const head = el("div", { class: "doc-head" },
      el("span", { class: "doc-kind", "aria-hidden": "true" }, d.kind === "pdf" ? "PDF" : "TXT"),
      el("div", { class: "doc-title" }, el("strong", null, d.title), el("span", { class: "doc-meta" }, meta)));
    if (d.kind === "pdf") {
      const confirmed = d.boundary_status === "confirmed";
      head.append(el("a", { class: `button${confirmed ? "" : " primary"}`, href: `#/documents/${d.id}/boundaries` },
        confirmed ? "Edit chapter boundaries" : "Confirm chapter boundaries"));
    }
    const li = el("li", null, head);
    if (d.units.length) li.append(units);
    list.append(li);
  }
  page.append(list);
  return null;
}
