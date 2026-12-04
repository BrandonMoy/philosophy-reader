// Chapter-boundary confirmation (implemented in T099).
import { clear, el } from "./dom.js";

export async function renderBoundaries(documentId) {
  const view = clear(document.getElementById("view"));
  view.append(el("h1", null, "Chapter boundaries"));
  return null;
}
