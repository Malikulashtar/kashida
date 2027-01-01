import { useEffect, useRef, useState } from "react";
import type { Show } from "@/components/Viewer";
import type { Meta, Model, Preprocess, Settings, Tracing } from "@/lib/types";

export function Num({ value, onCommit, unit, min = 0.01, max = 2000, label, id }: { value: number; onCommit: (v: number) => void; unit: string; min?: number; max?: number; label: string; id: string }) {
  const [t, setT] = useState(""), drop = useRef(false), shown = String(+value.toFixed(3));
  useEffect(() => setT(shown), [shown]);
  const go = () => { const v = parseFloat(t.replace(",", ".")); if (Number.isFinite(v) && v >= min && v <= max) { if (Math.abs(v - value) > 1e-6) onCommit(v); } else setT(shown); };
  return <label className="field"><span>{label}</span><div className="unit"><input id={id} className="in num" inputMode="decimal" value={t} onChange={(e) => setT(e.target.value)} onBlur={() => (drop.current ? ((drop.current = false), setT(shown)) : go())} onKeyDown={(e) => { if (e.key === "Escape") drop.current = true; if (e.key === "Enter" || e.key === "Escape") { e.stopPropagation(); e.currentTarget.blur(); } }} /><i>{unit}</i></div></label>;
}
/** A slider that reports only when it is let go, because every change reads the page again. */
function Late({ id, label, say, value, onDone, ...p }: { id: string; label: string; say: (v: number) => string; value: number; min: number; max: number; step: number; onDone: (v: number) => void }) {
  const [v, setV] = useState(value); useEffect(() => setV(value), [value]);
  useEffect(() => { if (v === value) return; const t = setTimeout(() => onDone(v), 450); return () => clearTimeout(t); }, [v]); // eslint-disable-line react-hooks/exhaustive-deps
  return <label className="field"><span className="row"><span>{label}</span><span className="num">{say(v)}</span></span><input id={id} type="range" {...p} value={v} onChange={(e) => setV(+e.target.value)} /></label>;
}
export const Switch = ({ id, on, set, children }: { id: string; on: boolean; set: (b: boolean) => void; children: React.ReactNode }) => <label className="switch"><span>{children}</span><input id={id} type="checkbox" role="switch" checked={on} onChange={(e) => set(e.target.checked)} /></label>;

