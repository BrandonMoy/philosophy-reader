// Safe DOM helpers: every piece of source or model text goes in through textContent or
// Text nodes, never innerHTML (Principle XIV).

export function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  if (attrs) {
    for (const [key, value] of Object.entries(attrs)) {
      if (value === undefined || value === null || value === false) continue;
      if (key === "class") node.className = value;
      else if (key === "dataset") Object.assign(node.dataset, value);
      else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2), value);
      else if (key === "text") node.textContent = value;
      else if (value === true) node.setAttribute(key, "");
      else node.setAttribute(key, String(value));
    }
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

export function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
  return node;
}

let toastTimer = null;
export function toast(message, ms = 4000) {
  const t = document.getElementById("toast");
  if (!t) return;
  t.textContent = message;
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, ms);
}

export function status(message) {
  const s = document.getElementById("app-status");
  if (s) s.textContent = message || "";
}

export function isTextInput(target) {
  if (!target) return false;
  const tag = (target.tagName || "").toLowerCase();
  return tag === "input" || tag === "textarea" || tag === "select" || target.isContentEditable;
}

// A thin progress bar; the fill width goes through the CSSOM (the CSP forbids style attributes).
export function progressBar(done, total, label) {
  const frac = total ? Math.max(0, Math.min(1, done / total)) : 0;
  const bar = el("span", { class: `progress${total && done >= total ? " done" : ""}`, role: "progressbar",
    "aria-valuemin": "0", "aria-valuemax": String(total || 0), "aria-valuenow": String(done || 0),
    "aria-label": label || "Progress" }, el("span"));
  bar.style.setProperty("--p", String(frac));
  return bar;
}

export function formatUsd(v) {
  if (v === null || v === undefined) return "–";
  return "$" + Number(v).toFixed(v < 0.1 ? 3 : 2);
}
