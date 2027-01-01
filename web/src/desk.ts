/** What the single artwork and the batch have in common: opening files, sizes, and finished artwork. */
import { combine, NOTHING, type Mine } from "@/lib/fit";
import { compute, place } from "@/lib/layout";
import type { Area, EditState, Meta, Model, Plan, Settings } from "@/lib/types";
import { newId, type Engine, type Source, type Work } from "./engine";
import { b64, EXT, kindOf, MIME, native, stem, toPng, unb64 } from "./files";
import { openPdf } from "./pdf";

export const SCAN: { trace: Settings["trace"]; preprocess: Settings["preprocess"] } = { trace: { smooth: 0.35, close_gaps: true, pure_black: true, extrema: true }, preprocess: { background_removal: true, contrast: 1, threshold: null, denoise: 0.35, isolate_strokes: true } };
const two = (v: number) => Math.round(v * 100) / 100;
export const widthOf = (m: Meta, page: number, a: Area | null) => { const p = m.pages[page], w = p.width_in ?? (page === 0 && m.width_in ? m.width_in : p.w / 300); return Math.max(0.1, two(w * (a ? a[2] - a[0] : 1))); };
export const settingsFor = (m: Meta, page = 0, area: Area | null = null): Settings => { const w = widthOf(m, page, area); return { page, area, rotate: 0, ...SCAN, width_in: w, target_width_in: Math.round(w * 125) / 100, lines: 0, text: "", manual: [], gap_kinds: {} }; };
/** One line on a sheet of its own size: worked on as it is, without choosing a part. */
export const isLine = (p: { w: number; h: number }) => p.h / p.w <= 0.6;

export async function openSource(f: Blob, name: string): Promise<Source> {
  if (!f.size) throw new Error("The file is empty.");
  let kind = await kindOf(f, name);
  if (kind === "other") { f = await toPng(f); name = stem(name) + ".png"; kind = "known"; }
  if (kind === "project" || kind === "batch") throw new Error("This is a saved project. Open it on its own.");
  return { id: newId(), name, data: f, pdf: kind === "pdf" ? await openPdf(await f.arrayBuffer()) : null, meta: null };
}

/** Everything a saved project holds. */
export type Saved = { source: Source; settings: Settings; key: string; mine: Mine; keep: boolean; targetH: number; edited: unknown };
export async function readProject(f: Blob): Promise<Saved> {
  let p: any; try { p = JSON.parse(await f.text()); } catch { throw new Error("This project is damaged and cannot be opened."); }
  const old = p.states?.[p.key] as EditState | undefined;
  return { source: await openSource(new Blob([unb64(p.original)]), p.name), settings: { ...p.settings, ...(p.look ?? {}), manual: p.settings.manual ?? [] }, edited: p.shapes ?? null, targetH: p.targetH ?? 0, keep: p.keep ?? true, key: p.key ?? "balanced", mine: p.mine ?? (old ? { ...NOTHING, ...old } : NOTHING) };
}
export async function writeProject(s: Saved): Promise<Blob> {
  return new Blob([JSON.stringify({ kashida: 2, name: s.source.name, settings: s.settings, shapes: s.edited, targetH: s.targetH, key: s.key, mine: s.mine, keep: s.keep, original: await b64(s.source.data) })]);
}

/** The same writing at another written or needed size. Nothing is read again. */
export async function resize(e: Engine, s: Source, w: Work, width: number, target: number): Promise<Work> {
  const settings = { ...w.settings, width_in: width, target_width_in: target }, m = w.an.model, ppi = m.width / width;
  const plans = (await e.work<Plan[]>(s, { ...w, settings }, "plans", { target })).value;
  return { ...w, settings, an: { ...w.an, plans, target_width_in: target, model: { ...m, ppi, width_in: width, height_in: m.height / ppi } } };
}

