/** Many texts at once: what is in the batch, who works on what, and saving it all. */
import { make, openSource, outcome, readProject, resize, settingsFor, widthOf, isLine, type Format, type Saved } from "@/desk";
import { Engine, front, pool, Stopped, newId, type Source, type Work } from "@/engine";
import { EXT, kindOf, native, saveFile, sink, stem, type Given } from "@/files";
import { openPdf } from "@/pdf";
import { NOTHING, type Mine } from "./fit";
import type { Area, Settings } from "./types";
import { readZip, zipWriter } from "./zip";

declare const VERSION: string;
/** How wide, and which version. `wide` 0: as wide as the widest text of the batch. */
export type Choice = { version: string; mode: "percent" | "equal" | "exact"; percent: number; wide: number; written: number; needed: number };
export type Item = {
  id: string; source: Source; page: number; line: number; area: Area | null; name: string;
  state: "looking" | "waiting" | "working" | "ready" | "failed"; error?: string;
  own: Partial<Choice> | null;                                     // what differs from the settings of the batch
  settings: Settings | null; work: Work | null; old?: boolean;     // old: read by another version of the app
  mine: Mine; keep: boolean; targetH: number; edited: unknown;
};
export type Look = { lines: { area: Area; others: Area[] }[]; pic: Blob; url: string; w: number; h: number };
export type Snap = {
  items: Item[]; common: Choice; split: boolean; running: boolean; busy: string | null; name: string; at?: number; changed: boolean; left: number | null;
  out: { done: number; of: number } | null; gone: { items: Item[]; at: number[] } | null; problem: string | null; note: string | null;
};
export const COMMON: Choice = { version: "balanced", mode: "percent", percent: 25, wide: 0, written: 0, needed: 0 };
const EMPTY: Snap = { items: [], common: COMMON, split: true, running: false, busy: null, name: "", changed: false, left: null, out: null, gone: null, problem: null, note: null };
const two = (v: number) => Math.round(v * 100) / 100, near = (a: number, b: number) => Math.abs(a - b) < 1e-6;
export const touched = (i: Item) => !!i.edited || Object.values(i.mine).some((d) => Object.keys(d).length > 0);
/** Which texts the list shows. */
export type Only = "all" | "short" | "mine" | "failed";
export const pageOf = (i: Item) => `${i.source.id}:${i.page}`;
const pages = (s: Source) => s.pdf?.pages.length ?? s.meta?.pages.length ?? 1;
const pad = (n: number, of: number) => String(n).padStart(String(of).length, "0");
export const nameOf = (s: Source, page: number, line: number, of: number) => stem(s.name) + (pages(s) > 1 ? ` page ${pad(page + 1, pages(s))}` : "") + (line && of > 1 ? ` line ${pad(line, of)}` : "");

/** Free of clashes, whatever the case of the letters: "name", "name (2)", … */
export function unique(names: string[]): string[] {
  const used = new Set<string>();
  return names.map((n) => { let t = n, k = 2; while (used.has(t.toLowerCase())) t = `${n} (${k++})`; used.add(t.toLowerCase()); return t; });
}

export class Batch {
  snap: Snap = EMPTY;
  looks = new Map<string, Look>();
  private ears = new Set<() => void>();
  private slots: { e: Engine; on: boolean; last: string; item?: string }[] | null = null;
  private took: number[] = []; private stopping = false; private calm = 0;
  private seen = new WeakMap<Work, Map<string, { mine: Mine; keep: boolean; r: ReturnType<typeof outcome> }>>();

  listen = (f: () => void) => { this.ears.add(f); return () => { this.ears.delete(f); }; };
  get = () => this.snap;
  set(p: Partial<Snap>) { this.snap = { ...this.snap, ...p }; this.ears.forEach((f) => f()); }
  private patch(id: string, p: Partial<Item>) { this.set({ items: this.snap.items.map((i) => (i.id === id ? { ...i, ...p } : i)) }); }
  item(id: string) { return this.snap.items.find((i) => i.id === id); }

