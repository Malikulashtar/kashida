import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Artwork } from "@/components/Artwork";
import Crop from "@/components/Crop";
import Inspector from "@/components/Inspector";
import { Pane, type PaneSpec, type Pick, type Show, type Spot, type View } from "@/components/Viewer";
import { combine, NOTHING, type Mine } from "@/lib/fit";
import { useHistory } from "@/lib/history";
import { compute, place } from "@/lib/layout";
import type { Analysis, Area, EditState, Meta, Model, Plan, Settings } from "@/lib/types";
import * as engine from "./engine";
import Export from "./Export";
import { b64, buffer, kindOf, native, saveFile, stem, toPng, unb64 } from "./files";
import Home from "./Home";
import { I } from "./icons";
import { TextPanel } from "./Panels";
import { openPdf } from "./pdf";
import Stop from "./Stop";

/** What can be undone: which version is shown, and everything set by hand. */
type Doc = { key: string; mine: Mine };
type Mode = "stacked" | "side" | "overlay" | "adjusted" | "three";
const MODES: [Mode, string][] = [["stacked", "Before and after"], ["side", "Side by side"], ["overlay", "Overlay"], ["adjusted", "Result"], ["three", "All three"]];
const EMPTY: EditState = { sites: {}, gaps: {}, marks: {}, sag: {} }, START: Doc = { key: "balanced", mine: NOTHING };
const SCAN: { trace: Settings["trace"]; preprocess: Settings["preprocess"] } = { trace: { smooth: 0.35, close_gaps: true, pure_black: true, extrema: true }, preprocess: { background_removal: true, contrast: 1, threshold: null, denoise: 0.35, isolate_strokes: true } };
const READING = "Reading your text and its joins…";
const widthOf = (m: Meta, page: number, a: Area | null) => { const p = m.pages[page], w = p.width_in ?? (page === 0 && m.width_in ? m.width_in : p.w / 300); return Math.max(0.1, Math.round(w * (a ? a[2] - a[0] : 1) * 100) / 100); };
const without = (d: Record<string, number>, id: string) => Object.fromEntries(Object.entries(d).filter(([k]) => k !== id));

/** The same places in a new reading of the page, found by position. */
function carry(mine: Mine, was: Model, now: Model): Mine {
  const f = now.width / was.width;
  const near = (xs: { id: string; x: number; y?: number; top?: number }[], ys: { id: string; x: number; y?: number; top?: number }[]) => Object.fromEntries(ys.flatMap((y) => {
    const b = xs.map((x) => [Math.hypot(x.x - y.x * f, ((x.top ?? x.y ?? 0) - (y.top ?? y.y ?? 0) * f) * 0.5), x.id] as const).sort((p, q) => p[0] - q[0])[0];
    return b && b[0] < 0.7 * now.nib ? [[y.id, b[1]]] : [];
  }));
  const S = near(now.sites, was.sites), G = near(now.gaps, was.gaps), M = near(now.marks, was.marks);
  const to = (d: Record<string, number>, map: Record<string, string>, q = f) => Object.fromEntries(Object.entries(d).flatMap(([k, n]) => (map[k] ? [[map[k], n * q]] : [])));
  return { sites: to(mine.sites, S), gaps: to(mine.gaps, G), marks: to(mine.marks, M), sag: to(mine.sag, S, 1) };
}

