import { memo, useMemo } from "react";
import { bowl } from "@/lib/kashida";
import { compute, place } from "@/lib/layout";
import type { Analysis, EditState } from "@/lib/types";

/** All coordinates put x = 0 at the right edge of the canvas, because the composition grows leftwards. */
export function useLayout(a: Analysis, state: EditState, targetPx: number) {
  return useMemo(() => { const sh = compute(a.model, state); return { sh, ...place(a.model, sh, targetPx) }; }, [a.model, state, targetPx]);
}

const n = (v: number) => +v.toFixed(2);

/** The outlines as the server exports them: letters moved, opened connections drawn again. One path per
 *  shape, so there is no seam to hide and what you see is what is saved. */
export function useOutlines(a: Analysis, state: EditState, targetPx: number) {
  const { sh, W, off } = useLayout(a, state, targetPx);
  const lineOf = useMemo(() => Object.fromEntries([...a.model.pieces, ...a.model.marks].map((p) => [p.id, p.line])), [a.model]);
  return useMemo(() => {
    const m = a.model, sites = Object.fromEntries(m.sites.map((s) => [s.id, s]));
    const length = (id: string) => (sites[id].locked ? 0 : Math.round(state.sites[id] ?? 0));
    const siteDx = (id: string) => -W + (off[sites[id].line] ?? 0) - sh.sites[id];
    const pieceDx = (id: string) => -W + (off[lineOf[id]] ?? 0) - (sh.pieces[id] ?? sh.marks[id] ?? 0);
    const made: Record<string, ReturnType<typeof bowl>> = {};
    const edge = (id: string) => (made[id] ??= bowl(sites[id].zone, length(id), m.nib, m.hand.curve, state.sag[id] ?? 1));
    const shapes = a.assets.shapes.map((s) => {
      const d: string[] = [];
      for (const c of s.contours) {
        const known = c.parts.find((p) => p.piece)?.piece;
        let open = false;
        for (const p of c.parts) {
          if (p.inside && length(p.inside) > 0) continue;
          if (p.site && length(p.site) > 0) {
            const x0 = sites[p.site].zone.right + siteDx(p.site), q = edge(p.site);
            const pts = q.map((v) => `${n(x0 - v.u)} ${n(p.edge! < 0 ? v.t : p.edge! > 0 ? v.b : (v.t + v.b) / 2)}`);
            if (!p.left) pts.reverse();
            d.push((open ? "L" : "M") + pts.join("L"));
          } else {
            const id = p.piece ?? known;
            if (!p.site && !id) continue;
            const dx = p.site ? siteDx(p.site) : pieceDx(id!);
            d.push(`${open ? "L" : "M"}${n(p.x + dx)} ${n(p.y)}${p.d}`);
          }
          open = true;
        }
        if (open && c.closed) d.push("Z");
      }
      return { ...s, d: d.join("") };
    });
    // the new strokes on their own, for the coloured highlight
    const opened = m.sites.filter((s) => length(s.id) > 0).map((s) => {
      const x0 = s.zone.right + siteDx(s.id), q = edge(s.id);
      return { id: s.id, d: `M${q.map((v) => `${n(x0 - v.u)} ${n(v.t)}`).join("L")}L${[...q].reverse().map((v) => `${n(x0 - v.u)} ${n(v.b)}`).join("L")}Z` };
    });
    return { shapes, opened };
  }, [a, state.sites, state.sag, sh, W, off, lineOf]);
}

function Raw({ a, state, targetPx, highlight, wire = false }: { a: Analysis; state: EditState; targetPx: number; highlight: boolean; wire?: boolean }) {
  const { shapes, opened } = useOutlines(a, state, targetPx);
  if (wire) return <g fill="none" stroke="var(--lapis)" strokeWidth={1.4}>{shapes.map((s, i) => s.d && <path key={i} d={s.d} vectorEffect="non-scaling-stroke" />)}</g>;
  return (
    <g>
      {shapes.map((s, i) => s.d && <path key={i} className="ink" d={s.d} fill={s.fill ?? "none"} fillRule={s.evenodd ? "evenodd" : "nonzero"} fillOpacity={s.fill_opacity} stroke={s.stroke ?? "none"} strokeWidth={s.stroke_width} strokeOpacity={s.stroke_opacity} />)}
      {opened.map((o) => <path key={o.id} data-pick={`site|${o.id}`} d={o.d} fill={highlight ? "var(--lapis)" : "transparent"} />)}
    </g>
  );
}
export const Artwork = memo(Raw);
