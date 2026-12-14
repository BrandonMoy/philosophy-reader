// Library: documents with their reading units and rendering progress.

import { api } from "./api.js";
import { clear, el, progressBar, toast } from "./dom.js";
import { mountQualityBanner } from "./repair.js";

function unitState(u) {
  if (u.chunks_total && u.chunks_ready === u.chunks_total) return "rendered";
  if (u.chunks_ready) return `${u.chunks_ready}/${u.chunks_total} rows rendered`;
  return "not rendered";
}

// A small confirmation dialog in #dialog-root. Resolves true when the action is confirmed.
function confirmDialog({ title, body, action, danger }) {
  return new Promise((resolve) => {
    const root = document.getElementById("dialog-root");
    const ok = el("button", { class: danger ? "danger" : "primary", type: "button" }, action);
    const cancel = el("button", { type: "button" }, "Cancel");
    const dlg = el("div", { class: "dialog", role: "dialog", "aria-label": title, id: "library-dialog" },
      el("h2", null, title), ...body.map((p) => el("p", { class: "muted" }, p)),
      el("div", { class: "actions" }, cancel, ok));
    const done = (value) => { dlg.remove(); document.removeEventListener("keydown", onKey, true); resolve(value); };
    const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); done(false); } };
    cancel.addEventListener("click", () => done(false));
    ok.addEventListener("click", () => done(true));
    document.addEventListener("keydown", onKey, true);
    root.append(dlg);
    cancel.focus();
  });
}

async function deleteDocument(d) {
  const ok = await confirmDialog({
    title: `Delete “${d.title}”?`,
    body: [
      "This permanently deletes the document, its stored original, every chapter, rendering, edit, glossary entry and background note. It cannot be undone.",
      "The model call log and cost history are kept, so importing the same file again reuses earlier renderings at no cost.",
    ],
    action: "Delete permanently", danger: true,
  });
  if (!ok) return;
  try {
    await api.del(`/api/documents/${d.id}`);
    toast(`Deleted “${d.title}”.`);
    await renderLibrary();
  } catch (e) {
    toast(e.message);
  }
}

// Extractor 1.2.0 separates footnote markers from words; 1.4.0 records italic words, which are glossed when
// they are foreign. Earlier imports can be brought up to date.
function structureIsOld(d) {
  const m = (d.extractor_version || "").match(/philreader-extract (\d+)\.(\d+)/);
  return !!m && (Number(m[1]) < 1 || (Number(m[1]) === 1 && Number(m[2]) < 4));
}

async function reextractDocument(d, button) {
  const confirmed = d.boundary_status === "confirmed";
  const old = structureIsOld(d);
  const ok = await confirmDialog({
    title: old ? `Update text structure of “${d.title}”?` : `Re-extract “${d.title}”?`,
    body: [
      old
        ? "Records italic words, separates footnote markers from words, and keeps page markers out of the text. The earlier extraction, chapters and renderings are kept and stay readable, marked as made from the older extraction."
        : "Runs the current text extractor over the original PDF again. The earlier extraction, chapters and renderings are kept.",
      confirmed
        ? "Your confirmed chapter boundaries are carried over to the new text; check and confirm them to read the new extraction. Rows whose text did not change reuse their cached renderings at no cost."
        : "You then confirm the chapter boundaries as after an import.",
    ],
    action: "Re-extract",
  });
  if (!ok) return;
  button.disabled = true;
  button.textContent = "Re-extracting…";
  try {
    const res = await api.post(`/api/documents/${d.id}/reextract`);
    if (!res.changed) {
      toast("The extractor produced the same text as before; nothing changed.");
      await renderLibrary();
      return;
    }
    window.location.hash = `#/documents/${d.id}/boundaries`;
  } catch (e) {
    toast(e.message);
    button.disabled = false;
    button.textContent = old ? "Update text structure" : "Re-extract";
  }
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
    const actions = el("div", { class: "doc-actions" });
    const head = el("div", { class: "doc-head" },
      el("span", { class: "doc-kind", "aria-hidden": "true" }, d.kind === "pdf" ? "PDF" : "TXT"),
      el("div", { class: "doc-title" }, el("strong", null, d.title),
        el("span", { class: "doc-meta", title: d.extractor_version || "" }, meta)),
      actions);
    if (d.kind === "pdf") {
      const confirmed = d.boundary_status === "confirmed";
      actions.append(el("a", { class: `button${confirmed ? "" : " primary"}`, href: `#/documents/${d.id}/boundaries` },
        confirmed ? "Edit chapter boundaries" : "Confirm chapter boundaries"));
      const reextract = el("button", { type: "button", class: "ghost reextract", "data-doc": d.id,
        "aria-label": `Re-extract ${d.title}`, title: "Run the text extractor over the original PDF again" },
        structureIsOld(d) ? "Update text structure" : "Re-extract");
      reextract.addEventListener("click", () => reextractDocument(d, reextract));
      actions.append(reextract);
    }
    const remove = el("button", { type: "button", class: "ghost danger delete-doc", "data-doc": d.id,
      "aria-label": `Delete ${d.title}`, title: "Delete this document permanently" }, "Delete");
    remove.addEventListener("click", () => deleteDocument(d));
    actions.append(remove);
    const li = el("li", null, head);
    if (d.quality === "damaged" || d.quality === "unusable") {
      const slot = el("div", { class: "quality-slot" });
      li.append(slot);
      mountQualityBanner(slot, d.id);
    }
    if (d.units.length) li.append(units);
    list.append(li);
  }
  page.append(list);
  return null;
}