  // ------------------------------------------------------------------ sizes and results
  choice(i: Item): Choice { return { ...this.snap.common, ...i.own }; }
  private natural(i: Item) { return i.settings ? widthOf(i.source.meta!, i.page, i.settings.area) : 0; }
  widest() { return Math.max(0, ...this.snap.items.filter((i) => i.settings && i.state !== "failed").map((i) => { const c = this.choice(i); return c.mode === "exact" && c.written ? c.written : this.natural(i); })); }
  /** Written and needed width of one text, in inches. */
  size(i: Item, widest = this.widest()): [number, number] {
    const c = this.choice(i), n = this.natural(i);
    if (c.mode === "exact" && c.written > 0) return [c.written, Math.max(c.written, c.needed)];
    return [n, c.mode === "equal" ? two(Math.max(n, c.wide || widest)) : Math.round(n * (100 + Math.max(0, c.percent))) / 100];
  }
  /** What comes out for this text with its settings as they are now. */
  result(i: Item) {
    const w = i.work; if (!w) return null;
    const key = this.choice(i).version; let m = this.seen.get(w); if (!m) this.seen.set(w, (m = new Map()));
    const was = m.get(key); if (was && was.mine === i.mine && was.keep === i.keep) return was.r;
    const r = outcome(w, key, i.mine, i.keep); m.set(key, { mine: i.mine, keep: i.keep, r }); return r;
  }
  /** Whether it belongs to what the list shows now. `short`: it does not reach the width that was asked for. */
  passes(i: Item, only: Only) { if (only === "short") { const r = i.state === "ready" ? this.result(i) : null; return !!r && r.share < 0.985; } return only === "all" || (only === "mine" ? touched(i) || !!i.own : i.state === "failed"); }
  stale(i: Item, widest = this.widest()) { if (!i.work) return false; const [a, b] = this.size(i, widest), s = i.work.settings; return !near(a, s.width_in) || !near(b, s.target_width_in); }

