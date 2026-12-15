// Reading view (contracts/ui-reading-view.md): one CSS grid per reading unit, one grid row per
// chunk (margin | source | rendering). All source and model text goes in via Text nodes.

import { api, streamEvents } from "./api.js";
import { highlightElement, indexRow, installHover } from "./alignment-hover.js";
import { clear, el, formatUsd, progressBar, status, toast } from "./dom.js";
import { closeTopDialog, register, toggleHelp, unregisterScope } from "./keyboard.js";
import { app, saveSettings } from "./main.js";

const SCOPE = "reader";
let focusView = null;
const FONT_MIN = 14, FONT_MAX = 28, FONT_DEFAULT = 18;

export const extensions = []; // later modules (panel, focus, row menu…) hook in here

export const reader = {
  unit: null,
  rows: [],
  current: -1,
  layout: "focus", // "focus" | "side_by_side" (settings.reader_layout)
  openTerm: null,  // set by panel.js
  grid: null,
  stream: null,
  cells: [], // [{row, margin, source, rendering}]
  applyEvent,
  redrawRow,
  setCurrent,
  openStream,
  reload,
};
window.__prReader = reader;

// ---------- helpers ----------

function textWithSentences(text, sentences, makeSpan) {
  // Builds a fragment of sentence spans with the original inter-sentence text between them.
  const frag = document.createDocumentFragment();
  let pos = 0;
  for (const s of sentences) {
    if (s.start > pos) frag.append(document.createTextNode(text.slice(pos, s.start)));
    frag.append(makeSpan(s, text.slice(s.start, s.end)));
    pos = s.end;
  }
  if (pos < text.length) frag.append(document.createTextNode(text.slice(pos)));
  return frag;
}

function statusChip(row) {
  if (row.status === "ready" || row.status === "none") return null;
  const labels = { pending: "pending", streaming: "streaming", failed: "failed" };
  return el("span", { class: `status-chip ${row.status}` }, labels[row.status] || row.status);
}

// ---------- controls on hover or focus (specs/004 research R14) ----------

// Row actions, version arrows, "view original page", and the background marker exist only while their paragraph
// is under the pointer or holds keyboard focus. Modules add them in buildControls(row, idx, cell, box).
let hovered = -1;
let focused = -1;

function rowOf(node) {
  const at = node && node.closest && node.closest("[data-row], [data-row-wrapper]");
  return at ? Number(at.dataset.row ?? at.dataset.rowWrapper) : -1;
}

function syncControls() {
  reader.cells.forEach((cells, i) => {
    const margin = cells && cells.margin;
    if (!margin) return;
    const wanted = i === hovered || i === focused;
    const present = margin.querySelector(":scope > .row-controls");
    if (wanted && !present) {
      const box = el("div", { class: "row-controls-box" });
      const holder = el("div", { class: "row-controls row-control" }, box);
      margin.append(holder);
      for (const ext of extensions) if (ext.buildControls) ext.buildControls(cells.row, i, margin, box);
    } else if (!wanted && present) {
      for (const node of margin.querySelectorAll(".row-control")) node.remove();
    }
  });
}

function installControls(grid) {
  hovered = focused = -1;
  grid.addEventListener("pointerover", (e) => {
    const i = rowOf(e.target);
    if (i < 0 || i === hovered) return; // the gaps between columns keep the row
    hovered = i;
    syncControls();
  });
  grid.addEventListener("pointerleave", () => { hovered = -1; syncControls(); });
  grid.addEventListener("focusin", (e) => {
    focused = rowOf(e.target);
    syncControls();
  });
  grid.addEventListener("focusout", (e) => {
    if (e.relatedTarget && grid.contains(e.relatedTarget)) return; // focusin follows
    requestAnimationFrame(() => {
      if (grid.contains(document.activeElement)) return;
      focused = -1;
      syncControls();
    });
  });
}

