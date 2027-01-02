import { useRef, useState } from "react";
import art from "./art.json";
import { Bar } from "./Bar";
import type { Given } from "./files";

declare const SAMPLE: string;
export const KINDS = ".png,.jpg,.jpeg,.tif,.tiff,.pdf,.svg,.webp,.heic,.bmp,.gif,.kashida,image/*,application/pdf";
/** What a new piece of work starts with: how much wider, and whether one text is chosen by hand or every line is taken. */
export type Start = { percent: number; how: "one" | "lines" };

/** The start: files, how much wider, and one button. The picture is real: the sample line before and after the tool opened its joins. */
export default function Home({ busy, error, load, files, setFiles, start, setStart, onGo, onFiles, onSample, onKeys, back }: {
  busy: string | null; error: string | null; load: number; files: Given[]; setFiles: (f: Given[]) => void; start: Start; setStart: (f: (s: Start) => Start) => void;
  onGo: () => void; onFiles: (f: Given[]) => void; onSample: (f: Given) => void; onKeys: () => void; back: { text: string; run: () => void }[];
}) {
  const [over, setOver] = useState(false), work = useRef<HTMLInputElement>(null), box = useRef<HTMLInputElement>(null), many = files.length > 1;
  const sample = () => { const b = atob(SAMPLE), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); onSample(new File([u], "Sample line.png", { type: "image/png" })); };
  const step = (d: number) => setStart((s) => ({ ...s, percent: Math.min(200, Math.max(5, Math.round(s.percent / 5) * 5 + d)) }));
  const took = (e: React.ChangeEvent<HTMLInputElement>) => { const f = [...(e.target.files ?? [])]; if (f.length) onFiles(f); e.target.value = ""; };
  return (
    <div className="app at-start">
      <Bar say={busy ?? (load < 1 && !error ? `Getting ready, ${Math.round(load * 100)}%. You can already choose files.` : error ? "" : "Ready.")} busy={!!busy || load < 1 && !error} slow={!!busy}><button className="btn" onClick={onKeys}>Keyboard shortcuts</button></Bar>
      <main className="start">
        <figure aria-label="A handwritten line before and after">
          <figcaption>As written</figcaption>
          <svg viewBox={`0 0 ${art.w} ${art.down - 24}`} aria-hidden><path d={art.before} fill="#083f37" fillRule="evenodd" transform={`translate(${art.shift} 0)`} /></svg>
          <figcaption>Wider, with curved Kashidas</figcaption>
          <svg viewBox={`0 0 ${art.w} ${art.down - 24}`} role="img" aria-label="The same line, wider, with its new curved Kashidas in gold"><path d={art.after} fill="#083f37" fillRule="evenodd" /><path d={art.gold} fill="#c1841a" /></svg>
          <p className="credit">Dalāʾil al-Khayrāt, Arabe 6859. Source: gallica.bnf.fr / BnF.</p>
        </figure>
        <section>
          <h1>Make your Naskh wider without changing your hand</h1>
          <div className={`drop ${over ? "on" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={() => setOver(false)}>
            <strong>{files.length ? (many ? `${files.length} files` : "1 file") : "Drop your calligraphy here"}</strong>
            <p className="soft">{files.length ? "Add more, or go on." : "PNG, JPG, TIFF, PDF or SVG, or a whole folder. Your files stay on this computer."}</p>
            {files.length > 0 && <ul className="files">{files.map((f, n) => <li key={n}><span className="clip" title={f.name}>{f.name}</span><button className="btn plain small" aria-label={`Leave out ${f.name}`} disabled={!!busy} onClick={() => setFiles(files.filter((_, k) => k !== n))}>✕</button></li>)}</ul>}
            <input id="files" ref={box} className="sr" tabIndex={-1} aria-hidden type="file" multiple accept={KINDS} disabled={!!busy} onChange={took} />
            <button className="btn" disabled={!!busy} onClick={() => box.current!.click()}>{files.length ? "Add files…" : "Choose files…"}</button>
          </div>
          <div className="ask"><span id="pcl">How much wider?</span><span className="step" role="group" aria-labelledby="pcl"><button className="btn icon" aria-label="Less" onClick={() => step(-5)}>−</button><output id="pcs">{start.percent}%</output><button className="btn icon" aria-label="More" onClick={() => step(5)}>+</button></span><small className="soft">You can set the exact size later.</small></div>
          {files.length > 0 && <div className="ask"><span id="hwl">What should be widened?</span>{many ? <b>Every line of these files</b> : <div className="seg" role="group" aria-labelledby="hwl"><button aria-pressed={start.how === "one"} onClick={() => setStart((s) => ({ ...s, how: "one" }))}>A text I choose</button><button aria-pressed={start.how === "lines"} onClick={() => setStart((s) => ({ ...s, how: "lines" }))}>Every line</button></div>}</div>}
          <div className="row wrap">
            <button className="btn main big-btn" disabled={!files.length || !!busy} onClick={onGo}>Add the Kashidas</button>
            <input id="saved" ref={work} className="sr" tabIndex={-1} aria-hidden type="file" accept=".kashida" disabled={!!busy} onChange={took} />
            <button className="btn big-btn" disabled={!!busy} onClick={() => work.current!.click()}>Open saved work…</button>
            {back.map((b) => <button key={b.text} className="btn big-btn clip" disabled={!!busy} onClick={b.run}>{b.text}</button>)}
          </div>
          {error && <div className="note bad" role="alert">{error}</div>}
          <p className="soft">New here? <button className="link" disabled={!!busy} onClick={sample}>Try it with a sample line</button></p>
        </section>
      </main>
    </div>
  );
}