  // ------------------------------------------------------------------ adding and changing
  async add(files: Given[]) {
    const bad: string[] = [];
    for (const [n, f] of files.entries()) {
      this.set({ busy: files.length > 1 ? `Opening ${n + 1} of ${files.length}…` : "Opening the file…" });
      try {
        const kind = await kindOf(f, f.name);
        if (kind === "batch") throw new Error("This is a saved batch. Open it on its own.");
        if (kind === "project") { this.join(await readProject(f)); continue; }
        const s = await openSource(f, f.name || "artwork"), of = s.pdf?.pages.length ?? 1;
        this.set({ items: [...this.snap.items, ...Array.from({ length: of }, (_, page) => this.fresh(s, page))], changed: true });
        this.start();
      } catch (e) { bad.push(`${f.name}: ${(e as Error).message}`); }
    }
    this.set({ busy: null, problem: bad.length ? bad.slice(0, 4).join(" ") + (bad.length > 4 ? ` And ${bad.length - 4} more.` : "") : this.snap.problem });
    this.start();
  }
  private fresh(source: Source, page: number): Item { return { id: newId(), source, page, line: 0, area: null, name: nameOf(source, page, 0, 1), state: "looking", own: null, settings: null, work: null, mine: NOTHING, keep: true, targetH: 0, edited: null }; }
  /** A single artwork that was saved before, with everything set in it. */
  join(p: Saved) {
    const s = p.settings, i: Item = { ...this.fresh(p.source, s.page), area: s.area, state: "waiting", own: { version: p.key, mode: "exact", written: s.width_in, needed: s.target_width_in }, settings: s, mine: p.mine, keep: p.keep, targetH: p.targetH, edited: p.edited };
    this.set({ items: [...this.snap.items, i], changed: true }); this.start();
  }
  /** For all texts, or only for those that were chosen. */
  choose(c: Partial<Choice>, ids: Set<string>) {
    if (!ids.size) this.set({ common: { ...this.snap.common, ...c }, changed: true });
    else this.set({ items: this.snap.items.map((i) => (ids.has(i.id) ? { ...i, own: { ...i.own, ...c } } : i)), changed: true });
    this.pump();
  }
  common(ids: Set<string>) { this.set({ items: this.snap.items.map((i) => (ids.has(i.id) ? { ...i, own: null } : i)), changed: true }); this.pump(); }
  setSplit(split: boolean) {
    const done = new Set<string>(), items = this.snap.items.flatMap((i) => {
      const k = pageOf(i), l = this.looks.get(k);
      if (i.state === "looking" || !l) return [i];
      if (done.has(k)) return []; done.add(k);
      return this.texts(i.source, i.page, l, split);
    });
    this.set({ split, items, changed: true }); this.start();
  }
  private texts(s: Source, page: number, l: Look, split: boolean): Item[] {
    const many = split && (l.lines.length > 1 || l.lines.length === 1 && !isLine(s.meta!.pages[page])), found: { area: Area | null; others?: Area[] }[] = many ? l.lines : [{ area: null }];
    return found.map(({ area, others }, n) => ({ ...this.fresh(s, page), area, line: many ? n + 1 : 0, name: nameOf(s, page, many ? n + 1 : 0, found.length), state: "waiting" as const, settings: { ...settingsFor(s.meta!, page, area), others } }));
  }
  remove(ids: Set<string>) {
    const gone = { items: this.snap.items.filter((i) => ids.has(i.id)), at: this.snap.items.flatMap((i, n) => (ids.has(i.id) ? [n] : [])) };
    this.set({ items: this.snap.items.filter((i) => !ids.has(i.id)), gone, changed: true }); this.pump();
  }
  bringBack() { const g = this.snap.gone; if (!g) return; const items = [...this.snap.items]; g.items.forEach((i, n) => items.splice(Math.min(g.at[n], items.length), 0, i.state === "working" ? { ...i, state: "waiting" } : i)); this.set({ items, gone: null, changed: true }); this.start(); }
  clear() { this.pause(true); const all = new Set(this.snap.items.map((i) => i.source)); this.looks.forEach((l) => URL.revokeObjectURL(l.url)); this.looks.clear(); this.set({ ...EMPTY, common: this.snap.common, split: this.snap.split }); setTimeout(() => all.forEach((s) => s.pdf?.close()), 2000); }
  /** What was changed while one text was open on its own. */
  store(id: string, c: { settings: Settings; work: Work; key: string; mine: Mine; keep: boolean; targetH: number; edited: unknown }) {
    const i = this.item(id); if (!i || i.work === c.work && i.mine === c.mine && i.keep === c.keep && i.targetH === c.targetH && this.choice(i).version === c.key) return;
    const s = c.settings, base = this.size(i), own: Partial<Choice> = { ...i.own };
    if (c.key !== this.choice(i).version) own.version = c.key;
    if (own.version === this.snap.common.version) delete own.version;
    const moved = JSON.stringify(s.area) !== JSON.stringify(i.settings?.area) || s.page !== i.page;
    if (!moved && (!near(s.width_in, base[0]) || !near(s.target_width_in, base[1]))) Object.assign(own, { mode: "exact", written: s.width_in, needed: s.target_width_in });
    this.patch(id, { ...c, page: s.page, area: s.area, state: "ready", error: undefined, old: false, own: Object.keys(own).length ? own : null }); this.set({ changed: true }); this.pump();
  }
  retry(ids?: Set<string>) { this.set({ items: this.snap.items.map((i) => (i.state === "failed" && (!ids || ids.has(i.id)) ? { ...i, state: i.settings ? "waiting" : "looking", error: undefined } : i)) }); this.start(); }

