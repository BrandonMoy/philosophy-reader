// Source repair UI (specs/002-source-repair contracts/ui-repair-view.md).
// Quality banner and details panel. Nothing here blocks reading: the banner is slim, dismissible,
// and non-modal. All text goes in through textContent (el helpers).

import { api, streamEvents } from "./api.js";
import { el, formatUsd, progressBar, toast } from "./dom.js";

const REASON_LABELS = {
  unknown_word: "unfamiliar words",
  mixed_case: "capital letters inside words",
  digit_in_word: "digits inside words",
  stray_symbol: "stray symbols",
  run_together: "words run together",
  speck_line: "scanner specks",
};

// Replaceable by later steps; the default runs the estimate, confirmation, and progress flow below.
export const repairHooks = {
  startRepair: (docId, pages) => startRepair(docId, pages),
};

const dismissKey = (docId) => `qb-dismissed:${docId}`;

export function reasonText(reasons) {
  if (!reasons || !reasons.length) return "";
  return reasons.slice(0, 3).map((r) => `${r.count} ${REASON_LABELS[r.signal] || r.signal}`).join(", ");
}

function pageName(p) {
  return p.label ? `page ${p.label}` : `PDF page ${p.file_index + 1}`;
}

async function openDetails(docId, quality, viewOriginal) {
  const { openPanel } = await import("./panel.js");
  const bad = quality.pages.filter((p) => p.verdict !== "clean");
  openPanel("quality", docId, (p) => {
    p.append(el("div", { class: "panel-label" }, "Text quality"),
      el("h2", null, quality.verdict === "clean" ? "The text layer looks clean" : `The text layer is ${quality.verdict}`),
      el("p", { class: "muted" },
        "Scored locally from the PDF's text layer; no model was used. Unfamiliar words are only a hint, not proof of damage."));
    if (bad.length) {
      const list = el("ol", { class: "quality-pages" });
      const worst = quality.worst_pages.map((i) => bad.find((x) => x.file_index === i)).filter(Boolean);
      for (const pg of worst) {
        const item = el("li", { "data-page": pg.file_index },
          el("strong", null, pageName(pg)), " ",
          el("span", { class: "muted" }, `${pg.verdict} · ${reasonText(pg.reasons)}`));
        const actions = el("div", { class: "actions" },
          el("button", { type: "button", class: "ghost view-original", onclick: () => viewOriginal(pg) }, "View original page"),
          el("button", { type: "button", class: "ghost review-page", onclick: async () => (await import("./review.js")).openReview(docId, pg.file_index) }, "Review corrections"));
        if (quality.verdict === "damaged") {
          actions.append(el("button", { type: "button", class: "ghost repair-page",
            onclick: () => repairHooks.startRepair(docId, [pg.file_index]) }, "Repair this page"));
        }
        item.append(actions);
        list.append(item);
      }
      p.append(el("h3", null, `Worst pages (${worst.length} of ${bad.length} affected)`), list);
    }
    const s = quality.structure || {};
    p.append(el("h3", null, "Structure"),
      el("p", { class: "muted" },
        `Footnote markers found: ${s.footnote_markers_found ?? 0}, linked: ${s.linked ?? 0}. ` +
        `Paragraphs with a printed page number: ${s.printed_page_paragraphs ?? 0} of ${s.total_paragraphs ?? 0}.`));
  });
}

async function viewOriginalPage(docId, pg) {
  const { openPageImage } = await import("./pages.js");
  await openPageImage(pg.file_index, pg.label, docId);
}

// Returns the banner element, or null when the document is clean, not yet scored, or dismissed.
export async function qualityBanner(docId) {
  if (sessionStorage.getItem(dismissKey(docId))) return null;
  let quality;
  try {
    quality = await api.get(`/api/documents/${docId}/quality`);
  } catch (e) {
    return null;
  }
  if (quality.verdict === "clean") return null;
  const bad = quality.pages.filter((p) => p.verdict !== "clean").length;
  const banner = el("div", { class: "notice quality-banner", role: "status", "data-verdict": quality.verdict, "data-doc": docId });
  const message = quality.verdict === "unusable"
    ? "Text quality: unusable. Most of this text layer cannot be read, so repair will not be attempted."
    : `Text quality: damaged on ${bad} page${bad === 1 ? "" : "s"}.`;
  banner.append(el("span", { class: "quality-message" }, message), " ");
  banner.append(el("button", { type: "button", class: "ghost quality-details",
    onclick: () => openDetails(docId, quality, (pg) => viewOriginalPage(docId, pg)) }, "Details"));
  if (quality.verdict === "damaged") {
    banner.append(el("button", { type: "button", class: "ghost quality-repair",
      onclick: () => repairHooks.startRepair(docId, null) }, "Repair damaged pages"));
  }
  banner.append(el("button", { type: "button", class: "ghost quality-dismiss", "aria-label": "Dismiss",
    title: "Dismiss", onclick: () => { sessionStorage.setItem(dismissKey(docId), "1"); banner.remove(); } }, "×"));
  return banner;
}

