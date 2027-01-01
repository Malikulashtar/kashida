/** Opening and saving, with nothing leaving this computer. */
const starts = (b: Uint8Array, ...v: number[]) => v.every((x, i) => b[i] === x);
export type Kind = "pdf" | "known" | "project" | "batch" | "other";
export async function kindOf(f: Blob, name: string): Promise<Kind> {
  const b = new Uint8Array(await f.slice(0, 1024).arrayBuffer()), t = new TextDecoder("latin1").decode(b);
  if (t.includes("%PDF")) return "pdf";
  if (t.startsWith('{"kashida":')) return "project";
  if (starts(b, 0x50, 0x4b, 3, 4) && /\.kashida$/i.test(name)) return "batch";
  if (starts(b, 0x89, 0x50, 0x4e, 0x47) || starts(b, 0xff, 0xd8) || t.startsWith("II*") || t.startsWith("MM\0*") || /<svg/i.test(t) || /\.svg$/i.test(name)) return "known";
  return "other";
}
/** HEIC, WebP, BMP, GIF and whatever else this browser can show. */
export async function toPng(f: Blob): Promise<Blob> {
  let b: ImageBitmap;
  try { b = await createImageBitmap(f); } catch { throw new Error("This file cannot be opened. Use PNG, JPG, TIFF, PDF or SVG."); }
  const c = document.createElement("canvas"); c.width = b.width; c.height = b.height; c.getContext("2d")!.drawImage(b, 0, 0); b.close();
  return new Promise((ok, no) => c.toBlob((p) => (p ? ok(p) : no(new Error("This picture is too large for the browser."))), "image/png"));
}
/** The Mac app around this page; undefined in a browser. */
export const native: { postMessage: (m: object) => Promise<any> } | undefined = (window as any).webkit?.messageHandlers?.kashida;

/** A file and, in the Mac app, where it lives: `at` stands for its place on the disk. */
export type Given = File & { at?: number };
/** Fetches files the Mac app was asked to open. */
export async function fetched(list: { name: string; url: string; at: number }[]): Promise<Given[]> {
  const out: Given[] = [];
  for (const f of list) try { out.push(Object.assign(new File([await (await fetch(f.url)).blob()], f.name), { at: f.at })); } catch { throw new Error(`“${f.name}” could not be read.`); }
  return out;
}
/** Everything that was dropped; folders are opened, and their pictures come in the order of their names. */
export async function dropped(d: DataTransfer): Promise<Given[]> {
  const entries = [...d.items].map((i) => i.webkitGetAsEntry?.()).filter(Boolean) as any[];
  if (!entries.some((e) => e.isDirectory)) return [...d.files];
  const out: File[] = [], file = (e: any) => new Promise<File>((ok, no) => e.file(ok, no));
  const walk = async (e: any, top: boolean) => {
    if (e.isFile) { if (top || /\.(png|jpe?g|tiff?|pdf|svg|webp|heic|bmp|gif)$/i.test(e.name) && !e.name.startsWith(".")) out.push(await file(e)); return; }
    const r = e.createReader(), all: any[] = [];
    for (;;) { const some: any[] = await new Promise((ok, no) => r.readEntries(ok, no)); if (!some.length) break; all.push(...some); }
    for (const x of all.sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }))) await walk(x, false);
  };
  for (const e of entries) await walk(e, true);
  return out;
}

/** Where a file is being written. Nothing takes its final place before `end(true)`. */
export type Sink = { name: string; at?: number; write: (b: Uint8Array | Blob) => Promise<void>; end: (good: boolean) => Promise<boolean> };
export type To = { at?: number; folder?: number };
const PIECE = 3 << 20;
const LOST = "The file could not be written. Is there enough free space?";
/** Null when the person decided not to save. */
export async function sink(name: string, to: To = {}): Promise<Sink | null> {
  if (native) {
    const r = await native.postMessage({ type: "begin", name, ...to });
    if (!r) return null;
    const part = async (b: Blob) => { if (!(await native!.postMessage({ type: "part", writer: r.writer, data: await b64(b) }))) throw new Error(LOST); };
    return { name: r.name, at: r.at, write: async (b) => { const x = b instanceof Blob ? b : new Blob([b as BlobPart]); for (let i = 0; i < x.size; i += PIECE) await part(x.slice(i, i + PIECE)); }, end: async (good) => !!(await native!.postMessage({ type: "end", writer: r.writer, good })) };
  }
  const all: BlobPart[] = [];
  return { name, write: async (b) => { all.push(b as BlobPart); }, end: async (good) => good && download(new Blob(all), name) };
}
async function download(blob: Blob, name: string): Promise<boolean> {
  const c = (window as any).claude;
  if (c?.use) { const d = await c.use("downloads"); if (!d) throw new Error("Saving is not available in this window. Open the page in your own browser."); try { await d.save({ filename: name, data: blob }); return true; } catch { return false; } }
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 60000);
  return true;
}
/** False when the person, or the place this page runs in, did not accept the file. */
export async function saveFile(data: Uint8Array | Blob, name: string, to: To = {}): Promise<{ name: string; at?: number } | null> {
  const s = await sink(name, to); if (!s) return null;
  try { await s.write(data); } catch (e) { await s.end(false); throw e; }
  return (await s.end(true)) ? { name: s.name, at: s.at } : null;
}
export const b64 = (d: Blob) => new Promise<string>((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1] ?? ""); r.onerror = () => no(new Error("The file could not be read.")); r.readAsDataURL(d); });
export const unb64 = (s: string) => { const b = atob(s), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u.buffer as ArrayBuffer; };
export const stem = (n: string) => n.replace(/\.[^.]+$/, "");
export const MIME: Record<string, string> = { svg: "image/svg+xml", pdf: "application/pdf", png: "image/png", tiff: "image/tiff", jpeg: "image/jpeg" }, EXT: Record<string, string> = { svg: "svg", pdf: "pdf", png: "png", tiff: "tif", jpeg: "jpg" };
