/** What is open is also kept on this computer, so that it comes back by itself next time. It does not take the place of saving. */
import type { Saved } from "@/desk";
import { openSource } from "@/desk";
import { newId, type Source, type Work } from "@/engine";
import { openPdf } from "@/pdf";
import { batch, pageOf, type Item, type Look, type Snap } from "./batch";

declare const VERSION: string;
type Put = [string, unknown];
const db = () => new Promise<IDBDatabase>((ok, no) => { const o = indexedDB.open("kashida", 1); o.onupgradeneeded = () => o.result.createObjectStore("kept"); o.onerror = () => no(o.error); o.onsuccess = () => ok(o.result); });
async function read<T>(...keys: string[]): Promise<T[]> {
  const d = await db();
  try { return await new Promise((ok, no) => { const t = d.transaction("kept", "readonly"), s = t.objectStore("kept"), q = keys.map((k) => s.get(k)); t.oncomplete = () => ok(q.map((r) => r.result)); t.onerror = t.onabort = () => no(t.error); }); } finally { d.close(); }
}
/** All of it or nothing: what belongs to `part` and is not named in `hold` goes. */
async function write(part: string, puts: Put[], hold: Set<string>) {
  const d = await db();
  try {
    await new Promise<void>((ok, no) => {
      const t = d.transaction("kept", "readwrite"), s = t.objectStore("kept"), q = s.getAllKeys();
      q.onsuccess = () => { for (const k of q.result) if (String(k).split("/")[0] === part && !hold.has(String(k))) s.delete(k); for (const [k, v] of puts) s.put(v, k); };
      t.oncomplete = () => ok(); t.onerror = t.onabort = () => no(t.error);
    });
  } finally { d.close(); }
}

// one thing after the other, and never more often than needed
let chain: Promise<unknown> = Promise.resolve();
const due = new Map<string, { t: number; f: () => Promise<void> }>();
const go = (k: string) => { const w = due.get(k); if (!w) return; clearTimeout(w.t); due.delete(k); chain = chain.then(w.f).catch(() => {}); };   // no room, or a private window: then it is simply not offered next time
function soon(k: string, f: () => Promise<void>, ms: number) { const w = due.get(k); if (w) w.f = f; else due.set(k, { f, t: window.setTimeout(() => go(k), ms) }); }
export const flush = () => { [...due.keys()].forEach(go); return chain; };
window.addEventListener?.("pagehide", () => { flush(); });

const RUN = Date.now().toString(36), names = new WeakMap<object, string>(), stored = new Set<string>(); let count = 0;
const nameFor = (o: object, kind: string) => { let n = names.get(o); if (!n) names.set(o, (n = `${kind}/${RUN}${(count++).toString(36)}`)); return n; };

// ------------------------------------------------------------------ one artwork
type One = { app: string; name: string; file: string; settings: Saved["settings"]; key: string; mine: Saved["mine"]; keep: boolean; targetH: number; edited: unknown; dirty: boolean };
export function keepOne(p: Saved, dirty: boolean) {
  soon("one", async () => {
    const { source, ...rest } = p, file = nameFor(source, "one/file"), puts: Put[] = stored.has(file) ? [] : [[file, await source.data.arrayBuffer()]];
    await write("one", [...puts, ["one", { ...rest, app: VERSION, name: source.name, file, dirty } satisfies One]], new Set(["one", file])); stored.add(file);
  }, 300);
}
export async function takeOne(): Promise<{ saved: Saved; dirty: boolean }> {
  const [o] = await read<One>("one"), [data] = await read<ArrayBuffer>(o.file), source = await openSource(new Blob([data]), o.name);
  names.set(source, o.file); stored.add(o.file);
  return { saved: { source, settings: o.settings, key: o.key, mine: o.mine, keep: o.keep, targetH: o.targetH, edited: o.edited }, dirty: o.dirty };
}