export async function mountQualityBanner(container, docId) {
  const banner = await qualityBanner(docId);
  if (banner) container.append(banner);
}

// ---------- repair: one estimate, one confirmation (FR-008), progress while reading continues ----------

let activeStream = null;

async function startRepair(docId, pages) {
  const { openPanel, closePanel } = await import("./panel.js");
  let est;
  try {
    est = await api.post(`/api/documents/${docId}/repair/estimate`, pages && pages.length ? { pages } : {});
  } catch (e) {
    toast(e.message);
    return;
  }
  const range = est.est_usd_high === 0 ? "free (already paid for)" : `${formatUsd(est.est_usd_low)} – ${formatUsd(est.est_usd_high)}`;
  openPanel("repair", docId, (p) => {
    const run = el("button", { type: "button", class: "primary repair-confirm" }, "Repair");
    const cancel = el("button", { type: "button", class: "repair-cancel", onclick: () => closePanel() }, "Cancel");
    p.append(el("div", { class: "panel-label" }, "Repair"),
      el("h2", null, pages && pages.length === 1 ? "Repair this page" : "Repair damaged pages"),
      el("p", null, `${est.pages.length} page${est.pages.length === 1 ? "" : "s"} · ${est.groups_total} request${est.groups_total === 1 ? "" : "s"}` +
        (est.groups_cached ? ` (${est.groups_cached} already cached)` : "")),
      el("p", { class: "repair-estimate" }, `Estimated cost: ${range} · model ${est.model}`),
      el("p", { class: "muted" },
        "Only the damaged pages' text is sent, never page images. Clear fixes take effect right away and are marked in the text; unsure spots are left as they are and flagged. Nothing is changed in the stored original."),
      el("div", { class: "actions" }, cancel, run));
    run.addEventListener("click", async () => {
      run.disabled = true;
      try {
        await api.post(`/api/documents/${docId}/repair`, { estimate_id: est.estimate_id });
      } catch (e) {
        toast(e.message);
        run.disabled = false;
        return;
      }
      showProgress(p, docId);
    });
  });
}

function showProgress(panel, docId) {
  const status = el("p", { class: "repair-status", role: "status" }, "Starting…");
  const bar = el("div", { class: "repair-progress" }, progressBar(0, 1, "Repair progress"));
  for (const node of [...panel.querySelectorAll(".actions, .repair-estimate")]) node.remove();
  panel.append(bar, status);
  if (activeStream) activeStream.cancel();
  activeStream = streamEvents(`/api/documents/${docId}/repair/stream`, async (ev) => {
    if (ev.type === "repair_job") {
      bar.replaceChildren(progressBar(ev.done, ev.total, "Repair progress"));
      if (ev.status === "running") status.textContent = `Repairing… ${ev.done} of ${ev.total} · ${formatUsd(ev.spent_usd)} so far`;
      else await finish(status, docId, ev);
    } else if (ev.type === "repair_group" && ev.status === "failed") {
      toast(`One group could not be repaired: ${ev.reason}`);
    } else if (ev.type === "unit_changed") {
      const mod = await import("./reader.js");
      if (mod.reader.unit && mod.reader.unit.id === ev.unit_id) mod.reload();
    }
  }, () => { activeStream = null; });
}

async function finish(status, docId, ev) {
  let q = null;
  try { q = await api.get(`/api/documents/${docId}/quality`); } catch (e) { /* keep the plain message */ }
  const c = q && q.repair.corrections;
  const fixed = c ? c.applied + c.accepted + c.edited : 0;
  const held = q ? q.repair.held_pages.length : 0;
  status.textContent = ev.status === "done"
    ? `Repaired. ${fixed} correction${fixed === 1 ? "" : "s"}, ${c ? c.uncertain : 0} uncertain span${c && c.uncertain === 1 ? "" : "s"}${held ? `, ${held} page${held === 1 ? "" : "s"} need review` : ""}. Spent ${formatUsd(ev.spent_usd)}.`
    : `Finished with problems: some groups failed. Spent ${formatUsd(ev.spent_usd)}. You can run the repair again; finished groups are free.`;
  for (const banner of document.querySelectorAll(`.quality-banner[data-doc="${docId}"] .quality-message`)) {
    banner.textContent = status.textContent;
  }
}
