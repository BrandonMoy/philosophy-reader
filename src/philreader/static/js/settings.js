// Settings: reading preferences, overlays, self-check, model status, and the call log (FR-035).

import { api } from "./api.js";
import { clear, el, formatUsd, toast } from "./dom.js";
import { app, saveSettings } from "./main.js";

const OVERLAYS = [
  ["terms", "Term underlines", "1"],
  ["hover", "Hover highlighting", "2"],
  ["background", "Background markers", "3"],
  ["role_notes", "Role notes", "4"],
];

function checkbox(id, label, checked, onChange) {
  const input = el("input", { type: "checkbox", id, checked });
  input.addEventListener("change", () => onChange(input.checked));
  return el("label", { class: "check", for: id }, input, " ", label);
}

export async function renderSettings() {
  const view = clear(document.getElementById("view"));
  const [s, health, summary, calls] = await Promise.all([
    api.get("/api/settings"), api.get("/api/health"), api.get("/api/self-check/summary"), api.get("/api/calls?limit=100"),
  ]);
  view.append(el("h1", null, "Settings"));

  // Reading
  const theme = el("select", { id: "theme" },
    el("option", { value: "light", selected: s.theme === "light" }, "Light"),
    el("option", { value: "dark", selected: s.theme === "dark" }, "Dark"));
  theme.addEventListener("change", () => saveSettings({ theme: theme.value }));
  const size = el("input", { id: "font-size", type: "number", min: "14", max: "28", step: "1", value: String(s.font_size) });
  size.addEventListener("change", () => {
    const v = Math.max(14, Math.min(28, Number(size.value) || 18));
    size.value = String(v);
    saveSettings({ font_size: v });
  });
  view.append(el("section", { class: "form" }, el("h2", null, "Reading"),
    el("label", null, "Theme", theme),
    el("label", null, "Text size (14–28 px; keys + − 0)", size),
    ...OVERLAYS.map(([key, label, k]) => checkbox(`overlay-${key}`, `${label} (key ${k})`, s.overlays[key],
      (on) => saveSettings({ overlays: { [key]: on } })))));

  // Self-check
  const sc = el("section", { class: "form" }, el("h2", null, "Optional self-check"),
    el("p", { class: "muted" }, "In focus mode, ask “Got the main claim?” before and after revealing a row. Answers stay on this computer."),
    checkbox("self-check", "Ask the self-check question in focus mode", s.self_check, (on) => saveSettings({ self_check: on })));
  const pct = (x) => (x === null || x === undefined ? "–" : `${Math.round(x * 100)}%`);
  sc.append(el("p", { id: "self-check-summary" },
    `${summary.answered} answered · “yes” before reveal: ${pct(summary.before_yes_share)} · after: ${pct(summary.after_yes_share)}`));
  view.append(sc);

  // Model and key
  const m = health.model;
  const modelSection = el("section", { class: "form" }, el("h2", null, "Model"),
    el("p", null, `API key: ${health.key_configured ? "stored in Windows Credential Manager" : "not set — run `uv run philreader set-key`"}`),
    el("p", null, `Profile ${health.profile.id} ${health.profile.version} · family ${m.family} · `,
      m.pinned ? `pinned to ${m.resolved}` : `using ${m.resolved || "(not resolved yet)"}`,
      m.resolved_at ? ` (checked ${m.resolved_at.slice(0, 16).replace("T", " ")} UTC)` : ""));
  if (m.previous && !m.pinned) {
    modelSection.append(el("p", { class: "notice model-change-notice" },
      `Now using ${m.resolved}; renderings made earlier keep their original model (${m.previous}). `,
      "Output quality can change with a new model: consider running ", el("code", null, "uv run philreader eval"), "."));
  }
  view.append(modelSection);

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
      el("td", null, c.cache_hit ? "cached" : `${tokensIn} / ${u.output_tokens || 0}`),
      el("td", null, formatUsd(c.est_cost_usd)),
      el("td", null, c.cache_hit ? "cache hit (free)" : c.status + (c.error ? `: ${c.error.slice(0, 80)}` : ""))));
  }
  table.append(body);
  view.append(el("section", null, el("h2", null, "Model call log"),
    el("p", { class: "muted" }, `Last ${calls.length} calls · estimated total ${formatUsd(total)}. Identical requests are served from the log at no cost.`),
    table));
  return null;
}

export { toast, app };
