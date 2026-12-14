// App entry: token capture, settings, and the hash router.

import { api, captureToken } from "./api.js";
import { clear, el, toast } from "./dom.js";
import { closeTopDialog, installKeyboard, toggleHelp } from "./keyboard.js";

captureToken();

export const app = {
  settings: null,
  current: null, // the active view object (has optional destroy())
};

export function applySettings(s) {
  app.settings = s;
  const root = document.documentElement;
  root.dataset.theme = s.theme || "light";
  const tt = document.getElementById("theme-toggle");
  if (tt) tt.setAttribute("aria-label", root.dataset.theme === "dark" ? "Switch to light theme" : "Switch to dark theme");
  root.style.setProperty("--font-size", `${s.font_size || 18}px`);
  root.classList.toggle("hide-corrections", s["view.show_corrections"] === false);
  for (const [name, on] of Object.entries(s.overlays || {})) {
    root.classList.toggle(`hide-${name.replace("_", "-")}`, !on);
  }
}

export async function saveSettings(patch) {
  try {
    applySettings(await api.patch("/api/settings", patch));
  } catch (e) {
    toast(e.message);
  }
  return app.settings;
}

const routes = [
  [/^#\/library$/, () => import("./library.js").then((m) => m.renderLibrary())],
  [/^#\/import$/, () => import("./import.js").then((m) => m.renderImport())],
  [/^#\/documents\/([^/]+)\/boundaries$/, (id) => import("./boundaries.js").then((m) => m.renderBoundaries(id))],
  [/^#\/units\/([^/]+)$/, (id) => import("./reader.js").then((m) => m.renderReader(id))],
  [/^#\/settings$/, () => import("./settings.js").then((m) => m.renderSettings())],
];

function markNav(hash) {
  const section = hash.startsWith("#/import") ? "import" : hash.startsWith("#/settings") ? "settings" : "library";
  for (const a of document.querySelectorAll(".app-nav a")) {
    if (a.dataset.nav === section) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
}

function installChrome() {
  document.getElementById("theme-toggle").addEventListener("click", () =>
    saveSettings({ theme: app.settings && app.settings.theme === "dark" ? "light" : "dark" }));
  document.getElementById("help-button").addEventListener("click", toggleHelp);
  // Clicking the dimmed backdrop (the dialog root itself, not a dialog) closes the top dialog.
  document.getElementById("dialog-root").addEventListener("click", (e) => {
    if (e.target === e.currentTarget) closeTopDialog();
  });
}

async function route() {
  const hash = window.location.hash || "#/library";
  markNav(hash);
  clear(document.getElementById("dialog-root")); // a dialog belongs to the view that opened it
  window.scrollTo(0, 0);
  if (app.current && app.current.destroy) app.current.destroy();
  app.current = null;
  const view = document.getElementById("view");
  for (const [re, handler] of routes) {
    const m = hash.match(re);
    if (m) {
      try {
        app.current = (await handler(...m.slice(1))) || null;
      } catch (e) {
        clear(view).append(el("p", { class: "error" }, e.message || String(e)));
      }
      return;
    }
  }
  window.location.hash = "#/library";
}

async function start() {
  try {
    applySettings(await api.get("/api/settings"));
  } catch (e) {
    const view = document.getElementById("view");
    clear(view).append(
      el("h1", null, "Session token missing"),
      el("p", null, "Open the link printed by `uv run philreader` in the terminal (it carries a session token)."),
    );
    return;
  }
  installKeyboard();
  installChrome();
  window.addEventListener("hashchange", route);
  await route();
  document.body.dataset.ready = "1";
}

start();
