import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { batch, type Item } from "@/lib/batch";
import BatchView from "./BatchView";
import Editor, { type Handle, type Status } from "./Editor";
import { front } from "./engine";
import { dropped, fetched, kindOf, native, type Given } from "./files";
import Home, { Drop } from "./Home";
import Keys from "./Keys";
import Stop from "./Stop";

type Screen = "home" | "single" | "batch" | "inspect";
const NONE: Status = { has: false, open: false, dirty: false, busy: false, undo: false, redo: false, name: "", label: null };
const DEAD = "The engine could not start in this browser. Open this file in a current Chrome, Edge, Firefox or Safari.";

export default function App() {
  const [screen, setScreen] = useState<Screen>("home"), [one, setOne] = useState(NONE), [part, setPart] = useState(NONE), [problem, setProblem] = useState<string | null>(null), [load, setLoad] = useState(0), [opening, setOpening] = useState<string | null>(null);
  const [open, setOpen] = useState<{ item: Item; rev: number } | null>(null), [keys, setKeys] = useState(false), [exporting, setExporting] = useState(false);
  const b = useSyncExternalStore(batch.listen, batch.get), single = useRef<Handle>(null), inspect = useRef<Handle>(null);
  useEffect(() => front.onProgress((p, dead) => { setLoad(p); if (dead) setProblem(DEAD); }), []);
  useEffect(() => { if (!problem || problem === DEAD) return; const t = setTimeout(() => setProblem(null), 12000); return () => clearTimeout(t); }, [problem]);

  // ------------------------------------------------------------------ getting around
  const go = useCallback((s: Screen) => { setProblem(null); setScreen(s); if (s !== "inspect") setOpen(null); }, []);
  const look = useCallback((id: string) => { const item = batch.item(id); if (!item || item.state === "looking") return; setOpen((o) => ({ item, rev: (o?.rev ?? 0) + 1 })); setScreen("inspect"); }, []);
  const at = open ? b.items.findIndex((i) => i.id === open.item.id) : -1;
  const step = (d: number) => { for (let n = at + d; n >= 0 && n < b.items.length; n += d) if (b.items[n].state !== "looking") return look(b.items[n].id); };
  useEffect(() => { if (screen === "inspect" && at < 0) go("batch"); }, [screen, at, go]);

  // ------------------------------------------------------------------ opening
  const openOne = async (f: Given) => {
    if (one.dirty && !confirm(`Open another file? Changes you have not saved in “${one.name}” will be lost.`)) return;
    setProblem(null); setOpening(f.name);
    const bad = await single.current!.open(f); setOpening(null);
    if (bad) setProblem(bad); else { setOpen(null); setScreen("single"); }
  };
  const openBatch = async (f: Given) => {
    if (b.changed && b.items.length && !confirm("Open another batch? Changes you have not saved in this one will be lost.")) return;
    try { await batch.open(f); go("batch"); } catch (e) { setProblem((e as Error).message); }
  };
  const take = async (files: Given[], to?: "single" | "batch") => {
    if (!files.length || opening || b.busy) return;
    if (files.length === 1) {
      const k = await kindOf(files[0], files[0].name);
      if (k === "batch") return openBatch(files[0]);
      if ((to ?? (screen === "batch" || screen === "inspect" ? "batch" : "single")) === "single") return openOne(files[0]);
    }
    setOpen(null); setScreen("batch"); await batch.add(files);
  };
  useEffect(() => {
    const over = (e: DragEvent) => e.preventDefault(), drop = (e: DragEvent) => { e.preventDefault(); const to = (e.target as HTMLElement).closest<HTMLElement>("[data-drop]")?.dataset.drop as "single" | "batch" | undefined; if (e.dataTransfer) dropped(e.dataTransfer).then((f) => take(f, to)).catch((x) => setProblem((x as Error).message)); };
    window.addEventListener("dragover", over); window.addEventListener("drop", drop); return () => { window.removeEventListener("dragover", over); window.removeEventListener("drop", drop); };
  });

  // ------------------------------------------------------------------ menus and keys
  const st = screen === "single" ? one : screen === "inspect" ? part : NONE, inBatch = screen === "batch" || screen === "inspect", some = b.items.length > 0, ready = b.items.some((i) => i.state === "ready");
  const dirty = one.dirty || b.changed && some;
  const can = ["keys", ...(screen !== "home" ? ["home"] : []), ...(screen !== "single" ? ["single"] : []), ...(screen !== "batch" ? ["batch"] : []),
    ...(st.has && !st.busy ? ["export", "copy", "in", "out", "fit", ...(st.undo ? ["undo"] : []), ...(st.redo ? ["redo"] : [])] : []), ...(screen === "single" && st.has && !st.busy || inBatch && some && !b.busy ? ["save", "saveas"] : []),
    ...(screen === "inspect" && st.has && !st.busy ? ["saveone"] : []), ...(screen === "batch" && ready && !b.out ? ["export"] : []), ...(screen === "batch" && b.gone ? ["undo"] : []), ...(screen === "inspect" && at > 0 ? ["prev"] : []), ...(screen === "inspect" && at < b.items.length - 1 ? ["next"] : [])];
  const saveBatch = (as = false) => batch.save(as).catch((e) => { setProblem((e as Error).message); return false; });
  const run = (what: string) => {
    // The editor is asked for when the command comes, never earlier: it changes without this part being drawn again, and an old one would save old work.
    const editor = (screen === "single" ? single : screen === "inspect" ? inspect : null)?.current;
    if (editor && (["export", "copy", "in", "out", "fit", "undo", "redo", "saveone"].includes(what) || screen === "single" && (what === "save" || what === "saveas"))) return editor.run(what);
    if (!can.includes(what)) return;
    if (what === "keys") setKeys(true); else if (what === "home" || what === "single" || what === "batch") go(what); else if (what === "next") step(1); else if (what === "prev") step(-1);
    else if (inBatch && (what === "save" || what === "saveas")) saveBatch(what === "saveas"); else if (screen === "batch") { if (what === "export") setExporting(true); if (what === "undo") batch.bringBack(); }
  };
  const saveAll = async () => { if (one.dirty) { go("single"); if (!(await single.current!.save())) return false; } if (batch.snap.changed && batch.snap.items.length) { go("batch"); if (!(await saveBatch())) return false; } return true; };
  (window as any).kashida = { run, saveAll, batch, take: async (list: { name: string; url: string; at: number }[]) => { try { await take(await fetched(list)); } catch (e) { setProblem((e as Error).message); } } };
  const said = JSON.stringify({ dirty, title: screen === "single" && one.open ? one.name : inBatch && some ? batch.title() : "", at: screen === "single" ? one.at : inBatch ? b.at : undefined, can });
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
      if (e.key === "Escape" && !inspect.current?.picked() && !st.busy) { e.preventDefault(); go("batch"); }
    };
    window.addEventListener("keydown", on, true); return () => window.removeEventListener("keydown", on, true);
  });

  // ------------------------------------------------------------------ screens
  const tabs = <>
    <button className="home" title="Home" onClick={() => go("home")}><span className="mark" lang="ar">كشيدة</span><b>Kashida</b></button>
    <div className="seg tabs" role="group" aria-label="Way of working"><button aria-pressed={screen === "single"} onClick={() => go("single")}>Single artwork</button><button aria-pressed={inBatch} onClick={() => go("batch")}>Batch processing{some && <i className="num">{b.items.length}</i>}</button></div>
  </>;
  const item = at >= 0 ? b.items[at] : null, from = useMemo(() => open && { source: open.item.source, settings: withSize(open.item), key: batch.choice(open.item).version, mine: open.item.mine, keep: open.item.keep, targetH: open.item.targetH, edited: open.item.edited, work: open.item.work, old: open.item.old }, [open]);
  return <>
    {screen === "home" && <Home onSingle={(f) => take(f, "single")} onBatch={(f) => take(f, "batch")} busy={opening ? one.label ?? "Opening…" : b.busy} error={problem} load={load} single={one.open ? one.name : null} batch={some ? `the batch (${b.items.length})` : null} goSingle={() => go("single")} goBatch={() => go("batch")} onKeys={() => setKeys(true)} />}
    <Editor ref={single} shown={screen === "single" && one.open} lead={tabs} onStatus={setOne} />
    {screen === "single" && !one.open && <div className="app at-crop"><header className="top">{tabs}</header><main className="whole empty"><Drop id="file" many={false} strong busy={!!opening} onFiles={(f) => take(f, "single")} title={opening ? one.label ?? "Opening…" : "Open your calligraphy"}>Tap to choose, or drop a file here. PNG, JPG, TIFF, PDF, SVG or a saved project.</Drop></main><footer className="foot"><span /><Stop on={!!opening} /></footer></div>}
    {screen === "batch" && <BatchView lead={tabs} snap={b} onOpen={look} onAdd={(f) => take(f, "batch")} onSave={saveBatch} exporting={exporting} setExporting={setExporting} />}
    {screen === "inspect" && open && item && from && <Editor key={`${open.item.id}-${open.rev}`} ref={inspect} shown from={from} onStatus={setPart} onChange={(c) => batch.store(open.item.id, c)}
      lead={<>{tabs}<button className="btn stay" title="Esc" onClick={() => go("batch")}>‹ Back to batch</button>
        <div className="row turn"><button className="btn icon" aria-label="Previous text" title="Page Up" disabled={at < 1} onClick={() => step(-1)}>‹</button><select className="in" aria-label="Text of the batch" value={item.id} onChange={(e) => look(e.target.value)}>{b.items.map((i, n) => <option key={i.id} value={i.id} disabled={i.state === "looking"}>{`${n + 1} of ${b.items.length}: ${i.name}`}</option>)}</select><button className="btn icon" aria-label="Next text" title="Page Down" disabled={at >= b.items.length - 1} onClick={() => step(1)}>›</button></div></>}
      extra={<>{item.own && <button className="btn" title="Width and version as for the rest of the batch. Your own Kashidas stay." disabled={part.busy} onClick={() => { batch.common(new Set([item.id])); setTimeout(() => look(item.id), 0); }}>Use batch settings</button>}<button className="btn" disabled={!part.has || part.busy} title="As a project of its own" onClick={() => inspect.current?.save(true)}>Save on its own</button></>} />}
    {problem && screen !== "home" && <div role="alert" className="toast">{problem}<button className="link" onClick={() => setProblem(null)}>Close</button></div>}
    <Keys open={keys} onClose={() => setKeys(false)} />
  </>;
}
/** The text with the sizes that hold for it now, whether they come from the batch or are its own. */
function withSize(i: Item) { const [width_in, target_width_in] = batch.size(i); return { ...i.settings!, width_in, target_width_in }; }
