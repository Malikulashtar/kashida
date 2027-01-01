/** Opening and saving, with nothing leaving this computer. */
export const buffer = (f: Blob) => f.arrayBuffer();
const starts = (b: Uint8Array, ...v: number[]) => v.every((x, i) => b[i] === x);
export type Kind = "pdf" | "known" | "project" | "other";
export function kindOf(name: string, data: ArrayBuffer): Kind {
  const b = new Uint8Array(data, 0, Math.min(1024, data.byteLength)), t = new TextDecoder("latin1").decode(b);
  if (t.includes("%PDF")) return "pdf";
  if (t.startsWith('{"kashida":')) return "project";
  if (starts(b, 0x89, 0x50, 0x4e, 0x47) || starts(b, 0xff, 0xd8) || t.startsWith("II*") || t.startsWith("MM\0*") || /<svg/i.test(t) || /\.svg$/i.test(name)) return "known";
  return "other";
}
/** HEIC, WebP, BMP, GIF and whatever else this browser can show. */
export async function toPng(f: Blob): Promise<ArrayBuffer> {
  let b: ImageBitmap;
  try { b = await createImageBitmap(f); } catch { throw new Error("This file cannot be opened. Use PNG, JPG, TIFF, PDF or SVG."); }
  const c = document.createElement("canvas"); c.width = b.width; c.height = b.height; c.getContext("2d")!.drawImage(b, 0, 0);
  return new Promise((ok, no) => c.toBlob((p) => (p ? ok(p.arrayBuffer()) : no(new Error("This picture is too large for the browser."))), "image/png"));
}
/** The Mac app around this page; undefined in a browser. */
export const native: { postMessage: (m: object) => Promise<unknown> } | undefined = (window as any).webkit?.messageHandlers?.kashida;
/** False when the person, or the place this page runs in, did not accept the file. */
export async function saveFile(blob: Blob, name: string): Promise<boolean> {
  if (native) return !!(await native.postMessage({ type: "save", name, data: await b64(await blob.arrayBuffer()) }));
  const c = (window as any).claude;
  if (c?.use) { const d = await c.use("downloads"); if (!d) throw new Error("Saving is not available in this window. Open the page in your own browser."); try { await d.save({ filename: name, data: blob }); return true; } catch { return false; } }
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 60000);
  return true;
}
export const b64 = (d: ArrayBuffer) => new Promise<string>((ok) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1] ?? ""); r.readAsDataURL(new Blob([d])); });
export const unb64 = (s: string) => { const b = atob(s), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u.buffer as ArrayBuffer; };
export const stem = (n: string) => n.replace(/\.[^.]+$/, "");