// Keyboard moves and clicks give the paragraph DOM focus, so its controls are there for Tab.
export function focusParagraph(i) {
  const cells = reader.cells[i];
  if (cells && cells.margin && window.getSelection().isCollapsed) cells.margin.focus({ preventScroll: true });
}

// ---------- cells ----------

// The reader can look at the original extraction instead of the repaired text (FR-013, key o).
export function showingOriginal() {
  return !!(app.settings && app.settings["view.show_original"]);
}

export function buildSourceCell(row, idx) {
  const cell = el("div", { class: "cell source", "data-row": idx, "data-chunk": row.chunk_id });
  const decorate = (s, text) => {
    const span = el("span", { class: "sentence", "data-sid": s.id, "data-label": s.label });
    span.append(document.createTextNode(text));
    for (const ext of extensions) if (ext.decorateSourceSentence) ext.decorateSourceSentence(row, s, span);
    return span;
  };
  const original = showingOriginal() && row.source.original_text !== undefined;
  cell.append(textWithSentences(original ? row.source.original_text : row.source.text,
    original ? row.source.original_sentences : row.source.sentences, decorate));
  for (const ext of extensions) if (ext.decorateSourceCell) ext.decorateSourceCell(row, cell, { original });
  return cell;
}

export function renderVersionInto(container, row, version) {
  version.sentences.forEach((s, i) => {
    if (i > 0) container.append(document.createTextNode(" "));
    const span = el("span", { class: "sentence", "data-rid": s.id });
    let decorated = false;
    for (const ext of extensions) {
      if (ext.decorateRenderedSentence && ext.decorateRenderedSentence(row, version, s, span)) decorated = true;
    }
    if (!decorated) span.append(document.createTextNode(s.text));
    container.append(span);
  });
  for (const ext of extensions) if (ext.decorateVersion) ext.decorateVersion(row, version, container);
}

export function buildRenderingCell(row, idx) {
  const cell = el("div", { class: "cell rendering", "data-row": idx, "data-chunk": row.chunk_id });
  for (const ext of extensions) {
    if (ext.replaceRenderingCell) {
      const replaced = ext.replaceRenderingCell(row, idx, cell);
      if (replaced) return cell;
    }
  }
  // The role note (and "¶ continues" cue) is not part of the cell: it goes on its own line in the
  // rendering column, above the AI-generated text; both columns still start on the same line beneath it.
  const roleNote = row.split_index > 0 ? null : row.role_note; // once per paragraph, above its first part
  if (roleNote || row.split_index > 0) {
    const line = el("div", { class: `row-note${row.split_index > 0 ? " has-continues" : ""}`, "data-row": idx });
    if (row.split_index > 0) line.append(el("span", { class: "continues" }, "¶ continues"));
    if (roleNote) line.append(el("span", { class: "role-note", title: "AI-generated role note" }, roleNote));
    cell.noteLine = line;
  }
  const chip = statusChip(row);
  if (chip) cell.append(chip, " ");
  if (row.shown_version) {
    const body = el("span", { class: "rendering-text" });
    renderVersionInto(body, row, row.shown_version);
    cell.append(body);
    if (row.shown_version.edited) cell.append(" ", el("span", { class: "edited-badge" }, "edited by you"));
  }
  if (row.partial && row.status !== "ready") {
    cell.append(el("div", { class: "streaming-text" }, row.partial.join(" ")));
  }
  if (row.status === "failed") {
    const reason = el("div", { class: "failed-reason" }, row.failure_reason || "Rendering failed.");
    const retry = el("button", { type: "button", class: "retry", onclick: () => retryRow(row) }, "Retry");
    cell.append(reason, retry);
  }
  if (row.regenerate_error) cell.append(el("div", { class: "failed-reason" }, row.regenerate_error));
  for (const ext of extensions) if (ext.decorateRenderingCell) ext.decorateRenderingCell(row, idx, cell);
  return cell;
}

