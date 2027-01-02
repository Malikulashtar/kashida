/** The suggestion and the person's own choices, brought together at the needed width.
 *  What the person set stays exactly as set; only the rest of the suggestion gives or takes space. */
import type { EditState, Model } from "./types";

/** Lengths set by hand, by id. 0 means: removed by hand. */
export type Mine = { sites: Record<string, number>; gaps: Record<string, number>; marks: Record<string, number>; sag: Record<string, number> };
export const NOTHING: Mine = { sites: {}, gaps: {}, marks: {}, sag: {} };
const STUB = 0.9;                                                   // nuqtas; a shorter extension looks like a mistake

export function combine(m: Model, plan: EditState, mine: Mine, need: number, keep: boolean): EditState {
  const known = new Set([...m.sites.filter((s) => !s.locked).map((s) => s.id), ...m.gaps.map((g) => g.id)]);
  const own = (v: Record<string, number>) => Object.fromEntries(Object.entries(v).filter(([k]) => known.has(k)));
  const sites: Record<string, number> = { ...plan.sites, ...own(mine.sites) }, gaps: Record<string, number> = { ...plan.gaps, ...own(mine.gaps) };
  const out = { sites, gaps, marks: mine.marks, sag: mine.sag };
  if (!keep || !Object.keys(own(mine.sites)).length && !Object.keys(own(mine.gaps)).length) return out;
  for (const line of m.lines) {
    const mineHere = [...m.sites, ...m.gaps].filter((x) => x.line === line.id && (x.id in mine.sites || x.id in mine.gaps));
    if (!mineHere.length) continue;
    let want = Math.max(0, Math.floor(need + 1e-6) - mineHere.reduce((t, x) => t + Math.round(sites[x.id] ?? gaps[x.id] ?? 0), 0));
    let free = [
      ...m.sites.filter((s) => s.line === line.id && !(s.id in mine.sites) && plan.sites[s.id] > 0).map((s) => ({ id: s.id, to: sites, v: plan.sites[s.id], cap: Math.max(plan.sites[s.id], s.limit * m.nib), least: STUB * m.nib })),
      ...m.gaps.filter((g) => g.line === line.id && !(g.id in mine.gaps) && plan.gaps[g.id] > 0).map((g) => ({ id: g.id, to: gaps, v: plan.gaps[g.id], cap: Math.max(plan.gaps[g.id], 1.5 * m.nib), least: 0 })),
    ];
    for (;;) {
      const got = share(free.map((f) => f.v), free.map((f) => f.cap), want), i = free.map((f, n) => (got[n] < f.least ? n : -1)).filter((n) => n >= 0).sort((a, b) => got[a] - got[b])[0];
      if (i !== undefined) { free[i].to[free[i].id] = 0; free = free.filter((_, n) => n !== i); continue; }     // too short to look meant: leave it out, pour again
      got.forEach((v, n) => { free[n].to[free[n].id] = v; want -= v; });
      const k = free.map((f, n) => n).sort((a, b) => got[b] - got[a])[0];
      if (k !== undefined && want !== 0 && Math.abs(want) <= free.length) free[k].to[free[k].id] += want;        // whole pixels
      break;
    }
  }
  return out;
}

/** In proportion to v, never beyond cap, together `want` where possible. */
function share(v: number[], cap: number[], want: number) {
  const out = v.map(() => 0), open = new Set(v.keys());
  let left = want;
  while (open.size && left > 0) {
    const sum = [...open].reduce((t, i) => t + v[i], 0), f = left / sum, full = [...open].filter((i) => v[i] * f >= cap[i]);
    if (!full.length) { open.forEach((i) => (out[i] = v[i] * f)); break; }
    for (const i of full) { out[i] = cap[i]; left -= cap[i]; open.delete(i); }
  }
  return out.map(Math.round);
}