/** The same places in a new reading of the page, found by position. */
export function carry(mine: Mine, was: Model, now: Model): Mine {
  const f = now.width / was.width;
  const near = (xs: { id: string; x: number; y?: number; top?: number }[], ys: { id: string; x: number; y?: number; top?: number }[]) => Object.fromEntries(ys.flatMap((y) => {
    const b = xs.map((x) => [Math.hypot(x.x - y.x * f, ((x.top ?? x.y ?? 0) - (y.top ?? y.y ?? 0) * f) * 0.5), x.id] as const).sort((p, q) => p[0] - q[0])[0];
    return b && b[0] < 0.7 * now.nib ? [[y.id, b[1]]] : [];
  }));
  const S = near(now.sites, was.sites), G = near(now.gaps, was.gaps), M = near(now.marks, was.marks);
  const to = (d: Record<string, number>, map: Record<string, string>, q = f) => Object.fromEntries(Object.entries(d).flatMap(([k, n]) => (map[k] ? [[map[k], n * q]] : [])));
  return { sites: to(mine.sites, S), gaps: to(mine.gaps, G), marks: to(mine.marks, M), sag: to(mine.sag, S, 1) };
}

/** What one version comes to: every length, how wide it gets, and how much of the needed width that is. */
export function outcome(w: Work, key: string, mine: Mine, keep: boolean) {
  const m = w.an.model, targetPx = w.an.target_width_in * m.ppi, needPx = Math.max(0, targetPx - m.width), plan = w.an.plans.find((p) => p.key === key) ?? w.an.plans[1];
  const state = combine(m, plan.state, mine, needPx, keep), sh = compute(m, state), got = Math.min(...m.lines.map((l) => sh.added[l.id]));
  return { state, targetPx, needPx, got, share: needPx > 0.5 ? got / needPx : 1, count: Object.values(state.sites).filter((v) => v > 0).length, W: place(m, sh, targetPx).W };
}

export type Format = { format: string; dpi: number; background: string | null };
export const PIXELS = new Set(["png", "tiff", "jpeg"]);
export async function make(e: Engine, s: Source, w: Work, state: EditState, targetH: number, f: Format): Promise<Uint8Array> {
  return (await e.work(s, w, "save", { state, target_width_in: w.an.target_width_in, target_height_in: targetH || null, format: f.format, dpi: PIXELS.has(f.format) ? f.dpi : null, background: f.format === "jpeg" ? f.background ?? "#ffffff" : f.background })).blob!;
}
export const sized = (name: string, w: number, h: number, format: string) => `${stem(name)} ${+w.toFixed(2)}x${+h.toFixed(2)}in.${EXT[format]}`;

/** Puts the artwork on the clipboard, as curves and as a picture, so that every program finds something it can use. */
export async function copyArtwork(e: Engine, s: Source, w: Work, state: EditState, targetH: number, wIn: number): Promise<string> {
  const get = (format: string) => make(e, s, w, state, targetH, { format, dpi: Math.min(300, Math.floor(4000 / wIn)), background: null });
  if (native) {
    const all: Record<string, string> = {}; for (const f of ["pdf", "svg", "png"]) all[f] = await b64(new Blob([await get(f) as BlobPart]));
    if (!(await native.postMessage({ type: "copy", ...all }))) throw new Error("The artwork could not be copied.");
    return "Copied. Paste it into Illustrator, Pages, Word or any other program.";
  }
  const svg = get("svg").then((b) => new Blob([b as BlobPart], { type: "text/plain" }));
  try {
    try { await navigator.clipboard.write([new ClipboardItem({ "text/plain": svg, "image/png": svg.then(() => get("png")).then((b) => new Blob([b as BlobPart], { type: MIME.png })) })]); }
    catch { await navigator.clipboard.writeText(await (await svg).text()); }
  } catch { throw new Error("The browser did not allow copying. Save the file instead."); }
  return "Copied as curves and as a picture. Paste it where you need it.";
}
