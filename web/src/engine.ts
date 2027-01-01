/** The engine, started once. Calls made before it is ready simply wait. */
declare const HOST: string;                                        // text of host.js, put in by the build
type Reply = { id?: number; error?: string | null; json?: string; blob?: Uint8Array; fatal?: boolean; progress?: number; ready?: boolean; dead?: string };
type Wait = { ok: (r: { value: any; blob: Uint8Array | null }) => void; no: (e: Error) => void };

const waiting = new Map<number, Wait>();
const watchers = new Set<(p: number, dead?: string) => void>();
let send: ((m: any, t?: Transferable[]) => void) | null = null, next = 1, share = 0, dead = "";
const queue: [any, Transferable[]?][] = [];
let worker: Worker | null = null, parts: Record<string, Uint8Array> = {}, lost = false, rebuild: (() => Promise<void>) | null = null;
const alias = new Map<string, string>();
/** What to do when the engine was started again and has forgotten the open file. */
export const onLost = (f: () => Promise<void>) => { rebuild = f; };
export const rename = (was: string, now: string) => { alias.set(was, now); };
export const canStop = () => !!worker;
/** Ends whatever the engine is doing and starts it anew; the page itself keeps all the person's work. */
export function restart(message: string) {
  if (!worker) return;
  worker.terminate(); worker = null; send = null; lost = true; tell(0.3);
  const open = [...waiting.values()]; waiting.clear();
  launch(); open.forEach((w) => w.no(new Error(message)));
}

export const onProgress = (f: (p: number, dead?: string) => void) => { watchers.add(f); f(share, dead || undefined); return () => { watchers.delete(f); }; };
const tell = (p: number) => { share = p; watchers.forEach((f) => f(p, dead || undefined)); };

function receive(m: Reply) {
  if (m.progress != null) return tell(0.3 + 0.69 * m.progress);
  if (m.ready) return tell(1);
  if (m.dead) { dead = m.dead; console.error("Engine:", m.dead); tell(share); waiting.forEach((w) => w.no(new Error("The engine could not start in this browser. Open this file in a current Chrome, Edge, Firefox or Safari."))); waiting.clear(); return; }
  if (m.fatal && worker) return restart(m.error!);
  const w = waiting.get(m.id!); if (!w) return; waiting.delete(m.id!);
  m.error ? w.no(new Error(m.error)) : w.ok({ value: m.json ? JSON.parse(m.json) : null, blob: m.blob ?? null });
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

/** Reads the engine's parts out of this page and starts it in a worker, or in the page itself. */
export async function start() {
  try {
    const els = [...document.querySelectorAll<HTMLElement>("script[data-part]")];
    for (const [i, el] of els.entries()) { parts[el.dataset.part!] = await bytes(el); tell((0.3 * (i + 1)) / els.length); await idle(); }
    await launch();
  } catch (e) { receive({ dead: String((e as Error).message) }); }
}
async function launch() {
  const inPage = () => { const h = (0, eval)(`(${HOST})`)(receive); let line: Promise<any> = Promise.resolve(); return (m: any) => { line = line.then(() => new Promise((r) => setTimeout(r, 20))).then(() => h(m)); }; };
  let go: (m: any, t?: Transferable[]) => void;
  try {
    const w = new Worker(URL.createObjectURL(new Blob([`const h=(${HOST})((m,t)=>self.postMessage(m,t||[]));self.onmessage=(e)=>h(e.data)`], { type: "text/javascript" })));
    const alive = await new Promise<boolean>((r) => { w.onerror = (e) => { e.preventDefault?.(); r(false); }; w.onmessage = () => r(true); w.postMessage({ id: -1, name: "ping", ping: 1 }); setTimeout(() => r(false), 4000); });
    if (!alive) { w.terminate(); throw new Error("no worker"); }
    w.onmessage = (e) => { if (w === worker) receive(e.data); }; w.onerror = (e) => { e.preventDefault?.(); if (w === worker) receive({ dead: e.message || "stopped" }); };
    worker = w; go = (m, t) => w.postMessage(m, t ?? []);
  } catch { go = inPage(); }
  go({ files: parts }); if (!worker) parts = {};                    // with a worker they are kept, to be able to start it again
  send = go; queue.splice(0).forEach(([m, t]) => go(m, t));
}

export async function call<T = any>(name: string, args: any, data?: ArrayBuffer): Promise<{ value: T; blob: Uint8Array | null }> {
  if (lost && name !== "page") { lost = false; if (name !== "open" && rebuild) try { await rebuild(); } catch (e) { lost = true; throw e; } }
  if (args?.id && alias.has(args.id)) args = { ...args, id: alias.get(args.id) };
  return new Promise((ok, no) => {
    if (dead) return no(new Error("The engine could not start in this browser. Open this file in a current Chrome, Edge, Firefox or Safari."));
    const id = next++; waiting.set(id, { ok, no });
    const m = { id, name, args, data }, t = data ? [data] : [];
    send ? send(m, t) : queue.push([m, t]);
  });
}
