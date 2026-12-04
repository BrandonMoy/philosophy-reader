// Keyboard map (research R16). Views register handlers; single-letter keys are ignored
// while focus is in a text input. Every action is also reachable by mouse.

import { isTextInput } from "./dom.js";

const bindings = new Map(); // key -> {handler, description, scope}
let installed = false;
let interceptor = null; // a function(event) -> bool that may consume keys first (e.g. self-check)

export function register(key, description, handler, scope = "global") {
  bindings.set(key, { handler, description, scope });
}

export function unregister(key) {
  bindings.delete(key);
}

export function unregisterScope(scope) {
  for (const [k, v] of bindings) if (v.scope === scope) bindings.delete(k);
}

export function setInterceptor(fn) {
  interceptor = fn;
}

window.__prKeys = () => listBindings().map((b) => b.key);

export function listBindings() {
  return [...bindings.entries()].map(([key, v]) => ({ key, description: v.description }));
}

function keyName(e) {
  if (e.key === " ") return "Space";
  return e.key;
}

export function installKeyboard() {
  if (installed) return;
  installed = true;
  register("?", "Show keyboard help", toggleHelp);
  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const name = keyName(e);
    if (name !== "Escape" && isTextInput(e.target)) return;
    if (name === "Escape" && closeTopDialog()) {
      e.preventDefault();
      return;
    }
    if (interceptor && interceptor(e, name)) {
      e.preventDefault();
      return;
    }
    const b = bindings.get(name);
    if (!b) return;
    if (name === "Space" || name === "Tab") {
      // Space only acts when a view claims it; keep browser default otherwise.
    }
    e.preventDefault();
    b.handler(e);
  });
}

function toggleHelp() {
  const existing = document.getElementById("keyboard-help");
  if (existing) {
    existing.remove();
    return;
  }
  const dlg = document.createElement("div");
  dlg.id = "keyboard-help";
  dlg.className = "dialog";
  dlg.setAttribute("role", "dialog");
  dlg.setAttribute("aria-label", "Keyboard help");
  const h = document.createElement("h2");
  h.textContent = "Keyboard";
  dlg.append(h);
  const table = document.createElement("table");
  for (const { key, description } of listBindings().sort((a, b) => a.key.localeCompare(b.key))) {
    const tr = document.createElement("tr");
    const k = document.createElement("td");
    const kbd = document.createElement("kbd");
    kbd.textContent = key;
    k.append(kbd);
    const d = document.createElement("td");
    d.textContent = description;
    tr.append(k, d);
    table.append(tr);
  }
  dlg.append(table);
  const close = document.createElement("button");
  close.textContent = "Close (Esc)";
  close.addEventListener("click", () => dlg.remove());
  dlg.append(close);
  document.getElementById("dialog-root").append(dlg);
  close.focus();
}

export function closeTopDialog() {
  const root = document.getElementById("dialog-root");
  const last = root && root.lastElementChild;
  if (last) {
    last.remove();
    return true;
  }
  return false;
}
