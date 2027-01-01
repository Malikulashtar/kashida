/** Port of backend/app/core/layout.py: whole-pixel rigid shifts, nothing else. */
import type { EditState, Model } from "./types";

export type Shifts = { pieces: Record<string, number>; sites: Record<string, number>; marks: Record<string, number>; added: Record<number, number>; most: number };

const pos = (v: number | undefined) => Math.max(0, Math.round(v ?? 0));

export function compute(m: Model, s: EditState): Shifts {
  const pieces: Record<string, number> = {}, sites: Record<string, number> = {}, marks: Record<string, number> = {}, added: Record<number, number> = {};
  const byId = Object.fromEntries(m.sites.map((x) => [x.id, x]));
  const len = (id: string) => pos(s.sites[id]);
  const sum = (ids: string[]) => ids.reduce((a, i) => a + len(i), 0);
  for (const line of m.lines) {
    let cum = 0;
    for (const b of line.bodies) {
      if (b.gap) cum += pos(s.gaps[b.gap]);
      for (const p of b.pieces) pieces[p.id] = cum + sum(p.after);
      for (const id of b.sites) sites[id] = cum + sum(byId[id].after);
      cum += sum(b.sites);
    }
    added[line.id] = cum;
  }
  for (const k of m.marks) {
    let v = pieces[k.piece] ?? 0;
    if (k.ride) v = sites[k.ride] + Math.round(k.t * len(k.ride));
    marks[k.id] = v - Math.round(s.marks[k.id] ?? 0);
  }
  return { pieces, sites, marks, added, most: Math.max(0, ...Object.values(added)) };
}

/** Canvas width and per-line offset, as in vector.stitched. */
export function place(m: Model, sh: Shifts, targetPx: number) {
  const W = Math.max(targetPx, m.width + sh.most);
  const extra = W - m.width;
  const off: Record<number, number> = {};
  for (const l of m.lines) off[l.id] = extra - (extra - sh.added[l.id]) / 2;
  return { W, off };
}