export function buildMarginCell(row, idx) {
  const cell = el("div", { class: "cell margin", "data-row": idx, "data-chunk": row.chunk_id, tabindex: "0",
    role: "group", "aria-label": `Paragraph ${idx + 1}` });
  if (row.part_of_split) cell.classList.add("split-bracket");
  for (const ext of extensions) if (ext.decorateMarginCell) ext.decorateMarginCell(row, idx, cell);
  return cell;
}

function buildRow(row, idx) {
  const wrapper = el("div", {
    class: `row row-${row.status} block-${row.block_kind}`, "data-row-wrapper": idx,
  });
  for (const ext of extensions) {
    if (ext.buildRow && ext.buildRow(row, idx, wrapper)) {
      reader.cells[idx] = { row, wrapper, margin: wrapper.querySelector(".cell.margin"), source: wrapper, rendering: wrapper };
      indexRow(wrapper, wrapper, row.shown_version);
      if (idx === reader.current) wrapper.classList.add("row-current");
      return wrapper;
    }
  }
  const margin = buildMarginCell(row, idx);
  const source = buildSourceCell(row, idx);
  if (reader.layout === "focus") {
    // One source column; the rendering is shown by the panel (focus-panel.js).
    wrapper.append(margin, source);
    reader.cells[idx] = { row, wrapper, margin, source, rendering: null };
    if (idx === reader.current) wrapper.classList.add("row-current");
    return wrapper;
  }
  const rendering = buildRenderingCell(row, idx);
  if (rendering.noteLine) wrapper.append(rendering.noteLine);
  wrapper.append(margin, source, rendering);
  reader.cells[idx] = { row, wrapper, margin, source, rendering };
  indexRow(source, rendering, row.shown_version);
  if (idx === reader.current) wrapper.classList.add("row-current");
  return wrapper;
}

export function redrawRow(idx) {
  const old = reader.cells[idx];
  const row = reader.rows[idx];
  const hadFocus = old && old.wrapper.contains(document.activeElement);
  const fresh = buildRow(row, idx);
  if (old && old.wrapper.parentNode) old.wrapper.replaceWith(fresh);
  syncControls();
  if (hadFocus) focusParagraph(idx);
  for (const ext of extensions) if (ext.onRowRedrawn) ext.onRowRedrawn(idx);
}

export function redrawAll() {
  for (let i = 0; i < reader.rows.length; i++) redrawRow(i);
}

// ---------- streaming ----------

function rowIndex(chunkId) {
  return reader.rows.findIndex((r) => r.chunk_id === chunkId);
}

export function applyEvent(ev) {
  for (const ext of extensions) if (ext.onEvent && ext.onEvent(ev) === true) return;
  if (ev.type === "chunk_status") {
    const i = rowIndex(ev.chunk_id);
    if (i < 0) return;
    const row = reader.rows[i];
    if (ev.regenerate_failed) {
      row.status = "ready";
      row.regenerate_error = ev.reason;
    } else {
      row.status = ev.status;
      row.failure_reason = ev.status === "failed" ? ev.reason : null;
      if (ev.status !== "streaming") row.partial = null;
    }
    redrawRow(i);
  } else if (ev.type === "chunk_partial") {
    const i = rowIndex(ev.chunk_id);
    if (i < 0) return;
    reader.rows[i].partial = ev.sentences;
    if (reader.rows[i].status === "pending" || reader.rows[i].status === "none") reader.rows[i].status = "streaming";
    redrawRow(i);
  } else if (ev.type === "chunk_ready") {
    const i = rowIndex(ev.chunk_id);
    if (i < 0) return;
    const row = reader.rows[i];
    row.shown_version = ev.shown_version;
    row.status = "ready";
    row.partial = null;
    row.failure_reason = null;
    row.regenerate_error = null;
    redrawRow(i);
  } else if (ev.type === "role_note") {
    reader.rows.forEach((row, i) => {
      if (row.block_id === ev.block_id) { row.role_note = ev.text; redrawRow(i); }
    });
  } else if (ev.type === "preread") {
    if (ev.status === "streaming") status("Reading the whole chapter first (pre-read)…");
    else if (ev.status === "failed") toast(`Pre-read failed: ${ev.reason || ""}`);
  } else if (ev.type === "job") {
    status(ev.status === "done"
      ? `Rendered ${ev.done}/${ev.total} rows · spent ${formatUsd(ev.spent_usd)}`
      : `Rendering ${ev.done}/${ev.total} rows · spent ${formatUsd(ev.spent_usd)}`);
    updateToolbar();
  }
}