  // ------------------------------------------------------------------ working through it
  start() { this.stopping = false; if (this.snap.items.some((i) => i.state === "waiting" || i.state === "looking")) this.set({ running: true }); this.pump(); }
  /** Lets each engine finish its text, or stops them at once. */
  pause(now = false) { this.stopping = true; this.set({ running: false, left: null }); if (now) this.slots?.forEach((s) => s.on && s.e.restart("Stopped.")); }
  private ready() {
    if (!this.slots) { if (!front.canStop) return null; this.slots = pool.map((e) => ({ e, on: false, last: "" })); }
    return this.slots;
  }
  get engines() { return this.slots?.map((s) => s.e) ?? [front]; }
  private pump = () => {
    clearTimeout(this.calm);
    const slots = this.ready();
    if (!slots) { front.start(); const off = front.onProgress((p, dead) => { if (p >= 1 || dead) setTimeout(() => { off(); if (!front.canStop) this.slots = [{ e: front, on: false, last: "" }]; this.pump(); }); }); return; }
    for (const s of slots) if (!s.on) {
      const job = this.next(s); if (!job) continue;
      s.on = true; job().finally(() => { s.on = false; s.item = undefined; this.pump(); });
    }
    const open = this.snap.items.filter((i) => i.state === "waiting" || i.state === "looking" || i.state === "working").length;
    if (!open && this.snap.running) this.set({ running: false, left: null });
    if (slots.every((s) => !s.on)) this.calm = window.setTimeout(() => { if (slots.every((s) => !s.on) && slots[0].e !== front) slots.forEach((s) => s.e.rest()); }, 90000);
  };
  private next(s: { e: Engine; last: string; item?: string }): (() => Promise<void>) | null {
    const q = this.snap.items, held = new Set(this.slots!.filter((x) => x !== s && x.on).map((x) => x.item)), run = this.snap.running && !this.stopping;
    const look = run && q.find((i) => i.state === "looking" && !held.has(i.id));
    if (look) { s.item = look.id; s.last = pageOf(look); return () => this.look(s.e, look); }
    const wide = this.widest(), fit = q.find((i) => i.state === "ready" && !held.has(i.id) && this.stale(i, wide));
    if (fit) { s.item = fit.id; return () => this.fit(s.e, fit); }
    if (!run) return null;
    // stay on the same page while there is something left of it: it is already in this engine's memory
    const busy = new Set(this.slots!.filter((x) => x !== s && x.on).map((x) => x.last)), open = q.filter((i) => i.state === "waiting");
    const i = open.find((i) => pageOf(i) === s.last) ?? open.find((i) => !busy.has(pageOf(i))) ?? open[0];
    if (!i) return null;
    s.item = i.id; s.last = pageOf(i); this.patch(i.id, { state: "working" });
    return () => this.read(s.e, i);
  }
  private async look(e: Engine, i: Item) {
    try {
      await e.about(i.source);
      const r = await e.file<Look["lines"]>(i.source, "lines", { page: i.page }), pic = new Blob([r.blob as BlobPart], { type: "image/jpeg" }), b = await createImageBitmap(pic);
      const l: Look = { lines: r.value, pic, url: URL.createObjectURL(pic), w: b.width, h: b.height }; b.close(); this.looks.set(pageOf(i), l);
      this.set({ items: this.snap.items.flatMap((x) => (x.id === i.id ? this.texts(i.source, i.page, l, this.snap.split) : [x])), changed: true });
    } catch (x) { if (x instanceof Stopped && this.stopping) return; this.patch(i.id, { state: "failed", error: (x as Error).message }); }
  }
  private async read(e: Engine, i: Item) {
    const t = Date.now();
    try {
      const [width_in, target_width_in] = this.size(i), settings = { ...i.settings!, width_in, target_width_in }, work = await e.read(i.source, { settings, edited: i.edited ?? undefined });
      if (this.item(i.id)?.state !== "working") return;            // removed, or opened and read on its own meanwhile
      this.patch(i.id, { state: "ready", work, settings, error: undefined, old: false });
      this.took = [...this.took.slice(-19), Date.now() - t];
      const open = this.snap.items.filter((x) => x.state === "waiting" || x.state === "working").length;
      this.set({ changed: true, left: this.snap.running ? (open * this.took.reduce((a, b) => a + b, 0)) / this.took.length / this.slots!.length : null });
    } catch (x) { this.patch(i.id, x instanceof Stopped && this.stopping ? { state: "waiting" } : { state: "failed", error: (x as Error).message }); }
  }
  private async fit(e: Engine, i: Item) {
    try { const [a, b] = this.size(i), work = await resize(e, i.source, i.work!, a, b); if (this.item(i.id)?.work === i.work) this.patch(i.id, { work, settings: work.settings }); }
    catch (x) { if (!(x instanceof Stopped && this.stopping)) this.patch(i.id, { state: "failed", error: (x as Error).message }); }
  }

