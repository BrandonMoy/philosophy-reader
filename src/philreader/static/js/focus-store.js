// Focus view state (specs/004 data-model.md "Focus state"): browser memory only, except the position.
// The store knows nothing about the DOM; focus-view.js and focus-panel.js draw what it says.

export const focusState = {
  rowIndex: 0,
  sentenceId: null,
  released: false,     // Esc: nothing is dimmed and the panel is closed until a click or j / k
  fullContrast: false, // d
  returnStack: [],     // {unitId, sentenceId} a cross-reference was followed from
  pending: null,       // {blockId, sentenceId} to focus when the target unit has opened
};

let rows = () => [];
const listeners = new Set();

export function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

function emit(change) {
  for (const fn of listeners) fn(change);
}

export function setRows(getRows) {
  rows = getRows;
}

// Every source sentence of the unit in reading order.
function positions() {
  const out = [];
  rows().forEach((row, rowIndex) => {
    for (const s of row.source.sentences) out.push({ rowIndex, id: s.id });
  });
  return out;
}

export function focusSentence(id, { scroll = true } = {}) {
  const at = positions().find((p) => p.id === id);
  if (!at) return false;
  Object.assign(focusState, { rowIndex: at.rowIndex, sentenceId: id, released: false });
  emit({ moved: true, scroll });
  return true;
}

export function focusRow(rowIndex, options) {
  const row = rows()[rowIndex];
  return !!(row && row.source.sentences.length) && focusSentence(row.source.sentences[0].id, options);
}

export function step(delta) {
  const all = positions();
  if (!all.length) return;
  const i = all.findIndex((p) => p.id === focusState.sentenceId);
  // After Esc, the first key press takes focus back where it was.
  const j = i < 0 ? 0 : focusState.released ? i : Math.max(0, Math.min(all.length - 1, i + delta));
  focusSentence(all[j].id);
}

export function release() {
  focusState.released = true;
  emit({});
}

export function toggleContrast() {
  focusState.fullContrast = !focusState.fullContrast;
  emit({});
}

export function pushReturn(origin) {
  focusState.returnStack.push(origin);
}

export function popReturn() {
  return focusState.returnStack.pop() || null;
}

// The return stack and a pending target outlive the view, so that a jump into another unit can come back.
export function resetFocus() {
  Object.assign(focusState, { rowIndex: 0, sentenceId: null, released: false, fullContrast: false });
}

// The rendered sentences that cover the active one, and every source sentence they cover (research R8).
export function coveredRun(row, sentenceId) {
  const version = row && row.shown_version;
  const rendered = version ? version.sentences.filter((s) => s.covers.includes(sentenceId)) : [];
  const ids = new Set([sentenceId]);
  for (const s of rendered) for (const id of s.covers) ids.add(id);
  return { ids, rendered };
}
