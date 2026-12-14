// Settings: reading preferences, overlays, self-check, model status, and the call log (FR-035).

import { api } from "./api.js";
import { clear, el, formatUsd, toast } from "./dom.js";
import { app, saveSettings } from "./main.js";

const OVERLAYS = [
  ["terms", "Term underlines", "1"],
  ["hover", "Hover highlighting", "2"],
  ["background", "Background markers", "3"],
  ["role_notes", "Role notes", "4"],
  ["glosses", "Glosses and notes", "6"],
  ["flags", "Check flags", "7"],
];
const FONT_MIN = 14, FONT_MAX = 28, FONT_DEFAULT = 18;

function checkbox(id, label, checked, onChange, key) {
  const input = el("input", { type: "checkbox", id, checked });
  input.addEventListener("change", () => onChange(input.checked));
  return el("label", { class: "check", for: id }, input, el("span", null, label), key ? el("kbd", { title: `Key ${key}` }, key) : null);
}

export async function renderSettings() {
  const view = clear(document.getElementById("view"));
  const page = el("div", { class: "page-wide" });
  view.append(page);
  const [s, health, summary, calls] = await Promise.all([
    api.get("/api/settings"), api.get("/api/health"), api.get("/api/self-check/summary"), api.get("/api/calls?limit=100"),
  ]);
  page.append(el("div", { class: "page-head" }, el("div", null, el("h1", null, "Settings"),
    el("p", { class: "muted" }, "Preferences are saved as you change them and stay on this computer."))));

  // Reading
  const theme = el("select", { id: "theme" },
    el("option", { value: "light", selected: s.theme === "light" }, "Light"),
    el("option", { value: "dark", selected: s.theme === "dark" }, "Dark"));
  theme.addEventListener("change", () => saveSettings({ theme: theme.value }));
  const sizeOut = el("output", { for: "font-size", class: "muted" }, `${s.font_size}px`);
  const size = el("input", { id: "font-size", type: "range", min: String(FONT_MIN), max: String(FONT_MAX), step: "1",
    value: String(s.font_size), "aria-label": "Text size in pixels" });
  size.addEventListener("input", () => { sizeOut.textContent = `${size.value}px`; });
  size.addEventListener("change", () => {
    const v = Math.max(FONT_MIN, Math.min(FONT_MAX, Number(size.value) || FONT_DEFAULT));
    saveSettings({ font_size: v });
  });
  const reading = el("section", { class: "card form" }, el("h2", null, "Reading"),
    el("div", { class: "field-row" }, el("span", null, "Theme"), theme),
    el("div", { class: "field-row" },
      el("span", null, "Text size", el("span", { class: "hint" }, "Keys + − 0 in the reader")),
      el("span", { class: "form-actions" }, size, sizeOut)),
    el("div", { class: "overlay-list" },
      ...OVERLAYS.map(([key, label, k]) => checkbox(`overlay-${key}`, label, s.overlays[key],
        (on) => saveSettings({ overlays: { [key]: on } }), k))));

  // Self-check
  const pct = (x) => (x === null || x === undefined ? "–" : `${Math.round(x * 100)}%`);
  const sc = el("section", { class: "card form" }, el("h2", null, "Optional self-check"),
    el("p", { class: "card-sub" }, "In focus mode, ask “Got the main claim?” before and after revealing a row. Answers stay on this computer."),
    checkbox("self-check", "Ask the self-check question in focus mode", s.self_check, (on) => saveSettings({ self_check: on })),
    el("div", { class: "stat-row", id: "self-check-summary",
      "aria-label": `${summary.answered} answered · “yes” before reveal: ${pct(summary.before_yes_share)} · after: ${pct(summary.after_yes_share)}` },
    el("div", { class: "stat" }, el("b", null, String(summary.answered)), el("span", null, "answered")),
    el("div", { class: "stat" }, el("b", null, pct(summary.before_yes_share)), el("span", null, "“yes” before reveal")),
    el("div", { class: "stat" }, el("b", null, pct(summary.after_yes_share)), el("span", null, "“yes” after reveal"))));

  // Model and key
  const m = health.model;
  const modelSection = el("section", { class: "card" }, el("h2", null, "Model"),
    el("dl", { class: "kv" },
      el("dt", null, "API key"),
      el("dd", null, health.key_configured ? "Stored in Windows Credential Manager"
        : el("span", { class: "error" }, "Not set — run ", el("code", null, "uv run philreader set-key"))),
      el("dt", null, "Profile"), el("dd", null, `${health.profile.id} ${health.profile.version}`),
      el("dt", null, "Family"), el("dd", null, m.family),
      el("dt", null, m.pinned ? "Pinned to" : "Using"), el("dd", null, el("code", null, m.resolved || "(not resolved yet)")),
      m.resolved_at ? el("dt", null, "Checked") : null,
      m.resolved_at ? el("dd", null, `${m.resolved_at.slice(0, 16).replace("T", " ")} UTC`) : null));
  if (m.previous && !m.pinned) {
    modelSection.append(el("p", { class: "notice model-change-notice" },
      `Now using ${m.resolved}; renderings made earlier keep their original model (${m.previous}). `,
      "Output quality can change with a new model: consider running ", el("code", null, "uv run philreader eval"), "."));
  }
  page.append(el("div", { class: "settings-grid" }, reading, el("div", null, sc, modelSection)));

  // Call log
  const table = el("table", { class: "call-log" },
    el("thead", null, el("tr", null, ...["When (UTC)", "Purpose", "Requested", "Served", "Tokens in/out", "Est. cost", "Status"]
      .map((h) => el("th", null, h)))));
  const body = el("tbody");
  let total = 0;
  for (const c of calls) {
    total += c.est_cost_usd || 0;
    const u = c.usage || {};
    const tokensIn = (u.input_tokens || 0) + (u.cache_read_input_tokens || 0) + (u.cache_creation_input_tokens || 0);
    body.append(el("tr", { class: c.cache_hit ? "cache-hit" : "" },
      el("td", null, (c.started_at || "").slice(0, 19).replace("T", " ")),
      el("td", null, c.purpose),
      el("td", null, c.model_resolved),
      el("td", null, c.served_differs ? `${c.model_served} (fallback)` : (c.model_served || "")),
      el("td", null, c.cache_hit ? "cached" : `${tokensIn.toLocaleString()} / ${(u.output_tokens || 0).toLocaleString()}`),
      el("td", null, formatUsd(c.est_cost_usd)),
      el("td", { class: c.status === "error" && !c.cache_hit ? "error" : "" },
        c.cache_hit ? "cache hit (free)" : c.status + (c.error ? `: ${c.error.slice(0, 80)}` : ""))));
  }
  if (!calls.length) body.append(el("tr", null, el("td", { colspan: "7", class: "muted" }, "No model calls yet.")));
  table.append(body);
  page.append(el("section", { class: "card" }, el("h2", null, "Model call log"),
    el("p", { class: "card-sub" }, `Last ${calls.length} calls · estimated total ${formatUsd(total)}. Identical requests are served from the log at no cost.`),
    el("div", { class: "table-wrap" }, table)));
  return null;
}

export { toast, app };