  // ------------------------------------------------------------------ finished files
  /** Every finished text as a file of its own: in a folder, or all in one ZIP. */
  async exportAll(f: Format, how: "folder" | "zip", ids: Set<string>): Promise<string | null> {
    const list = this.snap.items.filter((i) => i.state === "ready" && (!ids.size || ids.has(i.id))), names = unique(list.map((i) => i.name));
    if (!list.length) throw new Error("There is nothing finished yet.");
    const folder = how === "folder" ? await native!.postMessage({ type: "folder" }) : null, out = how === "zip" ? await sink(`${this.title()}.zip`) : null;
    if (!folder && !out) return null;
    const zip = out && zipWriter(out.write), bad: string[] = [];
    let n = 0, done = 0, order: Promise<unknown> = Promise.resolve(); this.stopping = false; let halt = false; this.halt = () => { halt = true; };
    this.set({ out: { done: 0, of: list.length } });
    try {
      await Promise.all(this.engines.map(async (e) => {
        while (n < list.length && !halt) {
          const k = n++; let i = list[k];
          try {
            if (this.stale(i)) { const [a, b] = this.size(i); i = { ...i, work: await resize(e, i.source, i.work!, a, b) }; }
            const data = await make(e, i.source, i.work!, this.result(i)!.state, i.targetH, f), name = `${names[k]}.${EXT[f.format]}`;
            await (order = order.catch(() => {}).then(async () => {
              if (halt) return;
              if (zip) await zip.add(name, data, f.format === "svg");
              else if (!(await saveFile(data, name, { folder: folder.folder }))) throw new Error("it could not be written");
            }));
          } catch (x) { if (out && /4 GB|written/.test((x as Error).message)) { halt = true; throw x; } bad.push(`${names[k]} (${(x as Error).message.replace(/\.$/, "")})`); }
          this.set({ out: { done: ++done, of: list.length } });
        }
      }));
      if (halt) { await out?.end(false); return "Stopped. " + (folder ? "The files that were finished are in the folder." : "Nothing was saved."); }
      if (zip) { await zip.end(); if (!(await out!.end(true))) return null; }
      const ok = list.length - bad.length, where = folder ? `in “${folder.name}”` : native ? `in “${out!.name}”` : "in one ZIP file in your downloads";
      if (folder) native!.postMessage({ type: "show", at: folder.folder });
      if (bad.length) throw new Error(`${ok} of ${list.length} files are ${where}. Not exported: ${bad.slice(0, 3).join(", ")}${bad.length > 3 ? ` and ${bad.length - 3} more` : ""}.`);
      return `${ok} ${ok === 1 ? "file is" : "files are"} ${where}.`;
    } catch (x) { if (halt) await out?.end(false); throw x; } finally { this.set({ out: null }); this.pump(); }
  }
  halt = () => {};
  title() { const s = new Set(this.snap.items.map((i) => i.source.name)); return this.snap.name || (s.size === 1 ? stem([...s][0]) : "Kashida batch"); }