export function openStream() {
  if (reader.stream) reader.stream.cancel();
  const unitId = reader.unit.id;
  reader.stream = streamEvents(`/api/units/${unitId}/stream`, applyEvent, () => {
    reader.stream = null;
    updateToolbar();
  });
}

// ---------- actions ----------

export async function regenerateStale(rows) {
  const { regenerateRow } = await import("./row-menu.js");
  for (const row of rows) await regenerateRow(row);
}

export async function retryRow(row) {
  try {
    await api.post(`/api/chunks/${row.chunk_id}/retry`, {});
    row.status = "pending";
    row.failure_reason = null;
    redrawRow(rowIndex(row.chunk_id));
    openStream();
  } catch (e) {
    toast(e.message);
  }
}

function showEstimateDialog(est, onConfirm) {
  const root = document.getElementById("dialog-root");
  const confirm = el("button", { class: "primary", type: "button" }, "Render");
  const cancel = el("button", { type: "button" }, "Cancel");
  const range = est.est_usd_high === 0 ? "no cost (everything is already rendered or cached)"
    : `${formatUsd(est.est_usd_low)} – ${formatUsd(est.est_usd_high)}`;
  const dlg = el("div", { class: "dialog", role: "dialog", "aria-label": "Confirm rendering cost", id: "estimate-dialog" },
    el("h2", null, "Render this chapter?"),
    el("div", { class: "panel-label" }, "Estimated cost"),
    el("p", { class: "estimate" }, range),
    el("p", { class: "muted" },
      `${est.chunks_total} rows, ${est.chunks_cached} already rendered (free)`,
      est.includes_preread ? "; includes the chapter pre-read" : "",
      `. Model: ${est.model}. Estimates are ±30 %.`),
    el("div", { class: "actions" }, cancel, confirm));
  cancel.addEventListener("click", () => dlg.remove());
  confirm.addEventListener("click", async () => {
    dlg.remove();
    await onConfirm();
  });
  root.append(dlg);
  confirm.focus();
}

export async function startRender(resume) {
  const unitId = reader.unit.id;
  try {
    const est = await api.post(`/api/units/${unitId}/render/estimate`, { scope: "unit" });
    showEstimateDialog(est, async () => {
      try {
        await api.post(`/api/units/${unitId}/render${resume ? "/resume" : ""}`, { estimate_id: est.estimate_id });
        openStream();
      } catch (e) {
        toast(e.message);
      }
    });
  } catch (e) {
    toast(e.message);
  }
}

function updateToolbar() {
  const bar = document.getElementById("unit-toolbar");
  if (!bar) return;
  clear(bar);
  const total = reader.rows.length;
  const ready = reader.rows.filter((r) => r.status === "ready").length;
  const busy = reader.rows.some((r) => r.status === "pending" || r.status === "streaming");
  const streaming = !!reader.stream;
  if (ready < total) {
    const interrupted = !streaming && busy;
    const label = streaming ? "Rendering…" : ready === 0 && !interrupted ? "Render chapter" : interrupted ? "Resume rendering" : "Render remaining rows";
    const btn = el("button", { class: "primary", type: "button", id: "render-button", onclick: () => startRender(interrupted) }, label);
    if (streaming) btn.disabled = true;
    bar.append(btn);
  }
  bar.append(el("span", { class: "progress-wrap" }, progressBar(ready, total, "Rows rendered"),
    el("span", null, `${ready}/${total} rows rendered`)));
  bar.append(el("span", { class: "spacer" }));
  bar.append(toolbarToggle("Side-by-side", "w", reader.layout === "side_by_side", toggleLayout));
  for (const ext of extensions) if (ext.decorateToolbar) ext.decorateToolbar(bar);
  bar.append(el("span", { class: "sep", "aria-hidden": "true" }),
    el("button", { type: "button", class: "toggle", title: "Keyboard shortcuts", onclick: toggleHelp }, "Shortcuts", el("kbd", null, "?")));
}

