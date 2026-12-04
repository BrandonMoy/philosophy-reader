// Settings view (completed in T126).
import { clear, el } from "./dom.js";

export async function renderSettings() {
  const view = clear(document.getElementById("view"));
  view.append(el("h1", null, "Settings"));
  return null;
}
