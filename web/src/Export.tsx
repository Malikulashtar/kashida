import { useEffect, useRef, useState } from "react";
import type { EditState, Model } from "@/lib/types";
import Stop from "./Stop";
import * as engine from "./engine";
import { native, saveFile, stem } from "./files";

type Check = { points: number; unchanged: number; percent: number };
const FORMATS = [["svg", "SVG"], ["pdf", "PDF"], ["png", "PNG"], ["tiff", "TIFF"], ["jpeg", "JPEG"]], MIME: Record<string, string> = { svg: "image/svg+xml", pdf: "application/pdf", png: "image/png", tiff: "image/tiff", jpeg: "image/jpeg" }, EXT: Record<string, string> = { tiff: "tif", jpeg: "jpg" };

export default function Export({ open, onClose, name, model, state, targetIn, targetH, wIn, id, prepare }: { open: boolean; onClose: () => void; name: string; model: Model; state: EditState; targetIn: number; targetH: number; wIn: number; id: string; prepare: () => Promise<void> }) {
  const ref = useRef<HTMLDialogElement>(null), [fmt, setFmt] = useState("svg"), [dpi, setDpi] = useState(300), [bg, setBg] = useState("transparent"), [col, setCol] = useState("#ffffff"), [busy, setBusy] = useState(""), [msg, setMsg] = useState<{ bad: boolean; text: string } | null>(null);
  useEffect(() => { const d = ref.current!; if (open && !d.open) { setMsg(null); d.showModal(); } if (!open && d.open) d.close(); }, [open]);
  const px = ["png", "tiff", "jpeg"].includes(fmt), h = Math.max(targetH, model.height_in), mp = (wIn * h * dpi * dpi) / 1e6, most = Math.floor(Math.sqrt(160e6 / (wIn * h)));
  const back = bg === "transparent" ? null : bg === "paper" ? "#" + model.paper.map((v) => v.toString(16).padStart(2, "0")).join("") : bg === "white" ? "#ffffff" : col;
  const all = { id, state, target_width_in: targetIn, target_height_in: targetH || null, format: fmt, dpi: px ? dpi : null, background: back };
  const make = async (format: string) => { await prepare(); return (await engine.call("save", { ...all, format })).blob! as BlobPart; };
  const run = async (what: string, f: () => Promise<string | null>, bad = "") => { setBusy(what); setMsg(null); try { const t = await f(); if (t) setMsg({ bad: false, text: t }); } catch (e) { setMsg({ bad: true, text: bad || (e as Error).message }); } setBusy(""); };
  return (
    <dialog ref={ref} onClose={onClose} aria-labelledby="ex"><div className="body">
      <h2 id="ex">Export</h2>
      <p className="num">{+wIn.toFixed(2)} × {+h.toFixed(2)} in</p>
      <div className="seg wide" role="group" aria-label="Format">{FORMATS.map(([f, t]) => <button key={f} aria-pressed={fmt === f} onClick={() => setFmt(f)}>{t}</button>)}</div>
      <p className="soft">{px ? "A picture at the exact size, drawn sharp from the curves." : "Curves at the exact size, for Illustrator, CorelDRAW and printing."}</p>
      {px && <label className="field"><span>Resolution</span><div className="unit"><input id="dpi" className="in num" type="number" min={36} max={2400} value={dpi} onChange={(e) => setDpi(+e.target.value)} /><i>dpi</i></div><span className={`num ${mp > 160 ? "warn-text" : ""}`}>{mp > 160 ? `Too large for a web page. Use up to ${most} dpi, or choose PDF.` : `${Math.round(wIn * dpi).toLocaleString()} × ${Math.round(h * dpi).toLocaleString()} pixels`}</span></label>}
      <label className="field"><span>Background</span><span className="row"><select id="bg" className="in" value={fmt === "jpeg" && bg === "transparent" ? "white" : bg} onChange={(e) => setBg(e.target.value)}>{fmt !== "jpeg" && <option value="transparent">Transparent</option>}<option value="white">White</option><option value="paper">Paper colour of the scan</option><option value="custom">Another colour</option></select>{bg === "custom" && <input type="color" aria-label="Background colour" value={col} onChange={(e) => setCol(e.target.value)} />}</span></label>
      {msg && <div className={`note ${msg.bad ? "bad" : "good"}`} role="status">{msg.text}</div>}
      <Stop on={!!busy} />
      <div className="acts">
        <button className="btn" disabled={!!busy} onClick={() => run("check", async () => { const c = (await engine.call<Check>("verify", all)).value; return `${c.unchanged.toLocaleString()} of ${c.points.toLocaleString()} points of your letters are exactly as they were (${c.percent}%). Only the opened joins are new.`; })}>{busy === "check" ? "Checking…" : "Check my letters"}</button>
        {!px && <button className="btn" disabled={!!busy} onClick={() => run("copy", async () => { const t = await new Blob([await make("svg")]).text(); if (native) await native.postMessage({ type: "copy", text: t }); else await navigator.clipboard.writeText(t); return "Copied as SVG. Paste it into Illustrator, Figma or Inkscape."; }, "The browser did not allow copying. Save the file instead.")}>{busy === "copy" ? "Copying…" : "Copy"}</button>}
        <span className="grow" /><button className="btn plain" onClick={onClose}>Close</button>
        <button className="btn main" disabled={!!busy || px && !(dpi >= 36 && dpi <= 2400 && mp <= 160)} onClick={() => run("save", async () => ((await saveFile(new Blob([await make(fmt)], { type: MIME[fmt] }), `${stem(name)} ${+wIn.toFixed(2)}x${+h.toFixed(2)}in.${EXT[fmt] ?? fmt}`)) ? (native ? "Saved." : "Saved to your downloads.") : "Not saved."))}>{busy === "save" ? "Preparing…" : `Save ${fmt.toUpperCase()}`}</button></div>
    </div></dialog>
  );
}