// A toolbar toggle button (aria-pressed) with its keyboard shortcut shown.
export function toolbarToggle(label, key, pressed, onClick) {
  return el("button", { type: "button", class: "toggle", "aria-pressed": pressed ? "true" : "false",
    title: `${label} (${key})`, onclick: async () => { await onClick(); updateToolbar(); } }, label, el("kbd", null, key));
}
export { updateToolbar };

// ---------- navigation ----------

export function setCurrent(i, scroll = true) {
  if (!reader.rows.length) return;
  i = Math.max(0, Math.min(reader.rows.length - 1, i));
  const prev = reader.cells[reader.current];
  if (prev) prev.wrapper.classList.remove("row-current");
  reader.current = i;
  const cur = reader.cells[i];
  if (!cur) return;
  cur.wrapper.classList.add("row-current");
  if (scroll) cur.source.scrollIntoView({ block: "nearest", behavior: "auto" });
  for (const ext of extensions) if (ext.onCurrentRow) ext.onCurrentRow(i);
}

export function currentRow() {
  return reader.rows[reader.current] || null;
}

function changeFont(delta) {
  const size = delta === 0 ? FONT_DEFAULT : Math.max(FONT_MIN, Math.min(FONT_MAX, (app.settings.font_size || FONT_DEFAULT) + delta));
  saveSettings({ font_size: size });
}

export function toggleOverlay(name) {
  const overlays = app.settings.overlays || {};
  return saveSettings({ overlays: { [name]: !overlays[name] } });
}

function registerKeys() {
  register("w", "Switch between focus view and side-by-side", toggleLayout, SCOPE);
  if (reader.layout === "side_by_side") {
    const move = (delta) => { setCurrent(reader.current + delta); focusParagraph(reader.current); };
    register("j", "Next row", () => move(1), SCOPE);
    register("k", "Previous row", () => move(-1), SCOPE);
  }
  register("+", "Larger text", () => changeFont(1), SCOPE);
  register("=", "Larger text", () => changeFont(1), SCOPE);
  register("-", "Smaller text", () => changeFont(-1), SCOPE);
  register("0", "Reset text size", () => changeFont(0), SCOPE);
  register("2", "Toggle hover highlight", () => toggleOverlay("hover"), SCOPE);
  register("4", "Toggle role notes", () => toggleOverlay("role_notes"), SCOPE);
  register("Escape", "Close side panel or dialog", () => {
    if (closeTopDialog()) return;
    for (const ext of extensions) if (ext.onEscape && ext.onEscape()) return;
  }, SCOPE);
  for (const ext of extensions) if (ext.registerKeys) ext.registerKeys(SCOPE);
}

// ---------- view ----------