// ------------------------------------------------------------------ a batch
type Kept = Omit<Item, "source" | "work"> & { source: number; work: { at: string; id: string; settings: Work["settings"]; edited: unknown } | null };
type Many = { app: string; name: string; title: string; count: number; changed: boolean; common: Snap["common"]; split: boolean; sources: { at: string; name: string; meta: Source["meta"] }[]; looks: { at: string; source: number; page: number; lines: Look["lines"]; w: number; h: number }[]; items: Kept[] };
/** Only what is new is written: a page or a reading never changes once it is there. */
async function writeBatch() {
  const s = batch.snap;
  if (!s.items.length) { stored.forEach((k) => k.startsWith("batch") && stored.delete(k)); return write("batch", [], new Set()); }
  const sources = [...new Set(s.items.map((i) => i.source))], used = new Set(s.items.map(pageOf)), puts: Put[] = [], hold = new Set(["batch"]);
  const need = async (o: object, kind: string, data: () => Promise<unknown> | unknown) => { const k = nameFor(o, kind); hold.add(k); if (!stored.has(k)) puts.push([k, await data()]); return k; };
  const list = []; for (const x of sources) list.push({ at: await need(x, "batch/file", () => x.data.arrayBuffer()), name: x.name, meta: x.meta });
  const looks = []; for (const [k, l] of batch.looks) if (used.has(k)) looks.push({ at: await need(l, "batch/page", () => l.pic.arrayBuffer()), source: sources.findIndex((x) => k.startsWith(x.id + ":")), page: +k.split(":")[1], lines: l.lines, w: l.w, h: l.h });
  const items: Kept[] = [];
  for (const { source, work: w, ...i } of s.items) items.push({ ...i, state: i.state === "working" ? "waiting" : i.state, source: sources.indexOf(source), work: w && { at: await need(w.pack, "batch/work", () => ({ an: w.an, pack: w.pack })), id: w.id, settings: w.settings, edited: w.edited } });
  // the sizes of a reading change without the writing being read again: those few numbers go with the list, not with the outlines
  const sizes = s.items.map((i) => i.work && { plans: i.work.an.plans, target_width_in: i.work.an.target_width_in, model: { ppi: i.work.an.model.ppi, width_in: i.work.an.model.width_in, height_in: i.work.an.model.height_in } });
  await write("batch", [...puts, ["batch", { app: VERSION, name: s.name, title: batch.title(), count: items.length, changed: s.changed, common: s.common, split: s.split, sources: list, looks, items, sizes }]], hold);
  puts.forEach(([k]) => stored.add(k));
}
export async function takeBatch() {
  const [b] = await read<Many & { sizes: any[] }>("batch"), files = await read<ArrayBuffer>(...b.sources.map((s) => s.at)), pics = await read<ArrayBuffer>(...b.looks.map((l) => l.at)), works = await read<{ an: Work["an"]; pack: Uint8Array } | undefined>(...b.items.map((i) => i.work?.at ?? "-"));
  const sources: Source[] = [], looks = new Map<string, Look>(), had = (o: object, k: string) => { names.set(o, k); stored.add(k); };
  for (const [n, s] of b.sources.entries()) { const data = new Blob([files[n]]), pdf = new TextDecoder("latin1").decode(files[n].slice(0, 1024)).includes("%PDF"), x: Source = { id: newId(), name: s.name, data, pdf: pdf ? await openPdf(files[n]) : null, meta: s.meta }; had(x, s.at); sources.push(x); }
  for (const [n, l] of b.looks.entries()) { const pic = new Blob([pics[n]], { type: "image/jpeg" }), x: Look = { lines: l.lines, w: l.w, h: l.h, pic, url: URL.createObjectURL(pic) }; had(x, l.at); looks.set(`${sources[l.source].id}:${l.page}`, x); }
  const items = b.items.map((i, n): Item => {
    const source = sources[i.source], w = works[n], z = b.sizes[n]; if (i.work && w) had(w.pack, i.work.at);
    const work: Work | null = i.work && w ? { id: `${source.id}.${String(i.work.id).split(".")[1]}r${n}`, settings: i.work.settings, edited: i.work.edited, an: { ...w.an, plans: z.plans, target_width_in: z.target_width_in, model: { ...w.an.model, ...z.model } }, pack: w.pack } as Work : null;
    return { ...i, id: newId(), source, work, state: i.state === "ready" && !work ? "waiting" : i.state, old: !!work && b.app !== VERSION };
  });
  batch.load({ items, looks, common: b.common, split: b.split, name: b.name, changed: b.changed });
}
let was: unknown[] = [];
batch.listen(() => { const s = batch.snap, now = [s.items, s.common, s.split, s.name, s.changed]; if (!was.length && !s.items.length || now.every((x, i) => x === was[i])) return; was = now; soon("batch", writeBatch, s.running ? 4000 : 600); });

// ------------------------------------------------------------------ what there is from last time
export type Before = { one: string | null; batch: { title: string; count: number } | null };
export async function before(): Promise<Before> {
  try { const [o, b] = await read<any>("one", "batch"); return { one: o?.name ?? null, batch: b ? { title: b.title, count: b.count } : null }; } catch { return { one: null, batch: null }; }
}
