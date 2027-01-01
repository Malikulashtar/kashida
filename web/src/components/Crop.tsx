import { useRef, useState } from "react";
import type { Area } from "@/lib/types";

/** Drag a rectangle around the writing to work on. Positions are fractions of the page. */
export default function Crop({ src, area, onArea, onDone, multi, page, pages, onPage, busy, onBack }: {
  src: string; area: Area | null; onArea: (a: Area | null) => void; onDone: () => void; multi: boolean; page: number; pages: number; onPage: (n: number) => void; busy: boolean; onBack?: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const from = useRef<{ x: number; y: number } | null>(null);
  const [live, setLive] = useState<Area | null>(null);
  const [loading, setLoading] = useState(true);
  const at = (e: React.PointerEvent) => { const r = box.current!.getBoundingClientRect(), c = (v: number) => Math.min(1, Math.max(0, v)); return { x: c((e.clientX - r.left) / r.width), y: c((e.clientY - r.top) / r.height) }; };
  const rect = (a: { x: number; y: number }, b: { x: number; y: number }): Area => [Math.min(a.x, b.x), Math.min(a.y, b.y), Math.max(a.x, b.x), Math.max(a.y, b.y)];
  const show = live ?? area;
  return (
    <div className="crop">
      <div className="cropbar">
        {multi && <span className="pager"><button className="btn small" disabled={page <= 0} onClick={() => { setLoading(true); onPage(page - 1); }} aria-label="Previous page">‹</button>
          <label>Page <input className="in num" type="number" min={1} max={pages} value={page + 1} onChange={(e) => { const n = Math.round(+e.target.value) - 1; if (n >= 0 && n < pages && n !== page) { setLoading(true); onPage(n); } }} /> of {pages}</label>
          <button className="btn small" disabled={page >= pages - 1} onClick={() => { setLoading(true); onPage(page + 1); }} aria-label="Next page">›</button></span>}
        <span className="soft">{show ? "Drag again to change the part." : "Drag a box around the text you want to widen, or use the whole page."}</span>
        <span style={{ flex: 1 }} />
        {onBack && <button className="btn small plain" disabled={busy} onClick={onBack}>Cancel</button>}
        {area && <button className="btn small" onClick={() => onArea(null)}>Whole page</button>}
        <button className="btn small main" disabled={busy} onClick={onDone}>{area ? "Use this text" : "Use the whole page"}</button>
      </div>
      <div className="cropstage">
        <div ref={box} className="croppage" data-testid="crop" onPointerDown={(e) => { e.preventDefault(); (e.currentTarget as Element).setPointerCapture(e.pointerId); from.current = at(e); setLive(null); }}
          onPointerMove={(e) => { if (from.current) setLive(rect(from.current, at(e))); }}
          onPointerUp={(e) => { if (!from.current) return; const a = rect(from.current, at(e)); from.current = null; setLive(null); if (a[2] - a[0] > 0.02 && a[3] - a[1] > 0.008) onArea(a); }}>
          <img src={src} alt={`Page ${page + 1} of the upload`} draggable={false} onLoad={() => setLoading(false)} onError={() => setLoading(false)} />
          {show && <i className="cropbox" style={{ left: `${show[0] * 100}%`, top: `${show[1] * 100}%`, width: `${(show[2] - show[0]) * 100}%`, height: `${(show[3] - show[1]) * 100}%` }} />}
          {loading && <span className="croploading">Loading the page…</span>}
        </div>
      </div>
    </div>
  );
}
