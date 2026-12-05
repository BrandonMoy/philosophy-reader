// Import: paste text (title + text) or upload a PDF.

import { api, upload } from "./api.js";
import { clear, el, toast } from "./dom.js";

export async function renderImport() {
  const view = clear(document.getElementById("view"));
  const page = el("div", { class: "page-wide" });
  view.append(page);
  page.append(el("div", { class: "page-head" }, el("div", null, el("h1", null, "Import"),
    el("p", { class: "muted" }, "Paste a chapter, or bring in a PDF that has a text layer. Nothing is sent to the model until you choose to render."))));

  // --- PDF ---
  const fileInput = el("input", { type: "file", accept: "application/pdf,.pdf", id: "pdf-file", "aria-label": "PDF file" });
  const fileName = el("span", { class: "dz-file" });
  const zone = el("label", { class: "dropzone", for: "pdf-file" },
    el("span", { class: "dz-glyph", "aria-hidden": "true" }, "⇪"),
    el("span", { class: "dz-title" }, "Drop a PDF here"),
    el("span", null, "or click to choose a file"),
    fileName, fileInput);
  const showFile = () => {
    const f = fileInput.files && fileInput.files[0];
    fileName.textContent = f ? f.name : "";
  };
  fileInput.addEventListener("change", showFile);
  for (const [type, on] of [["dragenter", true], ["dragover", true], ["dragleave", false], ["drop", false]]) {
    fileInput.addEventListener(type, () => zone.classList.toggle("dragging", on));
  }
  const pdfStatus = el("p", { class: "muted", role: "status" });
  const pdfButton = el("button", { class: "primary", type: "submit" }, "Import PDF");
  const pdfForm = el("form", { class: "form card", id: "pdf-form" },
    el("h2", null, "PDF with a text layer"),
    el("p", { class: "card-sub" }, "Chapters are proposed from bookmarks or headings; you confirm them next."),
    zone,
    el("div", { class: "form-actions" }, pdfButton), pdfStatus);
  pdfForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const file = fileInput.files && fileInput.files[0];
    if (!file) { pdfStatus.textContent = "Choose a PDF file first."; pdfStatus.className = "error"; return; }
    pdfButton.disabled = true;
    pdfStatus.className = "muted";
    pdfStatus.textContent = "Importing… (extracting text, finding chapters)";
    try {
      const res = await upload("/api/documents/pdf", file);
      window.location.hash = `#/documents/${res.document.id}/boundaries`;
    } catch (err) {
      pdfStatus.textContent = err.code === "no_text_layer"
        ? "This PDF has no extractable text (it may be a scan). Nothing was imported."
        : err.message;
      pdfStatus.className = "error";
    } finally {
      pdfButton.disabled = false;
    }
  });

  // --- Paste ---
  const title = el("input", { type: "text", id: "paste-title", maxlength: "300", placeholder: "e.g. Kant, Critique, Introduction" });
  const text = el("textarea", { id: "paste-text", placeholder: "Paste a chapter here. Separate paragraphs with a blank line." });
  const count = el("span", { class: "muted" });
  const updateCount = () => {
    const words = text.value.trim() ? text.value.trim().split(/\s+/).length : 0;
    const paras = text.value.split(/\n\s*\n/).filter((p) => p.trim()).length;
    count.textContent = words ? `${words.toLocaleString()} words · ${paras} paragraph${paras === 1 ? "" : "s"}` : "";
  };
  text.addEventListener("input", updateCount);
  const pasteButton = el("button", { class: "primary", type: "submit" }, "Import text");
  const pasteForm = el("form", { class: "form card", id: "paste-form" },
    el("h2", null, "Paste text"),
    el("label", null, "Title", title),
    el("label", null, "Text", text),
    el("div", { class: "form-actions" }, pasteButton, count));
  pasteForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!text.value.trim()) { toast("Paste some text first."); return; }
    pasteButton.disabled = true;
    try {
      const res = await api.post("/api/documents/text", { title: title.value, text: text.value });
      window.location.hash = `#/units/${res.reading_unit_id}`;
    } catch (err) {
      toast(err.message);
    } finally {
      pasteButton.disabled = false;
    }
  });

  page.append(el("div", { class: "import-grid" }, pasteForm, pdfForm));
  return null;
}
