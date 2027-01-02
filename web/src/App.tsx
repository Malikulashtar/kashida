import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { batch, COMMON, type Item, type Only } from "@/lib/batch";
import { before, flush, takeBatch, takeOne, type Before } from "@/lib/keep";
import { Menu, type Entry } from "./Bar";
import BatchView, { BatchToast, Texts } from "./BatchView";
import Editor, { type Handle, type Status } from "./Editor";
import { front } from "./engine";
import { dropped, fetched, kindOf, native, stem, type Given } from "./files";
import Home, { KINDS, type Start } from "./Home";
import Keys from "./Keys";

type Screen = "home" | "single" | "batch" | "inspect";
const NONE: Status = { has: false, open: false, dirty: false, busy: false, undo: false, redo: false, name: "", label: null };
const DEAD = "The engine could not start in this browser. Open this file in a current Chrome, Edge, Firefox or Safari.";

export default function App() {
  const [want, setScreen] = useState<Screen>("home"), [one, setOne] = useState(NONE), [part, setPart] = useState(NONE), [problem, setProblem] = useState<string | null>(null), [load, setLoad] = useState(0), [opening, setOpening] = useState<string | null>(null);
  const [open, setOpen] = useState<{ item: Item; rev: number } | null>(null), [keys, setKeys] = useState(false), [exporting, setExporting] = useState(false), [only, setOnly] = useState<Only>("all");
  const [files, setFiles] = useState<Given[]>([]), [start, setStart] = useState<Start>({ percent: 25, how: "one" }), [last, setLast] = useState<Before>({ one: null, batch: null });
  const b = useSyncExternalStore(batch.listen, batch.get), single = useRef<Handle>(null), inspect = useRef<Handle>(null), more = useRef<HTMLInputElement>(null), other = useRef<HTMLInputElement>(null), some = b.items.length > 0;
  /** Where there is nothing to show, the start is shown. */
  const screen: Screen = want === "single" && !one.open || (want === "batch" || want === "inspect") && !some ? "home" : want;
  useEffect(() => front.onProgress((p, dead) => { setLoad(p); if (dead) setProblem(DEAD); }), []);
  useEffect(() => { before().then(setLast); }, []);
  useEffect(() => { if (!problem || problem === DEAD) return; const t = setTimeout(() => setProblem(null), 12000); return () => clearTimeout(t); }, [problem]);

  // ------------------------------------------------------------------ getting around
  const go = useCallback((s: Screen) => { setProblem(null); setScreen(s); if (s !== "inspect") setOpen(null); }, []);
  const look = useCallback((id: string) => { const item = batch.item(id); if (!item || item.state === "looking") return; setOpen((o) => ({ item, rev: (o?.rev ?? 0) + 1 })); setScreen("inspect"); }, []);
  const at = open ? b.items.findIndex((i) => i.id === open.item.id) : -1;
  /** The next one of those the list shows. */
  const beside = (d: number) => { if (at >= 0) for (let n = at + d; n >= 0 && n < b.items.length; n += d) if (b.items[n].state !== "looking" && batch.passes(b.items[n], only)) return b.items[n].id; return null; };
  const step = (d: number) => { const id = beside(d); if (id) look(id); };
  useEffect(() => { if (want === "inspect" && at < 0) go("batch"); }, [want, at, go]);

  // ------------------------------------------------------------------ opening
  const openOne = async (f: Given, percent = start.percent) => {
    if (one.dirty && !confirm(`Open another file? Changes you have not saved in “${one.name}” will be lost.`)) return false;
    setProblem(null); setOpening(f.name);
    const bad = await single.current!.open(f, percent); setOpening(null);
    if (bad) setProblem(bad); else { setOpen(null); setScreen("single"); }
    return !bad;
  };
  const mayLeave = () => !(b.changed && some) || confirm("Open another batch? Changes you have not saved in this one will be lost.");
  const openBatch = async (f: Given) => { if (mayLeave()) try { await batch.open(f); setOnly("all"); go("batch"); } catch (e) { setProblem((e as Error).message); } };
  /** Files that are to be worked on at once: one on its own, several as a batch, or as more of the batch that is open. */
  const take = async (list: Given[]) => {
    if (!list.length || opening || b.busy) return;
    if (list.length === 1) {
      if (await kindOf(list[0], list[0].name) === "batch") return openBatch(list[0]);
      if (screen !== "batch" && screen !== "inspect") { await openOne(list[0]); return; }
    }
    setOpen(null); setOnly("all"); setScreen("batch"); await batch.add(list);
  };
  /** On the start, files wait until the questions there are answered. Saved work opens at once. */
  const collect = async (list: Given[]) => {
    if (opening || b.busy) return; setProblem(null);
    if (list.length === 1 && !files.length && ["batch", "project"].includes(await kindOf(list[0], list[0].name))) return take(list);
    setFiles((was) => [...was, ...list.filter((f) => !was.some((g) => g.name === f.name && g.size === f.size && g.lastModified === f.lastModified))]);
  };
  const begin = async () => {
    if (files.length === 1 && start.how === "one") { if (await openOne(files[0])) setFiles([]); return; }
    if (!mayLeave()) return;
    batch.clear(); batch.set({ common: { ...COMMON, percent: start.percent }, split: true }); setOnly("all"); setOpen(null); setScreen("batch");
    await batch.add(files); if (batch.snap.items.length) setFiles([]);
  };
  const resumeOne = async () => { setProblem(null); setOpening(last.one); try { const o = await takeOne(), bad = await single.current!.resume(o.saved, o.dirty); if (bad) setProblem(bad); else setScreen("single"); } catch { setProblem("What you had open could not be brought back. Open it from its file instead."); } setOpening(null); };
  const resumeBatch = async () => { setProblem(null); batch.set({ busy: "Opening your batch…" }); try { await takeBatch(); go("batch"); } catch { setProblem("The batch you had open could not be brought back. Open it from its file instead."); } batch.set({ busy: null }); };
  useEffect(() => {
    const over = (e: DragEvent) => e.preventDefault(), drop = (e: DragEvent) => { e.preventDefault(); if (e.dataTransfer) dropped(e.dataTransfer).then(screen === "home" ? collect : take).catch((x) => setProblem((x as Error).message)); };
    window.addEventListener("dragover", over); window.addEventListener("drop", drop); return () => { window.removeEventListener("dragover", over); window.removeEventListener("drop", drop); };
  });

  // ------------------------------------------------------------------ menus and keys
  const st = screen === "single" ? one : screen === "inspect" ? part : NONE, inBatch = screen === "batch" || screen === "inspect", ready = b.items.some((i) => i.state === "ready");
  const dirty = one.dirty || b.changed && some;
  const can = ["keys", ...(screen !== "home" ? ["home"] : []), ...(screen !== "single" && one.open ? ["single"] : []), ...(screen !== "batch" && some ? ["batch"] : []),
    ...(st.has && !st.busy ? ["export", "copy", "in", "out", "fit", ...(st.undo ? ["undo"] : []), ...(st.redo ? ["redo"] : [])] : []), ...(screen === "single" && st.has && !st.busy || inBatch && some && !b.busy ? ["save", "saveas"] : []),
    ...(screen === "inspect" && st.has && !st.busy ? ["saveone"] : []), ...(screen === "batch" && ready && !b.out ? ["export"] : []), ...(b.gone && (screen === "batch" || screen === "home") ? ["undo"] : []), ...(screen === "inspect" && beside(-1) ? ["prev"] : []), ...(screen === "inspect" && beside(1) ? ["next"] : [])];
  const saveBatch = (as = false) => batch.save(as).catch((e) => { setProblem((e as Error).message); return false; });
  const run = (what: string) => {
    // The editor is asked for when the command comes, never earlier: it changes without this part being drawn again, and an old one would save old work.
    const editor = (screen === "single" ? single : screen === "inspect" ? inspect : null)?.current;
    if (editor && (["export", "copy", "in", "out", "fit", "undo", "redo", "saveone", "recrop"].includes(what) || screen === "single" && (what === "save" || what === "saveas"))) return editor.run(what);
    if (!can.includes(what)) return;
    if (what === "keys") setKeys(true); else if (what === "home" || what === "single" || what === "batch") go(what); else if (what === "next") step(1); else if (what === "prev") step(-1);
    else if (inBatch && (what === "save" || what === "saveas")) saveBatch(what === "saveas"); else if (what === "undo") batch.bringBack(); else if (screen === "batch" && what === "export") setExporting(true);
  };
  const saveAll = async () => { if (one.dirty) { go("single"); if (!(await single.current!.save())) return false; } if (batch.snap.changed && batch.snap.items.length) { go("batch"); if (!(await saveBatch())) return false; } await new Promise((r) => setTimeout(r, 50)); await flush(); return true; };
  (window as any).kashida = { run, saveAll, flush, batch, take: async (list: { name: string; url: string; at: number }[]) => { try { await take(await fetched(list)); } catch (e) { setProblem((e as Error).message); } } };
  const said = JSON.stringify({ dirty, title: screen === "single" ? one.name : inBatch ? batch.title() : "", at: screen === "single" ? one.at : inBatch ? b.at : undefined, can });
  useEffect(() => { native?.postMessage({ type: "state", ...JSON.parse(said) }); }, [said]);
  useEffect(() => { if (!dirty || native) return; const ask = (e: BeforeUnloadEvent) => e.preventDefault(); window.addEventListener("beforeunload", ask); return () => window.removeEventListener("beforeunload", ask); }, [dirty]);
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("textarea,select,input:not([type=range]):not([type=checkbox])") || document.querySelector("dialog[open]")) return;
      const cmd = e.metaKey || e.ctrlKey, z = e.key.toLowerCase(), press = (w: string) => { e.preventDefault(); run(w); };
      if (cmd && z === "z") return press(e.shiftKey ? "redo" : "undo"); if (cmd && z === "y") return press("redo"); if (cmd && z === "s") return press(e.shiftKey ? "saveas" : "save"); if (cmd && z === "e") return press("export");
      if (cmd && e.shiftKey && z === "c") return press("copy"); if (cmd && z === "/") return press("keys"); if (cmd && e.shiftKey && "012".includes(e.code.slice(-1)) && e.code.startsWith("Digit")) return press(["home", "single", "batch"][+e.code.slice(-1)]);
      if (screen !== "inspect") return;
      if (cmd && e.key === "ArrowLeft" || e.key === "PageDown") return press("next"); if (cmd && e.key === "ArrowRight" || e.key === "PageUp") return press("prev");
      if (e.key === "Escape" && !inspect.current?.picked() && !st.busy && !document.querySelector(".drop-down")) { e.preventDefault(); go("batch"); }
    };
    window.addEventListener("keydown", on, true); return () => window.removeEventListener("keydown", on, true);
  });

  // ------------------------------------------------------------------ screens
  const item = at >= 0 ? b.items[at] : null, from = useMemo(() => open && { source: open.item.source, settings: withSize(open.item), key: batch.choice(open.item).version, mine: open.item.mine, keep: open.item.keep, targetH: open.item.targetH, edited: open.item.edited, work: open.item.work, old: open.item.old }, [open]);
  const does = (text: string, what: string): Entry => ({ text, run: () => run(what), off: !can.includes(what) }), always: Entry[] = [null, { text: "Open…", run: () => other.current!.click() }, { text: "Start something new…", run: () => go("home") }];
  const menu = inBatch ? <Menu label="Batch" title={batch.title()} items={[{ text: "Add files…", run: () => more.current!.click(), off: !!b.busy }, ...(screen === "inspect" ? [does("All texts", "batch"), does("Save this text on its own…", "saveone")] : []), does("Save batch as…", "saveas"), ...always, ...(one.open ? [does(`Go to “${stem(one.name)}”`, "single")] : [])]} />
    : <Menu label="Artwork" title={one.name} items={[{ text: "Choose other text…", run: () => run("recrop"), off: !one.has || one.busy }, does("Save as…", "saveas"), ...always, ...(some ? [does(`Go to the batch (${b.items.length})`, "batch")] : [])]} />;
  const back = [...(one.open ? [{ text: `Back to “${stem(one.name)}”`, run: () => go("single") }] : last.one ? [{ text: `Continue with “${stem(last.one)}”`, run: resumeOne }] : []),
    ...(some ? [{ text: `Back to the batch (${b.items.length})`, run: () => go("batch") }] : last.batch ? [{ text: `Continue the batch “${last.batch.title}” (${last.batch.count})`, run: resumeBatch }] : [])];
  const took = (e: React.ChangeEvent<HTMLInputElement>, f: (l: Given[]) => unknown) => { const l = [...(e.target.files ?? [])]; if (l.length) f(l); e.target.value = ""; };
  return <>
    <input id="more" ref={more} className="sr" tabIndex={-1} aria-hidden type="file" multiple accept={KINDS} onChange={(e) => took(e, async (l) => { setOpen(null); setOnly("all"); setScreen("batch"); await batch.add(l); })} />
    <input id="open" ref={other} className="sr" tabIndex={-1} aria-hidden type="file" multiple accept={KINDS} onChange={(e) => took(e, take)} />
    {screen === "home" && <Home busy={opening ? one.label ?? "Opening…" : b.busy} error={problem} load={load} files={files} setFiles={setFiles} start={start} setStart={setStart} onGo={begin} onFiles={collect} onSample={(f) => openOne(f, 25)} onKeys={() => setKeys(true)} back={back} />}
    <Editor ref={single} shown={screen === "single"} onHome={() => go("home")} menu={menu} onStatus={setOne} />
    {screen === "batch" && <BatchView onHome={() => go("home")} menu={menu} snap={b} only={only} setOnly={setOnly} onOpen={look} onSave={saveBatch} exporting={exporting} setExporting={setExporting} />}
    {screen === "inspect" && open && item && from && <Editor key={`${open.item.id}-${open.rev}`} ref={inspect} shown from={from} title={item.name} onHome={() => go("home")} menu={menu} onStatus={setPart} onChange={(c) => batch.store(open.item.id, c)} onSaveAll={() => saveBatch()}
      texts={{ count: `${at + 1} of ${b.items.length}`, list: <Texts b={b} now={item.id} only={only} setOnly={setOnly} onOpen={look} /> }}
      turn={<div className="turn"><button className="btn" title="Page Up" disabled={!beside(-1)} onClick={() => step(-1)}>Previous</button><button className="btn" title="Page Down" disabled={!beside(1)} onClick={() => step(1)}>Next</button><button className="btn" title="Esc" onClick={() => go("batch")}>All texts</button></div>}
      extra={item.own && <button className="link" title="Width and version as for the rest of the batch. Your own Kashidas stay." disabled={part.busy} onClick={() => { batch.common(new Set([item.id])); setTimeout(() => look(item.id), 0); }}>Use batch settings</button>} />}
    {problem && screen !== "home" ? <div role="alert" className="toast">{problem}<button className="link" onClick={() => setProblem(null)}>Close</button></div> : screen !== "single" && <BatchToast b={b} />}
    <Keys open={keys} onClose={() => setKeys(false)} />
  </>;
}
/** The text with the sizes that hold for it now, whether they come from the batch or are its own. */
function withSize(i: Item) { const [width_in, target_width_in] = batch.size(i); return { ...i.settings!, width_in, target_width_in }; }
