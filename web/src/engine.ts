/** The engines: one for the artwork on screen, and a few more that work through a batch.
 *  An engine only remembers the last few files. Whenever it misses something it says so, gets it again and carries on;
 *  that also brings everything back after an engine was stopped or ran out of memory. */
import type { Analysis, Meta, Settings } from "@/lib/types";
import type { Pdf } from "./pdf";

declare const HOST: string;                                        // text of host.js, put in by the build
type Reply = { id?: number; error?: string | null; json?: string; blob?: Uint8Array; missing?: string | null; fatal?: boolean; progress?: number; ready?: boolean; dead?: string };
type Answer = { value: any; blob: Uint8Array | null; missing?: string | null };
type Wait = { ok: (r: Answer) => void; no: (e: Error) => void };

/** An opened file, exactly as it was given. */
export type Source = { id: string; name: string; data: Blob; pdf: Pdf | null; meta: Meta | null };
export type Ask = { settings: Settings; edited?: unknown };
/** One reading of some text: how it was asked for, what came out, and its outlines packed for finishing. */
export type Work = Ask & { id: string; an: Analysis; pack: Uint8Array };

const FAILED = "The engine could not start in this browser. Open this file in a current Chrome, Edge, Firefox or Safari.";
const STUB = () => new TextEncoder().encode("%PDF").buffer as ArrayBuffer;
const hex = () => [...crypto.getRandomValues(new Uint8Array(8))].map((b) => b.toString(16).padStart(2, "0")).join("");
let parts: Record<string, Uint8Array> = {}, gather: Promise<void> | null = null, count = 0;
export const newId = hex;

export class Stopped extends Error {}

export class Engine {
  private waiting = new Map<number, Wait>();
  private watchers = new Set<(p: number, dead?: string) => void>();
  private send: ((m: any, t?: Transferable[]) => void) | null = null;
  private queue: [any, Transferable[]?][] = [];
  private worker: Worker | null = null;
  private next = 1; private share = 0; private dead = ""; private line: Promise<unknown> = Promise.resolve();
  private begun = false;

  onProgress(f: (p: number, dead?: string) => void) { this.watchers.add(f); f(this.share, this.dead || undefined); return () => { this.watchers.delete(f); }; }
  private tell(p: number) { this.share = p; this.watchers.forEach((f) => f(p, this.dead || undefined)); }
  get canStop() { return !!this.worker; }

  private receive = (m: Reply) => {
    if (m.progress != null) return this.tell(0.3 + 0.69 * m.progress);
    if (m.ready) return this.tell(1);
    if (m.dead) { this.dead = m.dead; console.error("Engine:", m.dead); this.tell(this.share); this.waiting.forEach((w) => w.no(new Error(FAILED))); this.waiting.clear(); return; }
    if (m.fatal && this.worker) return this.restart(m.error!);
    const w = this.waiting.get(m.id!); if (!w) return; this.waiting.delete(m.id!);
    if (m.error) w.no(new Error(m.error)); else w.ok({ value: m.json ? JSON.parse(m.json) : null, blob: m.blob ?? null, missing: m.missing });
  };

  /** Ends whatever this engine is doing and starts it anew; the page itself keeps all the person's work. */
  restart(message: string) {
    if (!this.worker) return;
    this.worker.terminate(); this.worker = null; this.send = null; this.tell(0.3);
    const open = [...this.waiting.values()]; this.waiting.clear();
    this.launch(); open.forEach((w) => w.no(new Stopped(message)));
  }
  /** Gives its memory back. It starts again by itself when it is needed. */
  rest() { if (!this.worker || this.waiting.size) return; this.worker.terminate(); this.worker = null; this.send = null; this.begun = false; this.share = 0; }