export default function App() {
  const [meta, setMeta] = useState<Meta | null>(null), [draft, setDraft] = useState<Settings | null>(null), [an, setAn] = useState<Analysis | null>(null), [src, setSrc] = useState("");
  const [busy, setBusy] = useState<string | null>(null), [error, setError] = useState<string | null>(null), [tip, setTip] = useState<string | null>(null), [note, setNote] = useState(""), [load, setLoad] = useState(0);
  const [cropping, setCropping] = useState(false), [pageSrc, setPageSrc] = useState("");
  const H = useHistory<Doc>(START), { key, mine } = H.value, [keep, setKeep] = useState(true);
  const [mode, setMode] = useState<Mode>("stacked"), [show, setShow] = useState<Show>({ highlight: true, joins: true, spaces: false, marks: false }), [pick, setPick] = useState<Pick>(null), [opacity, setOpacity] = useState(0.5);
  const [view, setView] = useState<View>({ k: 0.2, x: 0, y: 0 }), [pane, setPane] = useState({ w: 0, h: 0 }), [targetH, setTargetH] = useState(0), [exporting, setExporting] = useState(false);
  const [drag, setDrag] = useState<{ id: string; base: EditState; px: number } | null>(null);      // a handle that is being pulled: nothing else moves until it is let go
  const pdf = useRef<Awaited<ReturnType<typeof openPdf>> | null>(null), atPage = useRef(-1), original = useRef<{ data: ArrayBuffer; name: string } | null>(null), edited = useRef<unknown>(null);
  const touched = useRef(false), kept = useRef<Settings | null>(null), studied = useRef<any>(null), again = useRef(async () => {});
  useEffect(() => engine.onProgress((p, dead) => { setLoad(p); if (dead) setError("The engine could not start in this browser. Open this file in a current Chrome, Edge, Firefox or Safari."); }), []);
  useEffect(() => { if (!tip) return; const t = setTimeout(() => setTip(null), 7000); return () => clearTimeout(t); }, [tip]);

  const guard = useCallback(async (label: string, f: () => Promise<void>) => { setBusy(label); setError(null); setTip(null); try { await f(); } catch (e) { setError((e as Error).message); } finally { setBusy(null); } }, []);
  const picture = async (args: object) => { const r = await engine.call("preview", args); return URL.createObjectURL(new Blob([r.blob! as BlobPart], { type: "image/png" })); };
  const need = async (page: number) => { if (pdf.current && atPage.current !== page) { const d = await pdf.current.page(page); await engine.call("page", d.args, d.data); atPage.current = page; } };
  again.current = async () => {                                     // the engine was started again: give it back what it knew
    const o = original.current, p = atPage.current; if (!o || !meta) return;
    atPage.current = -1; if (pdf.current) await need(p < 0 ? draft?.page ?? 0 : p);
    engine.rename(meta.id, (await engine.call<Meta>("open", { name: o.name, pages: pdf.current?.pages }, o.data.slice(0))).value.id);
    const a = studied.current; if (a && an && (!pdf.current || a.settings.page === atPage.current)) await engine.call("analyse", a);
  };
  useEffect(() => engine.onLost(() => again.current()), []);

  // ------------------------------------------------------------------ opening
  const openFile = (f: File) => guard("Opening the file…", async () => {
    let data = await buffer(f), name = f.name || "artwork", kind = kindOf(name, data);
    if (!data.byteLength) throw new Error("The file is empty.");
    if (kind === "project") return restore(JSON.parse(new TextDecoder().decode(data)));
    if (kind === "other") { data = await toPng(f); name = stem(name) + ".png"; }
    const m = await begin(data, name), w = widthOf(m, 0, null), s: Settings = { page: 0, area: null, rotate: 0, ...SCAN, width_in: w, target_width_in: Math.round(w * 125) / 100, lines: 0, text: "", manual: [], gap_kinds: {} };
    setDraft(s);
    const choose = async () => { setCropping(true); setPageSrc(await picture({ id: m.id, page: 0, max: 1800 })); };
    if (m.pages.length > 1 || m.pages[0].h / m.pages[0].w > 0.6) return choose();
    setBusy(READING);
    try { await read(m, s, null, true); } catch (e) { await choose(); throw e; }
  });
  const begin = async (data: ArrayBuffer, name: string) => {
    pdf.current?.close(); pdf.current = null; atPage.current = -1;
    let pages;
    if (kindOf(name, data) === "pdf") { const d = await openPdf(data); pdf.current = d; pages = d.pages; const first = await d.page(0); await engine.call("page", first.args, first.data); atPage.current = 0; }
    const m = (await engine.call<Meta>("open", { name, pages }, data.slice(0))).value;
    original.current = { data, name }; studied.current = null; kept.current = null; edited.current = null;
    setMeta(m); setPageSrc(""); setAn(null); setPick(null); setTargetH(0); setCropping(false); H.reset(START); setNote("");
    return m;
  };
  const restore = async (p: any) => {
    const m = await begin(unb64(p.original), p.name), s: Settings = { ...p.settings, ...(p.look ?? {}), manual: p.settings.manual ?? [] }, old = p.states?.[p.key] as EditState | undefined;
    edited.current = p.shapes ?? null; setDraft(s); setTargetH(p.targetH ?? 0); setKeep(p.keep ?? true); setBusy(READING);
    await read(m, s, null, true);
    H.reset({ key: p.key ?? "balanced", mine: p.mine ?? (old ? { ...NOTHING, ...old } : NOTHING) });
  };
  const saveProject = () => guard("Saving the project…", async () => {
    const o = original.current!, p = { kashida: 2, name: o.name, settings: draft, shapes: edited.current, targetH, key, mine, keep, original: await b64(o.data) };
    if (await saveFile(new Blob([JSON.stringify(p)], { type: "application/json" }), `${stem(o.name)}.kashida`)) { setNote("Project saved. Open it here again to carry on."); setSaved(stamp); }
  });

  // ------------------------------------------------------------------ reading the writing
  /** Outlines, letters and joins in one go. `from`: the reading whose hand-made changes carry over. */
  const read = async (m: Meta, s: Settings, from: Model | null, fresh = false) => {
    await need(s.page);
    const ask = { id: m.id, settings: s, edited: edited.current };
    let a: Analysis;
    try { a = (await engine.call<Analysis>("analyse", ask)).value; }
    catch (e) { if (studied.current && studied.current.settings.page === atPage.current || studied.current && !pdf.current) await engine.call("analyse", studied.current).catch(() => {}); throw e; }
    studied.current = ask;
    if (fresh) { setSrc(await picture({ id: m.id, page: s.page, area: s.area, rotate: s.rotate })); H.reset({ ...START, key: H.value.key }); setMark(true); }
    else if (from) { const ids = new Set([...a.model.sites, ...a.model.gaps, ...a.model.marks].map((x) => x.id)), all = Object.values(mine).flatMap((d) => Object.keys(d)); if (!all.every((i) => ids.has(i)) || a.model.width !== from.width) H.set((d) => ({ ...d, mine: carry(d.mine, from, a.model) })); }
    setDraft(s); setAn(a); setPick(null); setCropping(false); if (fresh) touched.current = false;
    return a;
  };
  const study = (s: Settings) => guard(READING, async () => { await read(meta!, s, an!.model); });
  const straighten = (deg: number) => { const r = Math.round((draft!.rotate + deg) * 100) / 100; guard("Straightening the line…", async () => { await read(meta!, { ...draft!, rotate: Math.abs(r) < 0.02 ? 0 : r, manual: [], gap_kinds: {} }, null, true); }); };
  const choose = (k: Partial<Settings>) => setDraft((s) => { const n = { ...s!, ...k, manual: [], gap_kinds: {} }, w = widthOf(meta!, n.page, n.area), grow = s!.target_width_in / s!.width_in; return { ...n, width_in: w, target_width_in: Math.round(w * grow * 100) / 100 }; });
  const usePart = () => guard(READING, async () => { await read(meta!, draft!, null, true); });
  const turnPage = (n: number) => { choose({ page: n, area: null, rotate: 0 }); guard("Opening the page…", async () => { await need(n); setPageSrc(await picture({ id: meta!.id, page: n, max: 1800 })); }); };
  const recrop = () => guard("Opening the page…", async () => { kept.current = draft; await need(draft!.page); setPageSrc(await picture({ id: meta!.id, page: draft!.page, max: 1800 })); setCropping(true); });

  // ------------------------------------------------------------------ the suggestion and the person's own choices
  const m = an?.model ?? null, target = an?.target_width_in ?? 0, targetPx = m ? target * m.ppi : 0, needPx = m ? Math.max(0, targetPx - m.width) : 0;
  const states = useMemo(() => (an ? Object.fromEntries(an.plans.map((p) => [p.key, combine(an.model, p.state, mine, needPx, keep)])) : {}) as Record<string, EditState>, [an, mine, needPx, keep]);
  const state = useMemo(() => (drag ? { ...drag.base, sites: { ...drag.base.sites, [drag.id]: drag.px } } : states[key] ?? EMPTY), [drag, states, key]);
  const plan = an?.plans.find((p) => p.key === key), sh = useMemo(() => (m ? compute(m, state) : null), [m, state]);
  const added = m && sh ? Math.min(...m.lines.map((l) => sh.added[l.id])) : 0, W = m && sh ? place(m, sh, targetPx).W : 1;

  const change = useCallback((f: (x: Mine) => Mine, k = "") => H.set((d) => ({ ...d, mine: f(d.mine) }), k), [H.set]);
  const setSite = useCallback((id: string, px: number, k = "") => change((x) => ({ ...x, sites: { ...x.sites, [id]: Math.max(0, Math.round(px)) } }), k), [change]);
  /** Opens a Kashida at a place, with a length that suits it, and selects it. */
  const open = (id: string, model = m!) => { const s = model.sites.find((q) => q.id === id)!; if (s.locked) return setTip("The letters overlap here, so this place cannot be opened."); setSite(id, (s.extra || s.limit < 1.5 ? 3 : Math.min(4.5, Math.max(2, s.limit * 0.7))) * model.nib); setPick({ type: "site", id }); };
  /** A click on the writing: the place found there, or a new one. */
  const onPlace = async (options: Spot[]) => {
    if (busy || !meta || !draft) return;
    try {
      await need(draft.page);
      const at = (await engine.call<{ x: number; y: number; site: string | null } | null>("spot", { id: meta.id, options })).value;
      if (!at) return setPick(null);
      if (at.site) return states[key].sites[at.site] > 0 ? setPick({ type: "site", id: at.site }) : open(at.site);
      await guard("Opening this place…", async () => {
        const was = studied.current, a = await read(meta, { ...draft, manual: [...draft.manual, { x: at.x, y: at.y }] }, m), p = a.model.placed.at(-1);
        if (p?.site) return open(p.site, a.model);
        studied.current = was; setDraft(draft); setAn(an); setTip(p?.text ?? "A Kashida cannot be opened here."); await engine.call("analyse", was);
      });
    } catch (e) { setError((e as Error).message); }
  };
  const live = useRef(state); live.current = state;
  const onLength = useCallback((id: string, px: number, end: boolean) => { if (end) { setDrag(null); setSite(id, px); H.seal(); } else setDrag((d) => ({ id, base: d?.id === id ? d.base : live.current, px: Math.round(px) })); }, [setSite, H.seal]);
  const giveBack = (id: string) => change((x) => ({ ...x, sites: without(x.sites, id), gaps: without(x.gaps, id), sag: without(x.sag, id) }));
  const onTarget = (w: number) => guard("Sharing out the space…", async () => { await need(draft!.page); const plans = (await engine.call<Plan[]>("plans", { id: meta!.id, target: w })).value; setDraft({ ...draft!, target_width_in: w }); setAn({ ...an!, plans, target_width_in: w }); });

  // ------------------------------------------------------------------ unsaved work
  const stamp = JSON.stringify([draft, H.value, targetH, keep]), [saved, setSaved] = useState(""), [mark, setMark] = useState(false), dirty = !!an && saved !== "" && saved !== stamp;
  useEffect(() => { if (mark && !busy) { setMark(false); setSaved(stamp); } }, [mark, busy, stamp]);
  useEffect(() => { native?.postMessage({ type: "state", dirty, open: !!an }); const ask = (e: BeforeUnloadEvent) => e.preventDefault(); if (dirty && !native) { window.addEventListener("beforeunload", ask); return () => window.removeEventListener("beforeunload", ask); } }, [dirty, !!an]); // eslint-disable-line react-hooks/exhaustive-deps

  // ------------------------------------------------------------------ view and keys
  const fit = useCallback(() => { if (!pane.w || !m) return; const h = Math.max(m.height, targetH * m.ppi), k = Math.min((pane.w - 56) / W, (pane.h - 66) / h); setView({ k, x: -(pane.w - W * k) / 2, y: 6 }); touched.current = false; }, [pane, m, W, targetH]);
  useEffect(() => { if (!touched.current && !drag) fit(); }, [pane, an, mode, W]); // eslint-disable-line react-hooks/exhaustive-deps
  const moveView = useCallback((f: (q: View) => View) => { touched.current = true; setView(f); }, []);
  const onSize = useCallback((w: number, h: number) => setPane((s) => (s.w === w && s.h === h ? s : { w, h })), []);
  const zoom = (f: number) => moveView((v) => { const k = Math.min(12, Math.max(0.01, v.k * f)), ax = -pane.w / 2 - v.x, ay = -v.y; return { k, x: v.x + ax - (ax * k) / v.k, y: v.y + ay - (ay * k) / v.k }; });
  const undo = () => { H.undo(); setPick(null); }, redo = () => { H.redo(); setPick(null); };
  const run = (what: string) => { if (busy) return; if (what === "undo") undo(); if (what === "redo") redo(); if (what === "save" && an) saveProject(); if (what === "export" && an && !cropping) setExporting(true); if (what === "fit") fit(); if (what === "in") zoom(1.3); if (what === "out") zoom(1 / 1.3); };
  (window as any).kashida = { run, open: (name: string, data: string) => openFile(new File([unb64(data)], name)) };
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("textarea,select,input:not([type=range]):not([type=checkbox])") || exporting) return;
      const cmd = e.metaKey || e.ctrlKey, z = e.key.toLowerCase(), go = (w: string) => { e.preventDefault(); run(w); };
      if (cmd && z === "z") return go(e.shiftKey ? "redo" : "undo"); if (cmd && z === "y") return go("redo"); if (cmd && z === "s") return go("save"); if (cmd && z === "e") return go("export");
      if (cmd || !m || cropping) return;
      if (e.key === "Escape") setPick(null); if (e.key === "0") fit(); if (e.key === "+" || e.key === "=") zoom(1.3); if (e.key === "-") zoom(1 / 1.3);
      if (pick?.type !== "site" || (e.target as HTMLElement).matches("input")) return;
      const q = (e.shiftKey ? 1 : 0.25) * m.nib, L = state.sites[pick.id] ?? 0;
      if (e.key === "ArrowLeft") { e.preventDefault(); setSite(pick.id, L + q, `key-${pick.id}`); } if (e.key === "ArrowRight") { e.preventDefault(); setSite(pick.id, L - q, `key-${pick.id}`); }
      if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); setSite(pick.id, 0); }
    };
    window.addEventListener("keydown", on); return () => window.removeEventListener("keydown", on);
  });
  useEffect(() => { const over = (e: DragEvent) => e.preventDefault(), drop = (e: DragEvent) => { e.preventDefault(); const f = e.dataTransfer?.files[0]; if (f && !busy) openFile(f); }; window.addEventListener("dragover", over); window.addEventListener("drop", drop); return () => { window.removeEventListener("dragover", over); window.removeEventListener("drop", drop); }; });

  if (!meta || !draft || !an && !cropping) return <Home onFile={openFile} busy={busy} error={error} load={load} />;

  // ------------------------------------------------------------------ screen
  const before: PaneSpec = { kind: "original", title: "Before", state, editable: true }, after: PaneSpec = { kind: "adjusted", title: `After, ${plan?.label ?? ""}`, state, editable: true };
  const panes: PaneSpec[] = !an ? [] : mode === "overlay" ? [{ ...after, kind: "overlay", title: "Overlay" }] : mode === "adjusted" ? [after] : mode === "three" ? an.plans.map((p) => ({ kind: "adjusted", title: p.label, state: p.key === key ? state : states[p.key], editable: p.key === key })) : [before, after];
  const grid = mode === "side" ? { gridTemplateColumns: "1fr 1fr" } : { gridTemplateRows: `repeat(${panes.length || 1}, minmax(0, 1fr))` };
  const hint = pick?.type === "site" ? "Drag the white handle to change the length, or use the arrow keys. Delete removes it." : "Click any stroke, or a +, to add a Kashida there. Click a gold dot to change one.";
  return (
    <div className={`app ${cropping ? "at-crop" : ""}`}>
      <header className="top">
        <button className="home" title="Back to the start" disabled={!!busy} onClick={() => { if (!dirty || confirm("Go back to the start? Changes you have not saved will be lost.")) { setMeta(null); setAn(null); setCropping(false); setError(null); } }}><span className="mark" lang="ar">كشيدة</span><b>Kashida</b></button>
        <div className="seg views" role="group" aria-label="View">{MODES.map(([k, t]) => <button key={k} aria-pressed={mode === k} onClick={() => setMode(k)}>{t}</button>)}</div>
        <div className="row"><button className="btn icon" aria-label="Undo" title="Undo (Ctrl or ⌘ Z)" disabled={!H.canUndo || !!busy} onClick={undo}>{I.undo}</button><button className="btn icon" aria-label="Redo" title="Redo (Shift and Ctrl or ⌘ Z)" disabled={!H.canRedo || !!busy} onClick={redo}>{I.redo}</button></div>
        <div className="row zoom"><button className="btn icon" aria-label="Zoom out" onClick={() => zoom(1 / 1.3)}>−</button><button className="btn plain num" title="Fit the artwork in the window (0)" onClick={fit}>{Math.round(100 * view.k)} %</button><button className="btn icon" aria-label="Zoom in" onClick={() => zoom(1.3)}>+</button></div>
        <button className="btn" disabled={!an || cropping || !!busy} title="Ctrl or ⌘ S" onClick={saveProject}>Save project</button>
        <button className="btn main" disabled={!an || cropping || !!busy} title="Ctrl or ⌘ E" onClick={() => setExporting(true)}>Export</button>
      </header>

      {cropping ? <main className="whole">{!pageSrc ? <p className="wait">Opening the page…</p> : <Crop src={pageSrc} area={draft.area} multi={meta.pages.length > 1} page={draft.page} pages={meta.pages.length} busy={!!busy} onPage={turnPage} onArea={(a) => choose({ area: a })} onDone={usePart} onBack={an && kept.current ? () => { setDraft(kept.current); setCropping(false); } : undefined} />}</main> : an && m && plan && <>
        <TextPanel meta={meta} draft={draft} src={src} model={m} busy={!!busy} targetH={targetH} setTargetH={setTargetH} keep={keep} setKeep={setKeep} onTarget={onTarget} onStudy={study} onStraighten={straighten} onCrop={recrop} show={show} setShow={setShow} />
        <main className="stage">
          <div className="panes" style={grid}>{panes.map((p, i) => <Pane key={p.kind + p.title + i} a={an} spec={p} targetPx={targetPx} targetH={Math.max(m.height, targetH * m.ppi)} view={view} setView={moveView} show={show} pick={pick} setPick={setPick} opacity={opacity} previewUrl={src} onPlace={onPlace} onOpen={open} onLength={onLength} onSize={i === 0 ? onSize : undefined} />)}</div>
          {mode === "overlay" && <label className="balance"><span>Before</span><input type="range" aria-label="Overlay balance" min={0} max={1} step={0.02} value={opacity} onChange={(e) => setOpacity(+e.target.value)} /><span>After</span></label>}
          <div className="plans">{an.plans.map((p) => { const st = states[p.key], l = compute(m, st), got = Math.min(...m.lines.map((q) => l.added[q.id])), n = Object.values(st.sites).filter((q) => q > 0).length, w = place(m, l, targetPx).W;
            return <button key={p.key} className="plan" aria-pressed={p.key === key} title={p.note} onClick={() => H.set((d) => ({ ...d, key: p.key }))}><span className="row"><b>{p.label}</b><span className="num soft">{((Math.abs(needPx - got) < 1.5 ? targetPx : m.width + got) / m.ppi).toFixed(2)} in</span></span><svg viewBox={`${-w} 0 ${w} ${m.height}`} aria-hidden><Artwork a={an} state={st} targetPx={targetPx} highlight /></svg><span className="row soft"><span>{n} {n === 1 ? "Kashida" : "Kashidas"}</span><span className="num">{needPx > 0 ? `${Math.round((100 * got) / needPx)}% of the width` : "No extra width"}</span></span></button>; })}</div>
        </main>
        <Inspector model={m} plan={plan} state={state} mine={mine} added={added} needPx={needPx} pick={pick} setPick={setPick} onOpen={open} seal={H.seal} onSite={setSite} onSuggested={giveBack}
          onGap={(id, px) => change((x) => ({ ...x, gaps: { ...x.gaps, [id]: px } }), `gap-${id}`)} onMark={(id, px) => change((x) => ({ ...x, marks: px == null ? without(x.marks, id) : { ...x.marks, [id]: px } }), `mark-${id}`)} onSag={(id, v) => change((x) => ({ ...x, sag: { ...x.sag, [id]: v } }), `sag-${id}`)}
          onClear={() => { change(() => NOTHING); setPick(null); }} onExtended={() => H.set((d) => ({ ...d, key: "extended" }))} onUseWidth={(w) => onTarget(Math.round(w * 100) / 100)} onGapKind={(id, k) => study({ ...draft, gap_kinds: { ...draft.gap_kinds, [id]: k } })} />
      </>}
      <footer className="foot" role="status"><span className={busy ? "spin" : ""}>{busy ?? (cropping ? "Drag a box around one or a few lines." : note || hint)}</span><Stop on={!!busy} /></footer>
      {busy && <div className="veil" aria-hidden />}
      {error && <div role="alert" className="toast">{error}<button className="link" onClick={() => setError(null)}>Close</button></div>}
      {tip && !error && <div role="status" className="toast calm">{tip}<button className="link" onClick={() => setTip(null)}>Close</button></div>}
      {m && !cropping && <Export open={exporting} onClose={() => setExporting(false)} id={meta.id} name={meta.name} model={m} state={state} targetIn={target} targetH={Math.max(targetH, m.height_in)} wIn={W / m.ppi} prepare={() => need(draft.page)} />}
    </div>
  );
}
