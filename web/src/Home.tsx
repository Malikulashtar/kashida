import { useState, type ReactNode } from "react";
import art from "./art.json";
import type { Given } from "./files";
import Stop from "./Stop";

declare const SAMPLE: string;
export const KINDS = ".png,.jpg,.jpeg,.tif,.tiff,.pdf,.svg,.webp,.heic,.bmp,.gif,.kashida,image/*,application/pdf";
/** A place to choose files or drop them. What is dropped is taken by the window as a whole. */
export function Drop({ id, many, busy, onFiles, title, children, strong }: { id: string; many: boolean; busy: boolean; onFiles: (f: Given[]) => void; title: string; children: ReactNode; strong?: boolean }) {
  const [on, setOn] = useState(false);
  return <label className={`drop ${on ? "on" : ""} ${strong ? "strong" : ""}`} data-drop={many ? "batch" : "single"} onDragOver={(e) => { e.preventDefault(); setOn(true); }} onDragLeave={() => setOn(false)} onDrop={() => setOn(false)}>
    <input id={id} className="sr" type="file" multiple={many} accept={KINDS} disabled={busy} onChange={(e) => { const f = [...(e.target.files ?? [])]; if (f.length) onFiles(f); e.target.value = ""; }} />
    <strong>{title}</strong><span>{children}</span>
  </label>;
}

/** The start. The picture is real: a word of the sample line before and after the tool opened its join. */
export default function Home({ onSingle, onBatch, busy, error, load, single, batch, goSingle, goBatch, onKeys }: {
  onSingle: (f: Given[]) => void; onBatch: (f: Given[]) => void; busy: string | null; error: string | null; load: number; single: string | null; batch: string | null; goSingle: () => void; goBatch: () => void; onKeys: () => void;
}) {
  const sample = () => { const b = atob(SAMPLE), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); onSingle([new File([u], "Sample line.png", { type: "image/png" })]); };
  return (
    <main className="start">
      <header><span className="mark" lang="ar">كشيدة</span><b>Kashida</b></header>
      <figure aria-label="A handwritten line before and after">
        <figcaption>As written</figcaption>
        <svg viewBox={`0 0 ${art.w} ${art.down - 24}`} aria-hidden><path d={art.before} fill="#1a1a1a" fillRule="evenodd" transform={`translate(${art.shift} 0)`} /></svg>
        <figcaption>Wider, with curved Kashidas</figcaption>
        <svg viewBox={`0 0 ${art.w} ${art.down - 24}`} role="img" aria-label="The same line, wider, with its new curved Kashidas in gold"><path d={art.after} fill="#1a1a1a" fillRule="evenodd" /><path d={art.gold} fill="#c1841a" /></svg>
      </figure>
      <section>
        <h1>Make your Naskh wider without changing your hand</h1>
        <div className="ways">
          <div><Drop id="file" many={false} busy={!!busy} onFiles={onSingle} title={busy ?? "Single artwork"}>Choose your text, and add Kashidas wherever you like. Tap to choose, or drop a file here.</Drop>{single && <button className="link" disabled={!!busy} onClick={goSingle}>Carry on with “{single}”</button>}</div>
          <div><Drop id="files" many busy={!!busy} onFiles={onBatch} title="Batch processing">Many files, a folder or a whole PDF at once. Every line can become a file of its own.</Drop>{batch && <button className="link" disabled={!!busy} onClick={goBatch}>Carry on with {batch}</button>}</div>
        </div>
        <p className="soft">PNG, JPG, TIFF, PDF, SVG or saved work. Your files stay on this device.</p>
        <p className="row wrap"><button className="link" disabled={!!busy} onClick={sample}>Try it with a sample line</button><button className="link" onClick={onKeys}>Keyboard shortcuts</button></p>
        <p className="soft credit">Sample: Dalāʾil al-Khayrāt, Arabe 6859. Source: gallica.bnf.fr / BnF.</p>
        <Stop on={!!busy} />
        {error && <div className="note bad" role="alert">{error}</div>}
        {load < 1 && !error && <div className="load" role="progressbar" aria-label="Getting ready" aria-valuenow={Math.round(load * 100)}><i style={{ width: `${load * 100}%` }} /><span>Getting ready, {Math.round(load * 100)}%. You can already choose a file.</span></div>}
      </section>
    </main>
  );
}
