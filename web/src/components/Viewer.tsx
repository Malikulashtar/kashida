import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Analysis, EditState, Gap, Mark, Site } from "@/lib/types";
import { Artwork, useLayout } from "./Artwork";

export type Pick = { type: "site" | "gap" | "mark"; id: string } | null;
export type View = { k: number; x: number; y: number };          // x: screen offset of the right edge from the pane's right edge
export type PaneSpec = { kind: "original" | "outline" | "adjusted" | "overlay"; title: string; state: EditState; editable: boolean };
export type Show = { highlight: boolean; joins: boolean; spaces: boolean; marks: boolean };

/** A place on the original that a click may mean, and the piece of writing it lies on. */
export type Spot = { x: number; y: number; piece: string | null };
const NONE: EditState = { sites: {}, gaps: {}, marks: {}, sag: {} };
const inches = (v: number) => (Math.round(v * 100) / 100).toString();

function Ruler({ v, w, ppi, W }: { v: View; w: number; ppi: number; W: number }) {
  const pxIn = ppi * v.k;
  const step = [0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 50, 100].find((s) => s * pxIn > 46) ?? 200;
  const t = [];
  for (let i = 0; i * step <= W / ppi + 1e-6; i++) { const x = w + v.x - i * step * pxIn; if (x > -20 && x < w + 20) t.push([x, i * step]); }
  return (
    <g fontSize={10} fill="var(--soft)" className="num">
      <rect width={w} height={18} fill="var(--panel)" />
      {t.map(([x, n]) => <g key={n}><line x1={x} x2={x} y1={12} y2={18} stroke="var(--soft)" /><text x={x - 3} y={12} textAnchor="end">{+n.toFixed(2)}</text></g>)}
    </g>
  );
}

