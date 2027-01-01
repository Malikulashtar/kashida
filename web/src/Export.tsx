import { useEffect, useRef, useState } from "react";
import type { EditState } from "@/lib/types";
import { make, PIXELS, sized, type Format } from "./desk";
import { front, type Source, type Work } from "./engine";
import { native, saveFile } from "./files";
import Stop from "./Stop";

type Check = { points: number; unchanged: number; percent: number };
const FORMATS = [["svg", "SVG"], ["pdf", "PDF"], ["png", "PNG"], ["tiff", "TIFF"], ["jpeg", "JPEG"]];

/** Format, resolution and background. `most`: the largest artwork it is for, in inches. */
export function useFormat() { return useState({ fmt: "svg", dpi: 300, bg: "transparent", col: "#ffffff" }); }
export const formatOf = (v: ReturnType<typeof useFormat>[0], paper?: number[]): Format => ({ format: v.fmt, dpi: v.dpi, background: v.bg === "transparent" ? null : v.bg === "paper" && paper ? "#" + paper.map((x) => x.toString(16).padStart(2, "0")).join("") : v.bg === "custom" ? v.col : "#ffffff" });
export const tooLarge = (v: ReturnType<typeof useFormat>[0], most: [number, number]) => PIXELS.has(v.fmt) && !(v.dpi >= 36 && v.dpi <= 2400 && most[0] * most[1] * v.dpi * v.dpi <= 160e6);
export function FormatFields({ v, set, most, one }: { v: ReturnType<typeof useFormat>[0]; set: ReturnType<typeof useFormat>[1]; most: [number, number]; one: boolean }) {
  const px = PIXELS.has(v.fmt), [w, h] = most, bad = w * h * v.dpi * v.dpi > 160e6, up = Math.floor(Math.sqrt(160e6 / (w * h)));
  return <>
    <div className="seg wide" role="group" aria-label="Format">{FORMATS.map(([f, t]) => <button key={f} aria-pressed={v.fmt === f} onClick={() => set((s) => ({ ...s, fmt: f }))}>{t}</button>)}</div>
    <p className="soft">{px ? "A picture at the exact size, drawn sharp from the curves." : "Curves at the exact size, for Illustrator, CorelDRAW and printing."}</p>
    {px && <label className="field"><span>Resolution</span><div className="unit"><input id="dpi" className="in num" type="number" min={36} max={2400} value={v.dpi} onChange={(e) => set((s) => ({ ...s, dpi: +e.target.value }))} /><i>dpi</i></div><span className={`num ${bad ? "warn-text" : ""}`}>{bad ? `Too large for a web page. Use up to ${up} dpi, or choose PDF.` : one ? `${Math.round(w * v.dpi).toLocaleString()} × ${Math.round(h * v.dpi).toLocaleString()} pixels` : ""}</span></label>}
    <label className="field"><span>Background</span><span className="row"><select id="bg" className="in" value={v.fmt === "jpeg" && v.bg === "transparent" ? "white" : v.bg} onChange={(e) => set((s) => ({ ...s, bg: e.target.value }))}>{v.fmt !== "jpeg" && <option value="transparent">Transparent</option>}<option value="white">White</option>{one && <option value="paper">Paper colour of the scan</option>}<option value="custom">Another colour</option></select>{v.bg === "custom" && <input type="color" aria-label="Background colour" value={v.col} onChange={(e) => set((s) => ({ ...s, col: e.target.value }))} />}</span></label>
  </>;
}

export default function Export({ open, onClose, source, work, state, targetH, wIn, onCopy }: { open: boolean; onClose: () => void; source: Source; work: Work; state: EditState; targetH: number; wIn: number; onCopy: () => Promise<string> }) {
  const ref = useRef<HTMLDialogElement>(null), [v, set] = useFormat(), [busy, setBusy] = useState(""), [msg, setMsg] = useState<{ bad: boolean; text: string } | null>(null);
  useEffect(() => { const d = ref.current!; if (open && !d.open) { setMsg(null); d.showModal(); } if (!open && d.open) d.close(); }, [open]);
  const model = work.an.model, h = Math.max(targetH, model.height_in);
  const run = async (what: string, f: () => Promise<string | null>) => { setBusy(what); setMsg(null); try { const t = await f(); if (t) setMsg({ bad: false, text: t }); } catch (e) { setMsg({ bad: true, text: (e as Error).message }); } setBusy(""); };
  return (
    <dialog ref={ref} onClose={onClose} aria-labelledby="ex"><div className="body">
      <h2 id="ex">Export</h2>
      <p className="num">{+wIn.toFixed(2)} × {+h.toFixed(2)} in</p>
      <FormatFields v={v} set={set} most={[wIn, h]} one />
      {msg && <div className={`note ${msg.bad ? "bad" : "good"}`} role="status">{msg.text}</div>}
      <Stop on={!!busy} />
      <div className="acts">
        <button className="btn" disabled={!!busy} onClick={() => run("check", async () => { const c = (await front.work<Check>(source, work, "verify", { state, target_width_in: work.an.target_width_in })).value; return `${c.unchanged.toLocaleString()} of ${c.points.toLocaleString()} points of your letters are exactly as they were (${c.percent}%). Only the opened joins are new.`; })}>{busy === "check" ? "Checking…" : "Check my letters"}</button>
        <button className="btn" disabled={!!busy} title="Shift and Ctrl or ⌘ C" onClick={() => run("copy", onCopy)}>{busy === "copy" ? "Copying…" : "Copy"}</button>
        <span className="grow" /><button className="btn plain" onClick={onClose}>Close</button>
        <button className="btn main" disabled={!!busy || tooLarge(v, [wIn, h])} onClick={() => run("save", async () => ((await saveFile(await make(front, source, work, state, targetH, formatOf(v, model.paper)), sized(source.name, wIn, h, v.fmt))) ? (native ? "Saved." : "Saved to your downloads.") : "Not saved."))}>{busy === "save" ? "Preparing…" : `Save ${v.fmt.toUpperCase()}`}</button></div>
    </div></dialog>
  );
}
