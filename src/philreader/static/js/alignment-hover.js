// Hover highlighting from stored alignment (FR-015, SC-002).
//
// Maps are built once per row when its version is drawn: source sentence -> rendered sentence
// elements, and rendered sentence -> source sentence elements. Hovering only toggles a class on
// a precomputed element list; there is no DOM search during hover.

const counterparts = new WeakMap(); // element -> [elements]
let lit = [];

export function indexRow(sourceCell, renderingCell, version) {
  const srcEls = new Map();
  for (const el of sourceCell.querySelectorAll(".sentence[data-sid]")) srcEls.set(el.dataset.sid, el);
  const renEls = new Map();
  for (const el of renderingCell.querySelectorAll(".sentence[data-rid]")) renEls.set(el.dataset.rid, el);
  const bySource = new Map();
  if (version) {
    version.sentences.forEach((s) => {
      const ren = renEls.get(s.id);
      if (!ren) return;
      const sources = s.covers.map((id) => srcEls.get(id)).filter(Boolean);
      counterparts.set(ren, sources);
      for (const id of s.covers) {
        if (!bySource.has(id)) bySource.set(id, []);
        bySource.get(id).push(ren);
      }
    });
  }
  for (const [id, el] of srcEls) counterparts.set(el, bySource.get(id) || []);
}

function clearLit() {
  for (const el of lit) el.classList.remove("hl");
  lit = [];
}

export function installHover(grid) {
  grid.addEventListener("mouseover", (e) => {
    const target = e.target.closest && e.target.closest(".sentence");
    if (!target || !counterparts.has(target)) return;
    clearLit();
    const others = counterparts.get(target);
    if (!others.length) return;
    lit = [target, ...others];
    for (const el of lit) el.classList.add("hl");
  });
  grid.addEventListener("mouseout", (e) => {
    const target = e.target.closest && e.target.closest(".sentence");
    if (!target) return;
    const to = e.relatedTarget && e.relatedTarget.closest && e.relatedTarget.closest(".sentence");
    if (to === target) return;
    clearLit();
  });
}

// Keyboard equivalent of hover (J/K sentence stepping).
export function highlightElement(el) {
  clearLit();
  if (!el || !counterparts.has(el)) return;
  lit = [el, ...counterparts.get(el)];
  for (const x of lit) x.classList.add("hl");
}

export function counterpartsOf(el) {
  return counterparts.get(el) || [];
}