export function Pane({ a, spec, targetPx, targetH, view, setView, show, pick, setPick, previewUrl, onPlace, onOpen, onLength, opacity, onSize }: {
  a: Analysis; spec: PaneSpec; targetPx: number; targetH: number; view: View; setView: (f: (v: View) => View) => void; show: Show; pick: Pick; setPick: (p: Pick) => void;
  previewUrl: string; onPlace: (options: Spot[]) => void; onOpen: (id: string) => void; onLength: (id: string, px: number, done: boolean) => void; opacity: number; onSize?: (w: number, h: number) => void;
}) {
  const ref = useRef<SVGSVGElement>(null);
  const [size, setSize] = useState({ w: 800, h: 300 });
  const drag = useRef<{ x: number; y: number; v: View; site?: string; len?: number; moved: boolean } | null>(null);
  const [grab, setGrab] = useState(false);
  const m = a.model, orig = spec.kind === "original" || spec.kind === "outline";
  const { sh, W, off } = useLayout(a, spec.state, targetPx);
  const width = orig ? m.width : W;

  useLayoutEffect(() => {
    const el = ref.current!.parentElement!;
    const o = new ResizeObserver(() => { const r = el.getBoundingClientRect(); setSize({ w: r.width, h: r.height }); onSize?.(r.width, r.height); });
    o.observe(el); return () => o.disconnect();
  }, [onSize]);

  const wheel = useCallback((e: WheelEvent) => {
    e.preventDefault();
    const r = ref.current!.getBoundingClientRect(), px = e.clientX - r.left, py = e.clientY - r.top;
    setView((v) => {
      if (!e.ctrlKey && (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY))) return { ...v, x: v.x - (e.deltaX || e.deltaY) };
      const k = Math.min(12, Math.max(0.01, v.k * Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0016))));
      const ax = px - r.width - v.x, ay = py - r.height / 2 - v.y;
      return { k, x: v.x + ax - (ax * k) / v.k, y: v.y + ay - (ay * k) / v.k };
    });
  }, [setView]);
  useEffect(() => { const el = ref.current!; el.addEventListener("wheel", wheel, { passive: false }); return () => el.removeEventListener("wheel", wheel); }, [wheel]);

  const cy = size.h / 2 + view.y + 9;
  const toModel = (e: React.PointerEvent) => { const r = ref.current!.getBoundingClientRect(); return { x: (e.clientX - r.left - size.w - view.x) / view.k, y: (e.clientY - r.top - cy) / view.k + m.height / 2 }; };
  const u = 1 / view.k;                                            // one screen pixel in artwork units

  const siteX = (s: Site, x = s.x) => orig ? -m.width + x : -W + x + off[s.line] - sh.sites[s.id];   // x: a place on or right of the join
  const endX = (s: Site, L: number) => siteX(s, s.zone.left) - (orig ? 0 : L);                       // where the stroke enters the left letter
  const lineAdd = (i: number) => (orig ? 0 : off[i]);
  const markX = (k: Mark) => orig ? -m.width + k.x + k.w / 2 : -W + k.x + k.w / 2 + lineAdd(k.line) - sh.marks[k.id];
  const bodyShift = (g: Gap) => {
    const line = m.lines.find((l) => l.id === g.line)!, i = line.bodies.findIndex((b) => b.gap === g.id), prev = line.bodies[i - 1];
    const extra = Math.round(spec.state.gaps[g.id] ?? 0);
    const after = Math.min(...line.bodies[i].pieces.map((p) => sh.pieces[p.id]));
    return { right: orig ? -m.width + prev.x : -W + prev.x + off[g.line] - (after - extra), extra: orig ? 0 : extra, w: Math.max(g.width * m.nib, m.nib * 0.4) };
  };
  const chosen = (t: string, id: string) => pick?.type === t && pick.id === id;

  // overlay: original underneath, pinned at the selected join so local changes can be compared
  let pin = 0;
  if (spec.kind === "overlay" && pick?.type === "site") { const s = m.sites.find((q) => q.id === pick.id); if (s) pin = siteX(s) - (-m.width + s.x); }

  return (
    <div className="pane">
      <svg ref={ref} className={grab ? "drag" : ""} role="img" aria-label={`${spec.title}, ${inches(width / m.ppi)} by ${inches((orig ? m.height : targetH) / m.ppi)} inches`}
        onPointerDown={(e) => {
          const t = (e.target as Element).closest("[data-handle]");
          (e.currentTarget as Element).setPointerCapture(e.pointerId);
          drag.current = { x: e.clientX, y: e.clientY, v: view, moved: false, ...(t ? { site: t.getAttribute("data-handle")!, len: spec.state.sites[t.getAttribute("data-handle")!] ?? 0 } : {}) };
          setGrab(!t);
        }}
        onPointerMove={(e) => {
          const d = drag.current; if (!d) return;
          if (Math.hypot(e.clientX - d.x, e.clientY - d.y) > 3) d.moved = true;
          if (d.site) onLength(d.site, Math.max(0, d.len! - (e.clientX - d.x) / view.k), false);
          else if (d.moved) setView(() => ({ ...d.v, x: d.v.x + e.clientX - d.x, y: d.v.y + e.clientY - d.y }));
        }}
        onPointerUp={(e) => {
          const d = drag.current; drag.current = null; setGrab(false); if (!d) return;
          if (d.site) return onLength(d.site, Math.max(0, d.len! - (e.clientX - d.x) / view.k), true);
          if (d.moved) return;
          const el = document.elementsFromPoint(e.clientX, e.clientY).map((q) => q.closest("[data-pick]")).find(Boolean);
          if (el) { const [type, id] = el.getAttribute("data-pick")!.split("|"); if (type === "site" && !(spec.state.sites[id] > 0)) onOpen(id); else setPick({ type: type as "site", id }); return; }
          // on the writing itself: a Kashida can be added there
          const p = toModel(e), r = 0.5 * m.nib, on = (k: { x: number; y: number; w: number; h: number }, x: number) => x > k.x - r && x < k.x + k.w + r && p.y > k.y - r && p.y < k.y + k.h + r;
          const spots = orig ? m.pieces.filter((k) => on(k, p.x + m.width)).slice(0, 1).map(() => ({ x: p.x + m.width, y: p.y, piece: null }))
            : m.pieces.flatMap((k) => { const x = p.x + W - off[k.line] + sh.pieces[k.id]; return on(k, x) ? [{ x, y: p.y, piece: k.id }] : []; });
          if (spots.length && spec.editable) onPlace(spots); else setPick(null);
        }}>
        <defs><filter id="tint" x="0" y="0" width="1" height="1"><feFlood floodColor="#c8402f" /><feComposite in2="SourceAlpha" operator="in" /></filter></defs>
        <g transform={`translate(${size.w + view.x} ${cy}) scale(${view.k}) translate(0 ${-m.height / 2})`}>
          <rect x={-width} y={orig ? 0 : (m.height - targetH) / 2} width={width} height={orig ? m.height : targetH} fill="#fff" />
          {orig && <image href={previewUrl} x={-m.width} y={0} width={m.width} height={m.height} preserveAspectRatio="none" opacity={spec.kind === "outline" ? 0.45 : 1} />}
          {spec.kind === "original" && spec.editable && <g opacity={0}><Artwork a={a} state={NONE} targetPx={m.width} highlight={false} /></g>}
          {spec.kind === "outline" && <Artwork a={a} state={NONE} targetPx={m.width} highlight={false} wire />}
          {spec.kind === "overlay" && <g opacity={1 - opacity * 0.8} filter="url(#tint)" transform={`translate(${pin} 0)`}><Artwork a={a} state={NONE} targetPx={m.width} highlight={false} /></g>}
          {!orig && <g opacity={spec.kind === "overlay" ? 0.2 + 0.8 * opacity : 1} style={spec.kind === "overlay" ? { mixBlendMode: "multiply" } : undefined}><Artwork a={a} state={spec.state} targetPx={targetPx} highlight={show.highlight} /></g>}

          {show.highlight && !orig && m.gaps.map((g) => { const b = bodyShift(g); return b.extra > 0 && <rect key={g.id} x={b.right - b.extra} y={g.y - 5 * m.nib} width={b.extra} height={5.6 * m.nib} fill="var(--leaf)" opacity={0.2} pointerEvents="none" />; })}
          {show.spaces && m.gaps.map((g) => {
            const b = bodyShift(g), on = chosen("gap", g.id), x = b.right - (b.extra + b.w) / 2;
            return <g key={g.id} data-pick={`gap|${g.id}`} style={{ cursor: "pointer" }}><rect x={x - 9 * u} y={g.y + 2.6 * m.nib} width={18 * u} height={18 * u} fill="transparent" />
              <path d={`M${x - 6 * u} ${g.y + 2.6 * m.nib + 4 * u}v${7 * u}h${12 * u}v${-7 * u}`} fill="none" stroke={on ? "var(--ink)" : "var(--leaf)"} strokeWidth={(on ? 3 : 1.8) * u} strokeDasharray={g.kind === "inner" ? `${2 * u} ${2 * u}` : undefined} /></g>;
          })}
          {show.marks && m.marks.map((k) => <rect key={k.id} data-pick={`mark|${k.id}`} x={markX(k) - k.w / 2 - 3 * u} y={k.y - 3 * u} width={k.w + 6 * u} height={k.h + 6 * u} rx={3 * u} fill="transparent" stroke={chosen("mark", k.id) ? "var(--ink)" : "var(--ochre)"} strokeWidth={(chosen("mark", k.id) ? 2.4 : 1.1) * u} style={{ cursor: "pointer" }} />)}

          {m.sites.map((s) => {
            const L = Math.round(spec.state.sites[s.id] ?? 0), on = chosen("site", s.id);
            const weak = s.forbidden || s.score < 0.13;
            if (s.locked || !on && (s.extra && L <= 0 || !show.joins && L <= 0 || !show.joins && !show.highlight)) return null;
            const len = orig ? 0 : L, xr = siteX(s, s.zone.right), xl = endX(s, L), low = Math.max(...s.zone.bot);
            const x = len > 0 ? (xr + xl) / 2 : siteX(s), y = low + 1.7 * m.nib;
            const c = L > 0 || s.extra ? "var(--lapis)" : weak ? "#8d8a84" : "var(--lapis)";
            const r = (L > 0 ? (on ? 7 : 5.5) : weak ? 5 : 6.5) * u, end = (s.zone.top.at(-1)! + s.zone.bot.at(-1)!) / 2, start = (s.zone.top[0] + s.zone.bot[0]) / 2;
            return (
              <g key={s.id}>
                {on && <>
                  <line x1={xr} x2={xr} y1={start - 1.3 * m.nib} y2={y} stroke="var(--ink)" strokeWidth={1.4 * u} />
                  <line x1={xl} x2={xl} y1={end - 1.3 * m.nib} y2={y} stroke="var(--ink)" strokeWidth={1.4 * u} />
                  <line x1={xl} x2={xr} y1={y} y2={y} stroke="var(--ink)" strokeWidth={1.4 * u} />
                </>}
                <g data-pick={`site|${s.id}`} style={{ cursor: "pointer" }}>
                  <circle cx={x} cy={y} r={13 * u} fill="transparent" />
                  <circle cx={x} cy={y} r={r} fill={L > 0 ? c : "#fff"} stroke={on ? "var(--ink)" : c} strokeWidth={(L > 0 ? 2 : 1.4) * u} />
                  {L <= 0 && <path d={`M${x - r * 0.55} ${y}h${r * 1.1}M${x} ${y - r * 0.55}v${r * 1.1}`} stroke={on ? "var(--ink)" : c} strokeWidth={1.4 * u} />}
                </g>
                {on && !orig && spec.editable && !s.locked && <g data-handle={s.id} style={{ cursor: "ew-resize" }}>
                  <circle cx={xl} cy={end} r={15 * u} fill="transparent" /><circle cx={xl} cy={end} r={6.5 * u} fill="#fff" stroke="var(--ink)" strokeWidth={2.4 * u} /></g>}
              </g>
            );
          })}
        </g>
        <Ruler v={view} w={size.w} ppi={m.ppi} W={width} />
      </svg>
      <div className="cap"><b>{spec.title}</b><span className="num">{inches(width / m.ppi)} × {inches(orig || targetH <= m.height + 1 ? m.height_in : targetH / m.ppi)} in</span></div>
    </div>
  );
}