// Builds the rows for the current layout with `at` as the current row, and binds that layout's keys.
function mountGrid(body, at) {
  clear(body);
  const focus = reader.layout === "focus";
  const grid = focus ? el("div", { class: "reader-grid focus-grid", id: "reader-grid" })
    : el("div", { class: "reader-grid", id: "reader-grid" },
      el("div", { class: "grid-head margin" }, ""),
      el("div", { class: "grid-head source" }, "Source"),
      el("div", { class: "grid-head rendering" }, "Plain-English rendering — AI-generated"));
  reader.grid = grid;
  reader.cells = [];
  reader.current = -1;
  reader.rows.forEach((row, i) => grid.append(buildRow(row, i)));
  if (!focus) {
    installHover(grid);
    grid.addEventListener("click", (e) => {
      const cell = e.target.closest && e.target.closest(".cell[data-row]");
      if (!cell || e.target.closest("button, a, .term, .mark, .fn-ref, .ambiguity")) return;
      setCurrent(Number(cell.dataset.row), false);
      focusParagraph(Number(cell.dataset.row));
    });
  }
  installControls(grid);
  for (const ext of extensions) if (ext.onGrid) ext.onGrid(grid);
  if (focus) focusView.mountFocus(body, grid);
  else body.append(grid);
  unregisterScope(SCOPE);
  registerKeys();
  updateToolbar();
  if (!reader.rows.length) return;
  if (focus) focusView.openFocus(at);
  else {
    setCurrent(at, false);
    if (at > 0) reader.cells[at].source.scrollIntoView({ block: "center" });
  }
  for (const ext of extensions) if (ext.onRowRedrawn) ext.onRowRedrawn(at);
}

async function toggleLayout() {
  const at = Math.max(0, reader.current);
  const next = reader.layout === "focus" ? "side_by_side" : "focus";
  await saveSettings({ reader_layout: next });
  reader.layout = next;
  mountGrid(document.querySelector("#view .unit-body"), at);
}

export async function reload() {
  const data = await api.get(`/api/units/${reader.unit.id}`);
  reader.unit = data.unit;
  reader.data = data;
  reader.rows = data.rows;
  redrawAll();
  updateToolbar();
}

export async function renderReader(unitId) {
  await Promise.all([
    import("./panel.js").catch(() => null),
    import("./row-menu.js").catch(() => null),
    import("./focus.js").catch(() => null),
    import("./views.js").catch(() => null),
    import("./pages.js").catch(() => null),
    import("./marks.js").catch(() => null),
    import("./checks.js").catch(() => null),
  ]);
  // Last, so that its Esc handler runs after the ones that close panels and popovers.
  focusView = await import("./focus-view.js");
  const data = await api.get(`/api/units/${unitId}`);
  reader.unit = data.unit;
  reader.data = data;
  reader.rows = data.rows;
  reader.cells = [];
  reader.current = -1;
  const view = clear(document.getElementById("view"));

  const header = el("div", { class: "unit-header" },
    el("nav", { class: "crumbs", "aria-label": "Breadcrumb" }, el("a", { href: "#/library" }, "Library"),
      el("span", { "aria-hidden": "true" }, "›"), el("a", { href: "#/library" }, data.unit.document_title)),
    el("h1", null, data.unit.title),
    el("div", { class: "unit-toolbar", id: "unit-toolbar", role: "toolbar", "aria-label": "Chapter tools" }));
  const nav = el("div", { class: "unit-nav" });
  if (data.unit.prev_unit_id) nav.append(el("a", { class: "prev", href: `#/units/${data.unit.prev_unit_id}` }, "← Previous unit"));
  if (data.unit.next_unit_id) nav.append(el("a", { class: "next", href: `#/units/${data.unit.next_unit_id}` }, "Next unit →"));
  header.append(nav);
  for (const ext of extensions) if (ext.decorateHeader) ext.decorateHeader(header, data);
  if (data.unit.document_kind === "pdf") {
    const slot = el("div", { class: "quality-slot" });
    header.append(slot);
    import("./repair.js").then((m) => m.mountQualityBanner(slot, data.unit.document_id)).catch(() => null);
  }

  reader.layout = app.settings.reader_layout === "side_by_side" ? "side_by_side" : "focus";
  const body = el("div", { class: "unit-body" });
  view.append(header, body);
  mountGrid(body, 0);
  if (data.active) openStream();
  return {
    destroy() {
      if (reader.stream) reader.stream.cancel();
      reader.stream = null;
      unregisterScope(SCOPE);
      for (const ext of extensions) if (ext.destroy) ext.destroy();
      status("");
    },
  };
}

export { highlightElement };
