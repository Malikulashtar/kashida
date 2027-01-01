import Stop from "./Stop";
import { useState } from "react";
import art from "./art.json";

declare const SAMPLE: string;
/** The start. The picture is real: a word of the sample line before and after the tool opened its join. */
export default function Home({ onFile, busy, error, load }: { onFile: (f: File) => void; busy: string | null; error: string | null; load: number }) {
  const [on, setOn] = useState(false);
  const sample = () => { const b = atob(SAMPLE), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); onFile(new File([u], "Sample line.png", { type: "image/png" })); };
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
        <p>Choose your text. The app opens its joins with curved Kashidas, and you add more wherever you like.</p>
        <label className={`drop ${on ? "on" : ""}`} onDragOver={(e) => { e.preventDefault(); setOn(true); }} onDragLeave={() => setOn(false)} onDrop={() => setOn(false)}>
          <input id="file" className="sr" type="file" accept=".png,.jpg,.jpeg,.tif,.tiff,.pdf,.svg,.webp,.heic,.bmp,.gif,.kashida,image/*,application/pdf" disabled={!!busy} onChange={(e) => { const f = e.target.files?.[0]; if (f) onFile(f); e.target.value = ""; }} />
          <strong>{busy ?? "Open your calligraphy"}</strong><span>Tap to choose, or drop a file here. PNG, JPG, TIFF, PDF, SVG or a saved project.</span>
        </label>
        <p className="row wrap"><button className="link" disabled={!!busy} onClick={sample}>Try it with a sample line</button><span className="soft">Your files stay on this device.</span></p>
        <p className="soft credit">Sample: Dalāʾil al-Khayrāt, Arabe 6859. Source: gallica.bnf.fr / BnF.</p>
        <Stop on={!!busy} />
        {error && <div className="note bad" role="alert">{error}</div>}
        {load < 1 && !error && <div className="load" role="progressbar" aria-label="Getting ready" aria-valuenow={Math.round(load * 100)}><i style={{ width: `${load * 100}%` }} /><span>Getting ready, {Math.round(load * 100)}%. You can already choose a file.</span></div>}
      </section>
    </main>
  );
}