export function TextPanel({ meta, draft, src, model, busy, targetH, setTargetH, keep, setKeep, onTarget, onSize, onStudy, onStraighten, onCrop, show, setShow }: {
  meta: Meta; draft: Settings; src: string; model: Model | null; busy: boolean; targetH: number; setTargetH: (h: number) => void; keep: boolean; setKeep: (b: boolean) => void;
  onTarget: (w: number) => void; onSize: (written: number, needed: number) => void; onStudy: (s: Settings) => void; onStraighten: (d: number) => void; onCrop: () => void; show: Show; setShow: (f: (s: Show) => Show) => void;
}) {
  const ratio = model ? model.height / model.width : 0.2, h = draft.width_in * ratio, p = draft.preprocess, t = draft.trace, scan = model?.traced;
  const [text, setText] = useState(draft.text); useEffect(() => setText(draft.text), [draft.text]);
  const size = (w: number) => onSize(w, Math.max(w, Math.round(draft.target_width_in * (w / draft.width_in) * 100) / 100)), flip = (k: keyof Show) => () => setShow((s) => ({ ...s, [k]: !s[k] }));
  const pre = (k: Partial<Preprocess>) => onStudy({ ...draft, preprocess: { ...p, ...k } }), tr = (k: Partial<Tracing>) => onStudy({ ...draft, trace: { ...t, ...k } });
  return (
    <aside className="side l" aria-label="Text and size">
      <section className="block"><h2>Your text</h2>
        {src && <img className="thumb" src={src} alt="The chosen part of your original" />}
        <p className="soft clip" title={meta.name}>{meta.name}{meta.pages.length > 1 ? `, page ${draft.page + 1}` : ""}</p>
        <button className="btn" disabled={busy} onClick={onCrop}>Choose other text</button>
      </section>
      <section className="block"><h2>Size</h2>
        <div className="two"><Num id="w0" label="Written width" unit="in" value={draft.width_in} onCommit={size} /><Num id="h0" label="Written height" unit="in" value={h} onCommit={(v) => size(v / ratio)} />
          <Num id="w1" label="Needed width" unit="in" value={draft.target_width_in} min={draft.width_in} onCommit={onTarget} /><Num id="h1" label="Canvas height" unit="in" value={Math.max(targetH, h)} min={h - 1e-6} onCommit={setTargetH} /></div>
        <Switch id="keep" on={keep} set={setKeep}>Keep the needed width</Switch>
        <p className="soft">{keep ? "When you add or change a Kashida, the app's own ones give or take the space. Yours stay as you set them." : "Every change makes the writing wider or narrower."}</p>
        {model && Math.abs(model.tilt) >= 0.7 && <div className="note info"><span>The line seems to tilt by about {Math.abs(model.tilt).toFixed(1)}°.</span><button className="link" disabled={busy} onClick={() => onStraighten(model.tilt)}>Straighten it</button></div>}
        {draft.rotate !== 0 && <p className="soft">Straightened by {Math.abs(draft.rotate).toFixed(1)}°. <button className="link" disabled={busy} onClick={() => onStraighten(-draft.rotate)}>Undo</button></p>}
        {model?.warnings.map((w) => <div key={w} className="note warn"><span>{w}</span></div>)}
      </section>
      <section className="block"><h2>Show</h2>
        <Switch id="s1" on={show.highlight} set={flip("highlight")}>New strokes in gold</Switch><Switch id="s2" on={show.joins} set={flip("joins")}>Places to add (+)</Switch><Switch id="s3" on={show.spaces} set={flip("spaces")}>Word spaces</Switch><Switch id="s4" on={show.marks} set={flip("marks")}>Dots and marks</Switch>
      </section>
      <section className="block"><h2>What does it say? <span className="soft">Optional</span></h2>
        <textarea id="text" className="in" lang="ar" rows={2} aria-label="Text of the composition" placeholder="وصلى الله على سيدنا محمد" value={text} onChange={(e) => setText(e.target.value)} />
        <button className="btn" disabled={busy || text === draft.text} onClick={() => onStudy({ ...draft, text })}>Use this text</button>
        <p className="soft">It helps the app name the letters. It is never drawn. Use one line per written line.</p>
        {model && draft.text.trim() && model.lines.map((l) => l.text_confidence != null && <p key={l.id} className="soft">Line {l.id + 1}: {l.text_confidence > 0.35 ? "the text fits the strokes" : "the text did not fit, so it is not used"}.</p>)}
      </section>
      <details className="block"><summary>If something was read wrongly</summary>
        <label className="field"><span>Written lines</span><select id="lines" className="in" value={draft.lines} onChange={(e) => onStudy({ ...draft, lines: +e.target.value })}><option value={0}>Found automatically</option>{[1, 2, 3, 4, 5, 6, 8, 10, 12].map((n) => <option key={n} value={n}>{n}</option>)}</select></label>
        {scan && <>
          <Late id="thr" label="Ink threshold" say={(v) => (p.threshold == null && v === scan.threshold ? "automatic" : `${Math.round(v * 100)}`)} min={0.1} max={0.9} step={0.01} value={p.threshold ?? scan.threshold} onDone={(v) => pre({ threshold: v })} />
          {p.threshold != null && <button className="link" onClick={() => pre({ threshold: null })}>Back to automatic</button>}
          <Late id="specks" label="Remove specks" say={(v) => `up to ${Math.round(v * 100)}% of a dot`} min={0} max={0.8} step={0.05} value={p.denoise} onDone={(v) => pre({ denoise: v })} />
          <Late id="smooth" label="Smoothness" say={(v) => `${Math.round(v * 100)}`} min={0} max={1} step={0.01} value={t.smooth} onDone={(v) => tr({ smooth: v })} />
          <Switch id="even" on={p.background_removal} set={(b) => pre({ background_removal: b })}>Even out paper and light</Switch>
          <Switch id="gaps" on={t.close_gaps} set={(b) => tr({ close_gaps: b })}>Fill streaks of a dry pen</Switch>
        </>}
      </details>
    </aside>
  );
}