  async start() {
    if (this.begun) return; this.begun = true;
    try { await (gather ??= unpackParts((p) => this.tell(p))); await this.launch(); } catch (e) { this.receive({ dead: String((e as Error).message) }); }
  }
  private async launch() {
    const inPage = () => { const h = (0, eval)(`(${HOST})`)(this.receive); let line: Promise<any> = Promise.resolve(); return (m: any) => { line = line.then(() => new Promise((r) => setTimeout(r, 20))).then(() => h(m)); }; };
    let go: (m: any, t?: Transferable[]) => void;
    try {
      const url = URL.createObjectURL(new Blob([`const h=(${HOST})((m,t)=>self.postMessage(m,t||[]));self.onmessage=(e)=>h(e.data)`], { type: "text/javascript" })), w = new Worker(url);
      const alive = await new Promise<boolean>((r) => { w.onerror = (e) => { e.preventDefault?.(); r(false); }; w.onmessage = () => r(true); w.postMessage({ id: -1, name: "ping", ping: 1 }); setTimeout(() => r(false), 4000); });
      URL.revokeObjectURL(url);
      if (!alive) { w.terminate(); throw new Error("no worker"); }
      w.onmessage = (e) => { if (w === this.worker) this.receive(e.data); }; w.onerror = (e) => { e.preventDefault?.(); if (w === this.worker) this.receive({ dead: e.message || "stopped" }); };
      this.worker = w; go = (m, t) => w.postMessage(m, t ?? []);
    } catch { if (this !== front) throw new Error("no worker"); go = inPage(); }
    go({ files: parts });
    this.send = go; this.queue.splice(0).forEach(([m, t]) => go(m, t));
  }

  private raw(name: string, args: any, data?: ArrayBuffer): Promise<Answer> {
    this.start();
    return new Promise((ok, no) => {
      if (this.dead) return no(new Error(FAILED));
      const id = this.next++; this.waiting.set(id, { ok, no });
      const m = { id, name, args, data }, t = data ? [data] : [];
      if (this.send) this.send(m, t); else this.queue.push([m, t]);
    });
  }
  private async ask(s: Source, w: Work | null, name: string, args: any): Promise<Answer> {
    for (let n = 0; n < 6; n++) {
      const r = await this.raw(name, { id: w?.id ?? s.id, ...args });
      if (!r.missing) return r;
      if (r.missing === "file") s.meta = (await this.raw("open", { id: s.id, name: s.name, pages: s.pdf?.pages }, s.pdf ? STUB() : await s.data.arrayBuffer())).value;
      else if (r.missing === "page") { const page = args.page ?? args.settings?.page ?? 0, d = await s.pdf!.page(page); await this.raw("page", { ...d.args, id: s.id, page }, d.data); }
      else if (r.missing === "outlines") await this.raw("unpack", { id: w!.id, model: w!.an.model }, w!.pack.slice().buffer as ArrayBuffer);
      else await this.ask(s, w, "analyse", { settings: w!.settings, edited: w!.edited });
    }
    throw new Error("The engine could not keep this file in memory. Choose a smaller part of the page.");
  }
  /** One question at a time, so that what an engine was just given is still there when it is used. */
  private turn<T>(f: () => Promise<T>): Promise<T> { const r = this.line.then(f, f); this.line = r.catch(() => {}); return r; }

  file<T = any>(s: Source, name: string, args: object = {}) { return this.turn(() => this.ask(s, null, name, args) as Promise<{ value: T; blob: Uint8Array | null }>); }
  work<T = any>(s: Source, w: Work, name: string, args: object) { return this.turn(() => this.ask(s, w, name, { width_in: w.settings.width_in, ...args }) as Promise<{ value: T; blob: Uint8Array | null }>); }
  /** Outlines, letters and joins in one go. Every reading has a name of its own and stays valid. */
  async read(s: Source, a: Ask): Promise<Work> {
    const id = `${s.id}.${++count}`, r = await this.turn(() => this.ask(s, null, "analyse", { id, ...a }));
    return { ...a, id, an: r.value, pack: r.blob! };
  }
  async about(s: Source): Promise<Meta> { return s.meta ?? (s.meta = (await this.file<Meta>(s, "about")).value); }
}

const idle = () => new Promise((r) => setTimeout(r, 0));
async function bytes(el: HTMLElement): Promise<Uint8Array> {
  const t = el.textContent!.trim(), any = Uint8Array as any;
  let u: Uint8Array;
  if (any.fromBase64) u = any.fromBase64(t);
  else { const b = atob(t); u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); }
  el.textContent = "";
  return el.dataset.gz ? new Uint8Array(await new Response(new Blob([u as BlobPart]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer()) : u;
}
/** Reads the engine's parts out of this page. */
async function unpackParts(tell: (p: number) => void) {
  const els = [...document.querySelectorAll<HTMLElement>("script[data-part]")];
  for (const [i, el] of els.entries()) { parts[el.dataset.part!] = await bytes(el); tell((0.3 * (i + 1)) / els.length); await idle(); }
}

/** The engine for the artwork on screen. */
export const front = new Engine();
/** The engines for a batch: as many as this computer can run beside each other. */
const many = Math.max(1, Math.min(3, Math.floor((navigator.hardwareConcurrency || 2) / 2)));
export const pool = Array.from({ length: many }, () => new Engine());
