// Import: paste text (title + text) or upload a PDF.

import { api, upload } from "./api.js";
import { clear, el, toast } from "./dom.js";

export async function renderImport() {
  const view = clear(document.getElementById("view"));
  view.append(el("h1", null, "Import"));

  // --- PDF ---
  const fileInput = el("input", { type: "file", accept: "application/pdf,.pdf", id: "pdf-file" });
  const pdfStatus = el("p", { class: "muted", role: "status" });
  const pdfButton = el("button", { class: "primary", type: "submit" }, "Import PDF");
  const pdfForm = el("form", { class: "form", id: "pdf-form" },
    el("h2", null, "PDF with a text layer"),
    el("label", null, "PDF file", fileInput),
    el("div", null, pdfButton), pdfStatus);
  pdfForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const file = fileInput.files && fileInput.files[0];
    if (!file) { pdfStatus.textContent = "Choose a PDF file first."; return; }
    pdfButton.disabled = true;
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
  const pasteButton = el("button", { class: "primary", type: "submit" }, "Import text");
  const pasteForm = el("form", { class: "form", id: "paste-form" },
    el("h2", null, "Paste text"),
    el("label", null, "Title", title),
    el("label", null, "Text", text),
    el("div", null, pasteButton));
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

  view.append(pasteForm, el("hr"), pdfForm);
  return null;
}
