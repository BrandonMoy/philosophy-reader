// Library: documents with their reading units and rendering progress.

import { api } from "./api.js";
import { clear, el } from "./dom.js";

export async function renderLibrary() {
  const view = clear(document.getElementById("view"));
  view.append(el("h1", null, "Library"));
  const docs = await api.get("/api/documents");
  if (!docs.length) {
    view.append(el("p", { class: "muted" }, "No documents yet. ",
      el("a", { href: "#/import" }, "Import a PDF or paste a chapter"), "."));
    return null;
  }
  const list = el("ul", { class: "doc-list" });
  for (const d of docs) {
    const units = el("ul", { class: "units" });
    for (const u of d.units) {
      const state = u.chunks_total && u.chunks_ready === u.chunks_total ? "rendered"
        : u.chunks_ready ? `${u.chunks_ready}/${u.chunks_total} rows rendered` : "not rendered";
      units.append(el("li", null, el("a", { href: `#/units/${u.id}`, "data-unit": u.id }, u.title),
        " ", el("span", { class: "muted" }, `(${state})`)));
    }
    const meta = `${d.kind === "pdf" ? "PDF" : "Pasted text"} · ${d.units_rendered}/${d.units_total} units rendered`;
    const li = el("li", null,
      el("strong", null, d.title), " ", el("span", { class: "muted" }, meta));
    if (d.kind === "pdf") {
      li.append(" ", el("a", { href: `#/documents/${d.id}/boundaries` },
        d.boundary_status === "confirmed" ? "Edit chapter boundaries" : "Confirm chapter boundaries"));
    }
    li.append(units);
    list.append(li);
  }
  view.append(list);
  return null;
}
