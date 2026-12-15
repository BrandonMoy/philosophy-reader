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

const KEY_LABELS = { Escape: "Esc", Space: "Space", ArrowDown: "↓", ArrowUp: "↑", Backspace: "⌫" };

function keyOrder(a, b) {
  // Letters first (lower before upper), then digits, then symbols.
  const rank = (k) => (/^[a-z]$/.test(k) ? 0 : /^[A-Z]$/.test(k) ? 1 : /^[0-9]$/.test(k) ? 2 : k.length > 1 ? 3 : 4);
  return rank(a.key) - rank(b.key) || a.key.localeCompare(b.key);
}

export function toggleHelp() {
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
  h.textContent = "Keyboard shortcuts";
  dlg.append(h);
  const all = listBindings().sort(keyOrder);
  const grid = document.createElement("div");
  grid.className = "kbd-grid";
  const half = Math.ceil(all.length / 2);
  for (const part of [all.slice(0, half), all.slice(half)]) {
    const table = document.createElement("table");
    for (const { key, description } of part) {
      const tr = document.createElement("tr");
      const k = document.createElement("td");
      const kbd = document.createElement("kbd");
      kbd.textContent = KEY_LABELS[key] || key;
      k.append(kbd);
      const d = document.createElement("td");
      d.textContent = description;
      tr.append(k, d);
      table.append(tr);
    }
    grid.append(table);
  }
  dlg.append(grid);
  const actions = document.createElement("div");
  actions.className = "actions";
  const close = document.createElement("button");
  close.type = "button";
  close.textContent = "Close (Esc)";
  close.addEventListener("click", () => dlg.remove());
  actions.append(close);
  dlg.append(actions);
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
