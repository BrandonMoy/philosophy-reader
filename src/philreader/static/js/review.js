// Review panel (US6): accept, reject, edit, or leave individual corrections, accept all on a page, apply a held page.
// Optional at every step: reading never waits on it (FR-016b). All text goes in through textContent.

import { api } from "./api.js";
import { el, toast } from "./dom.js";
import { closePanel, openPanel } from "./panel.js";
import { reader } from "./reader.js";

const STATUS_TEXT = {
  applied: "Applied by the repair pass", accepted: "Accepted", rejected: "Rejected", edited: "Edited by you",
  uncertain: "Uncertain", left: "Left as is", held: "Not applied",
};

async function decide(docId, page, id, body) {
  try {
    const res = await api.post(`/api/corrections/${id}/decision`, body);
    await refresh(docId, page, id, res.stale_chunks);
  } catch (e) { toast(e.message); }
}

async function refresh(docId, page, focusId, stale) {
  const mod = await import("./reader.js");
  await mod.reload();
  if (stale && stale.length) toast(`${stale.length} rendering${stale.length === 1 ? "" : "s"} now out of date.`);
  await openReview(docId, page, focusId);
}

function editRow(item, docId, page) {
  const input = el("input", { type: "text", maxlength: "500", value: item.replacement || item.original, "aria-label": "Replacement text" });
  const save = el("button", { type: "button", class: "primary", onclick: () => decide(docId, page, item.id, { decision: "edit", replacement: input.value }) }, "Save");
  const cancel = el("button", { type: "button", onclick: () => openReview(docId, page, item.id) }, "Cancel");
  return el("div", { class: "review-edit" }, el("label", null, "Edited by you ", input), save, cancel);
}

function itemView(item, docId, page) {
  const node = el("li", { class: `review-item status-${item.status}`, tabindex: "0", "data-id": item.id });
  node.append(el("div", { class: "review-pair" },
    el("span", { class: "review-original" }, item.original), " → ",
    el("span", { class: "review-replacement" }, item.status === "held" ? (item.replacement || "") : (item.replacement || item.suggestion || "left as extracted"))));
  const who = item.status === "edited" ? "Edited by you" : item.ai_generated ? "AI-generated" : "";
  node.append(el("div", { class: "muted review-meta" },
    [item.kind.replace("_", " "), item.confidence, STATUS_TEXT[item.status] || item.status, who].filter(Boolean).join(" · ")));
  if (item.note) node.append(el("div", { class: "muted" }, item.note));
  const act = (label, body, cls) => el("button", { type: "button", class: cls || "", onclick: () => decide(docId, page, item.id, body) }, label);
  const actions = el("div", { class: "actions" });
  if (item.status !== "held") {
    const canAccept = item.status === "applied" || item.status === "rejected" || (item.status === "uncertain" && item.suggestion);
    if (canAccept) actions.append(act("Accept", { decision: "accept" }, "accept"));
    if (item.status !== "rejected") actions.append(act("Reject", { decision: "reject" }, "reject"));
    actions.append(el("button", { type: "button", class: "edit", onclick: () => node.replaceChildren(editRow(item, docId, page)) }, "Edit"));
    if (item.status === "uncertain") actions.append(act("Leave as is", { decision: "leave" }, "leave"));
  }
  node.append(actions);
  return node;
}

export async function openReview(docId, page, focusId) {
  let items;
  try {
    items = await api.get(`/api/documents/${docId}/corrections${page === null || page === undefined ? "" : `?page=${page}`}`);
  } catch (e) { toast(e.message); return; }
  const pageNo = page === null || page === undefined ? 0 : page;
  openPanel("review", docId, (p) => {
    p.append(el("div", { class: "panel-label" }, "Review"), el("h2", null, "Corrections"),
      el("p", { class: "muted" }, "Review is optional. Keys: a accepts and x rejects the highlighted item. Your decisions are kept if repair is run again."));
    const applied = items.filter((i) => i.status === "applied").length;
    const held = items.filter((i) => i.status === "held");
    if (applied) {
      p.append(el("button", { type: "button", class: "accept-all",
        onclick: async () => {
          try { const r = await api.post(`/api/documents/${docId}/pages/${pageNo}/corrections/accept-all`); await refresh(docId, page, null, r.stale_chunks); }
          catch (e) { toast(e.message); }
        } }, `Accept all ${applied} on this page`));
    }
    if (held.length) {
      p.append(el("div", { class: "review-held", role: "note" },
        el("strong", null, "Not applied: "),
        `${held.length} proposed change${held.length === 1 ? "" : "s"} on this page would alter too much of it, so the page was left as extracted. `,
        el("button", { type: "button", class: "release-held",
          onclick: async () => {
            try { const r = await api.post(`/api/documents/${docId}/pages/${pageNo}/corrections/release-held`); await refresh(docId, page, null, r.stale_chunks); }
            catch (e) { toast(e.message); }
          } }, "Apply them anyway"),
        el("button", { type: "button", class: "keep-held", onclick: () => closePanel() }, "Leave the page as extracted")));
    }
    const list = el("ol", { class: "review-list" });
    for (const item of items) list.append(itemView(item, docId, page));
    if (!items.length) list.append(el("li", { class: "muted" }, "Nothing to review."));
    p.append(list);
    const target = focusId && list.querySelector(`[data-id="${focusId}"]`);
    if (target) { target.focus(); target.scrollIntoView({ block: "center" }); }
  });
}

export function focusedReviewItem() {
  const a = document.activeElement;
  return a && a.closest ? a.closest(".review-item") : null;
}

export function reviewKey(decision) {
  const item = focusedReviewItem();
  if (item) {
    const btn = item.querySelector(decision === "accept" ? ".accept" : ".reject");
    if (btn) btn.click();
    return true;
  }
  return false;
}

export function openReviewForMark(span) {
  const row = reader.rows[reader.current];
  const page = row && row.page ? row.page.file_index : null;
  return openReview(reader.unit.document_id, page, span.dataset.mark);
}