  // ------------------------------------------------------------------ the whole batch in one file
  async save(as = false): Promise<boolean> {
    if (!this.snap.items.length) return true;
    const s = this.snap, out = await sink(`${this.title()}.kashida`, as || !s.at ? {} : { at: s.at }); if (!out) return false;
    this.set({ busy: "Saving the batch…" });
    try {
      const zip = zipWriter(out.write), sources = [...new Set(s.items.map((i) => i.source))], used = new Set(s.items.map(pageOf));
      const items = s.items.map(({ source, work, error, ...i }, n) => ({ ...i, state: i.state === "working" ? "waiting" : i.state, error: i.state === "failed" ? error : undefined, source: sources.indexOf(source), work: work ? { n, id: work.id, settings: work.settings, edited: work.edited } : null }));
      const looks = [...this.looks].filter(([k]) => used.has(k)).map(([k, l], n) => ({ source: sources.findIndex((x) => k.startsWith(x.id)), page: +k.split(":")[1], lines: l.lines, w: l.w, h: l.h, pic: `pages/${n}.jpg`, l }));
      await zip.add("batch.json", JSON.stringify({ kashida: 3, app: VERSION, common: s.common, split: s.split, sources: sources.map((x, n) => ({ name: x.name, meta: x.meta, file: `originals/${n + 1}/${x.name}` })), looks: looks.map(({ l, ...x }) => x), items }), true);
      for (const [n, x] of sources.entries()) await zip.add(`originals/${n + 1}/${x.name}`, x.data);
      for (const x of looks) await zip.add(x.pic, x.l.pic);
      for (const [n, i] of s.items.entries()) if (i.work) { await zip.add(`work/${n}.json`, JSON.stringify(i.work.an), true); await zip.add(`work/${n}.bin`, i.work.pack); }
      await zip.end();
      if (!(await out.end(true))) return false;
      const same = this.snap.items === s.items && this.snap.common === s.common;
      this.set({ at: out.at, name: stem(out.name), changed: !same, note: "Batch saved. Open it here again to carry on." });
      return true;
    } catch (e) { await out.end(false).catch(() => {}); throw e; } finally { this.set({ busy: null }); }
  }
  async open(f: Given) {
    this.set({ busy: "Opening the batch…" });
    try {
      const z = await readZip(f), b = await z.json("batch.json"), BAD = "This batch is damaged and cannot be opened.";
      if (b.kashida !== 3) throw new Error(b.kashida > 3 ? "This batch was saved by a newer version of Kashida. Update the app to open it." : BAD);
      const sources: Source[] = [];
      for (const s of b.sources) { const data = await z.blob(s.file); sources.push({ id: newId(), name: String(s.name), data, pdf: (await kindOf(data, s.name)) === "pdf" ? await openPdf(await data.arrayBuffer()) : null, meta: s.meta }); }
      const looks = new Map<string, Look>();
      for (const l of b.looks) { const pic = new Blob([await z.blob(l.pic)], { type: "image/jpeg" }); looks.set(`${sources[l.source].id}:${l.page}`, { lines: l.lines, w: l.w, h: l.h, pic, url: URL.createObjectURL(pic) }); }
      const items: Item[] = [];
      for (const i of b.items) {
        const source = sources[i.source]; if (!source) throw new Error(BAD);
        const work: Work | null = i.work && { id: `${source.id}.${String(i.work.id).split(".")[1]}r${i.work.n}`, settings: i.work.settings, edited: i.work.edited, an: await z.json(`work/${i.work.n}.json`), pack: await z.bytes(`work/${i.work.n}.bin`) };
        items.push({ ...i, id: newId(), source, work, old: !!work && b.app !== VERSION });
      }
      this.load({ items, looks, common: b.common, split: b.split ?? true, name: stem(f.name), at: f.at, changed: false });
    } finally { this.set({ busy: null }); }
  }
  /** Takes the place of what was open, and waits to be told before it reads on. */
  load({ looks, ...b }: { items: Item[]; looks: Map<string, Look>; common: Partial<Choice>; split: boolean; name: string; at?: number; changed: boolean }) {
    this.clear(); this.looks = looks; this.set({ ...b, common: { ...COMMON, ...b.common }, busy: null });
    const open = b.items.filter((i) => i.state === "waiting" || i.state === "looking").length; if (open) this.set({ note: `${open} ${open === 1 ? "text is" : "texts are"} still waiting. Press “Process all” to go on.` });
    this.stopping = true; this.pump();
  }
}
export const batch = new Batch();
