import { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState, type ReactNode } from "react";
import { Artwork } from "@/components/Artwork";
import Crop from "@/components/Crop";
import Inspector from "@/components/Inspector";
import { Pane, type PaneSpec, type Pick, type Show, type Spot, type View } from "@/components/Viewer";
import { combine, NOTHING, type Mine } from "@/lib/fit";
import { useHistory } from "@/lib/history";
import { compute, place } from "@/lib/layout";
import type { Area, EditState, Model, Settings } from "@/lib/types";
import { Bar, Tabs } from "./Bar";
import { carry, copyArtwork, isLine, openSource, readProject, resize, settingsFor, widthOf, writeProject, type Saved } from "./desk";
import { front, type Source, type Work } from "./engine";
import Export from "./Export";
import { kindOf, native, saveFile, stem, type Given } from "./files";
import { I } from "./icons";
import { keepOne } from "@/lib/keep";
import { Num, TextPanel } from "./Panels";

/** What can be undone: which version is shown, and everything set by hand. */
type Doc = { key: string; mine: Mine };
type Mode = "stacked" | "side" | "overlay" | "adjusted" | "three";
const MODES: [Mode, string][] = [["stacked", "Before and after"], ["side", "Side by side"], ["overlay", "Overlay"], ["adjusted", "Result"], ["three", "All three"]];
const EMPTY: EditState = { sites: {}, gaps: {}, marks: {}, sag: {} }, START: Doc = { key: "balanced", mine: NOTHING };
const READING = "Reading your text and its joins…";
const without = (d: Record<string, number>, id: string) => Object.fromEntries(Object.entries(d).filter(([k]) => k !== id));

export type Change = { settings: Settings; work: Work; key: string; mine: Mine; keep: boolean; targetH: number; edited: unknown };
export type Status = { has: boolean; open: boolean; dirty: boolean; busy: boolean; undo: boolean; redo: boolean; name: string; label: string | null; at?: number };
export type Handle = { open: (f: Given, percent?: number) => Promise<string | null>; resume: (p: Saved, dirty: boolean) => Promise<string | null>; run: (what: string) => void; save: (as?: boolean) => Promise<boolean>; picked: () => boolean; take: () => Saved | null };
type Props = {
  shown: boolean; onHome: () => void; menu: ReactNode; onStatus: (s: Status) => void;
  from?: Saved & { work: Work | null; old?: boolean };              // a text of a batch, opened on its own
  title?: string; turn?: ReactNode; extra?: ReactNode; texts?: { list: ReactNode; count: string };
  onChange?: (c: Change) => void; onSaveAll?: () => void;
};
type Tab = "texts" | "kashidas" | "more";
let lastTab: Tab = "texts";                                         // stays the same from one text of a batch to the next

/** One artwork on screen: its text, its Kashidas, and everything that can be set for it. */
export default forwardRef<Handle, Props>(function Editor({ shown, onHome, menu, from, title, turn, extra, texts, onChange, onSaveAll, onStatus }, ref) {
  const [source, setSource] = useState<Source | null>(null), [draft, setDraft] = useState<Settings | null>(null), [work, setWork] = useState<Work | null>(null), [src, setSrc] = useState(""), an = work?.an ?? null, meta = source?.meta ?? null;
  const [busy, setBusy] = useState<string | null>(null), [error, setError] = useState<string | null>(null), [tip, setTip] = useState<string | null>(null), [note, setNote] = useState("");
  const [cropping, setCropping] = useState(false), [pageSrc, setPageSrc] = useState("");
  const H = useHistory<Doc>(START), { key, mine } = H.value, [keep, setKeep] = useState(true);
  const [mode, setMode] = useState<Mode>("stacked"), [show, setShow] = useState<Show>({ highlight: true, joins: true, spaces: false, marks: false }), [pick, setPick] = useState<Pick>(null), [opacity, setOpacity] = useState(0.5);
  const [view, setView] = useState<View>({ k: 0.2, x: 0, y: 0 }), [pane, setPane] = useState({ w: 0, h: 0 }), [targetH, setTargetH] = useState(0), [exporting, setExporting] = useState(false);
  const [drag, setDrag] = useState<{ id: string; base: EditState; px: number } | null>(null);      // a handle that is being pulled: nothing else moves until it is let go
  const edited = useRef<unknown>(null), at = useRef<number | undefined>(undefined), moved = useRef(false), kept = useRef<Settings | null>(null);
  const [tab, setTab] = useState<Tab>(texts ? lastTab : "kashidas"), tabTo = (t: Tab) => { if (texts) lastTab = t; setTab(t); };
  useEffect(() => { if (pick) tabTo("kashidas"); }, [pick]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!tip) return; const t = setTimeout(() => setTip(null), 7000); return () => clearTimeout(t); }, [tip]);

  const guard = useCallback(async (label: string, f: () => Promise<void>) => { setBusy(label); setError(null); setTip(null); try { await f(); } catch (e) { setError((e as Error).message); } finally { setBusy(null); } }, []);
  const picture = async (s: Source, args: object) => URL.createObjectURL(new Blob([(await front.file(s, "preview", args)).blob! as BlobPart], { type: "image/png" }));

  // ------------------------------------------------------------------ opening
  const begin = (s: Source) => { source?.pdf?.close(); edited.current = null; kept.current = null; at.current = undefined; setSource(s); setPageSrc(""); setWork(null); setPick(null); setTargetH(0); setCropping(false); H.reset(START); setNote(""); setSaved(""); };
  /** Null when it is open; otherwise what went wrong, and the artwork that was here stays. */
  const openFile = async (f: Given, percent = 25): Promise<string | null> => {
    let bad: string | null = "";
    await guard("Opening the file…", async () => {
      try {
        const name = f.name || "artwork";
        if ((await kindOf(f, name)) === "project") { const p = await readProject(f); await front.about(p.source); begin(p.source); bad = null; at.current = f.at; return await restore({ ...p, work: null }); }
        const s = await openSource(f, name), m = await front.about(s), was = settingsFor(m), t = { ...was, target_width_in: Math.round(was.width_in * (100 + percent)) / 100 };
        begin(s); setDraft(t); bad = null;
        const choose = async () => { setCropping(true); setPageSrc(await picture(s, { page: 0, max: 1800 })); };
        if (m.pages.length > 1 || !isLine(m.pages[0])) return await choose();
        setBusy(READING);
        try { await read(s, t, null, true); } catch (e) { await choose(); throw e; }
      } catch (e) { if (bad !== null) bad = (e as Error).message; throw e; }
    });
    if (bad !== null) setError(null);
    return bad;
  };
  /** The artwork that was open last time, as it was left. */
  const resume = async (p: Saved, unsaved: boolean): Promise<string | null> => {
    let bad: string | null = null;
    await guard("Opening your work…", async () => { try { await front.about(p.source); begin(p.source); await restore({ ...p, work: null }); if (unsaved) { setMark(false); setSaved("-"); } } catch (e) { bad = (e as Error).message; throw e; } });
    if (bad !== null) setError(null);
    return bad;
  };
  const restore = async (p: NonNullable<Props["from"]>) => {
    edited.current = p.edited ?? null; setDraft(p.settings); setTargetH(p.targetH); setKeep(p.keep); setBusy(READING);
    let own = p.mine;
    if (p.work && !p.old) { setSrc(await picture(p.source, { page: p.settings.page, area: p.settings.area, rotate: p.settings.rotate })); setWork(p.work); setMark(true); }
    else { const w = await read(p.source, p.settings, null, true); if (p.work) own = carry(own, p.work.an.model, w.an.model); }
    H.reset({ key: p.key, mine: own });
  };
  const begun = useRef(false);
  useEffect(() => { if (!from || begun.current) return; begun.current = true; setSource(from.source); guard("Opening the text…", async () => { await front.about(from.source); await restore(from); }); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const all = (): Saved | null => (source && draft ? { source, settings: work?.settings ?? draft, key, mine, keep, targetH, edited: edited.current } : null);
  const saveProject = async (as = false): Promise<boolean> => {
    const p = all(); if (!p || !an || busy) return false;
    let ok = false;
    await guard("Saving the project…", async () => {
      const r = await saveFile(await writeProject(p), `${stem(p.source.name)}.kashida`, as || at.current == null ? {} : { at: at.current });
      if (r) { ok = true; if (!from) at.current = r.at; setNote("Project saved. Open it here again to carry on."); setSaved(stamp); }
    });
    return ok;
  };

  // ------------------------------------------------------------------ reading the writing
  /** Outlines, letters and joins in one go. `was`: the reading whose hand-made changes carry over. */
  const read = async (s: Source, t: Settings, was: Model | null, fresh = false) => {
    const w = await front.read(s, { settings: t, edited: edited.current ?? undefined }), m = w.an.model;
    if (fresh) { setSrc(await picture(s, { page: t.page, area: t.area, rotate: t.rotate })); H.reset({ ...START, key: H.value.key }); setMark(true); }
    else if (was) { const ids = new Set([...m.sites, ...m.gaps, ...m.marks].map((x) => x.id)), own = Object.values(mine).flatMap((d) => Object.keys(d)); if (!own.every((i) => ids.has(i)) || m.width !== was.width) H.set((d) => ({ ...d, mine: carry(d.mine, was, m) })); }
    setDraft(t); setWork(w); setPick(null); setCropping(false); if (fresh) moved.current = false;
    return w;
  };
  const study = (t: Settings) => guard(READING, async () => { await read(source!, t, an!.model); });
  const straighten = (deg: number) => { const r = Math.round((draft!.rotate + deg) * 100) / 100; guard("Straightening the line…", async () => { await read(source!, { ...draft!, rotate: Math.abs(r) < 0.02 ? 0 : r, manual: [], gap_kinds: {} }, null, true); }); };
  const choose = (k: Partial<Settings>) => setDraft((s) => { const n = { ...s!, ...k, manual: [], gap_kinds: {}, others: undefined }, w = widthOf(meta!, n.page, n.area), grow = s!.target_width_in / s!.width_in; return { ...n, width_in: w, target_width_in: Math.round(w * grow * 100) / 100 }; });
  const usePart = () => guard(READING, async () => { await read(source!, draft!, null, true); });
  const turnPage = (n: number) => { choose({ page: n, area: null as Area | null, rotate: 0 }); guard("Opening the page…", async () => { setPageSrc(await picture(source!, { page: n, max: 1800 })); }); };
  const recrop = () => guard("Opening the page…", async () => { kept.current = draft; setPageSrc(await picture(source!, { page: draft!.page, max: 1800 })); setCropping(true); });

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
    if (busy || !source || !draft || !work) return;
    await guard("Looking at this place…", async () => {
      const at = (await front.work<{ x: number; y: number; site: string | null } | null>(source, work, "spot", { options })).value;
      if (!at) return setPick(null);
      if (at.site) return states[key].sites[at.site] > 0 ? setPick({ type: "site", id: at.site }) : open(at.site);
      setBusy("Opening this place…");
      const w = await read(source, { ...draft, manual: [...draft.manual, { x: at.x, y: at.y }] }, m), p = w.an.model.placed.at(-1);
      if (p?.site) return open(p.site, w.an.model);
      setDraft(draft); setWork(work); setTip(p?.text ?? "A Kashida cannot be opened here.");
    });
  };
  const live = useRef(state); live.current = state;
  const onLength = useCallback((id: string, px: number, end: boolean) => { if (end) { setDrag(null); setSite(id, px); H.seal(); } else setDrag((d) => ({ id, base: d?.id === id ? d.base : live.current, px: Math.round(px) })); }, [setSite, H.seal]);
  const giveBack = (id: string) => change((x) => ({ ...x, sites: without(x.sites, id), gaps: without(x.gaps, id), sag: without(x.sag, id) }));
  const onSize2 = (width: number, target: number) => guard("Sharing out the space…", async () => { const w = await resize(front, source!, work!, width, target); setDraft(w.settings); setWork(w); });
  const onTarget = (w: number) => onSize2(draft!.width_in, w), onWritten = (w: number) => onSize2(w, Math.max(w, Math.round(draft!.target_width_in * (w / draft!.width_in) * 100) / 100));

  // ------------------------------------------------------------------ unsaved work
  const stamp = JSON.stringify([draft, H.value, targetH, keep]), [saved, setSaved] = useState(""), [mark, setMark] = useState(false), dirty = !!an && saved !== "" && saved !== stamp;
  useEffect(() => { if (mark && !busy) { setMark(false); setSaved(stamp); } }, [mark, busy, stamp]);
  const now = { has: !!an && !cropping, open: !!source && (!!an || cropping), dirty: !from && dirty, busy: !!busy, undo: H.canUndo, redo: H.canRedo, name: source?.name ?? "", label: busy, at: at.current };
  useEffect(() => onStatus(now), [JSON.stringify(now)]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (from && work && draft && saved !== "" && !busy && !cropping) onChange?.({ settings: work.settings, work, key, mine, keep, targetH, edited: edited.current }); }, [work, key, mine, keep, targetH, busy]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { const p = all(); if (!from && p && an && !busy && !cropping && saved !== "" && p.source.name !== "Sample line.png") keepOne(p, dirty); }, [stamp, saved, work, busy, cropping]); // eslint-disable-line react-hooks/exhaustive-deps

  // ------------------------------------------------------------------ view and keys
  const fit = useCallback(() => { if (!pane.w || !m) return; const h = Math.max(m.height, targetH * m.ppi), k = Math.min((pane.w - 56) / W, (pane.h - 66) / h); setView({ k, x: -(pane.w - W * k) / 2, y: 6 }); moved.current = false; }, [pane, m, W, targetH]);
  useEffect(() => { if (!moved.current && !drag) fit(); }, [pane, an, mode, W]); // eslint-disable-line react-hooks/exhaustive-deps
  const moveView = useCallback((f: (q: View) => View) => { moved.current = true; setView(f); }, []);
  const onSize = useCallback((w: number, h: number) => setPane((s) => (s.w === w && s.h === h ? s : { w, h })), []);
  const zoom = (f: number) => moveView((v) => { const k = Math.min(12, Math.max(0.01, v.k * f)), ax = -pane.w / 2 - v.x, ay = -v.y; return { k, x: v.x + ax - (ax * k) / v.k, y: v.y + ay - (ay * k) / v.k }; });
  const undo = () => { H.undo(); setPick(null); }, redo = () => { H.redo(); setPick(null); };
  const copy = () => guard("Copying…", async () => { setTip(await copyArtwork(front, source!, work!, state, Math.max(targetH, m!.height_in), W / m!.ppi)); });
  const run = (what: string) => {
    if (busy) return; if (what === "undo") undo(); if (what === "redo") redo();
    if (!an || cropping) return;
    if (what === "recrop") recrop(); if (what === "save" || what === "saveone") saveProject(); if (what === "saveas") saveProject(true); if (what === "export") setExporting(true); if (what === "copy") copy(); if (what === "fit") fit(); if (what === "in") zoom(1.3); if (what === "out") zoom(1 / 1.3);
  };
  useImperativeHandle(ref, () => ({ open: openFile, resume, run, save: saveProject, picked: () => !!pick, take: all }));
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("textarea,select,input:not([type=range]):not([type=checkbox])") || exporting || !shown || document.querySelector("dialog[open]")) return;
      const cmd = e.metaKey || e.ctrlKey;
      if (cmd || !m || cropping) return;
      if (e.key === "Escape") setPick(null); if (e.key === "0") fit(); if (an && "123".includes(e.key) && an.plans[+e.key - 1]) H.set((d) => ({ ...d, key: an.plans[+e.key - 1].key })); if (e.key === "+" || e.key === "=") zoom(1.3); if (e.key === "-") zoom(1 / 1.3);
      if (pick?.type !== "site" || (e.target as HTMLElement).matches("input")) return;
      const q = (e.shiftKey ? 1 : 0.25) * m.nib, L = state.sites[pick.id] ?? 0;
      if (e.key === "ArrowLeft") { e.preventDefault(); setSite(pick.id, L + q, `key-${pick.id}`); } if (e.key === "ArrowRight") { e.preventDefault(); setSite(pick.id, L - q, `key-${pick.id}`); }
      if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); setSite(pick.id, 0); }
    };
    window.addEventListener("keydown", on); return () => window.removeEventListener("keydown", on);
  });
  if (!shown) return null;
  if (!meta || !draft || !an && !cropping) return <div className="app at-crop"><Bar onHome={onHome} say={busy} busy={!!busy}>{menu}</Bar><main className="whole"><p className="wait">{error ?? busy ?? "Opening…"}</p></main></div>;

  // ------------------------------------------------------------------ screen
  const before: PaneSpec = { kind: "original", title: "Before", state, editable: true }, after: PaneSpec = { kind: "adjusted", title: `After, ${plan?.label ?? ""}`, state, editable: true };
  const panes: PaneSpec[] = !an ? [] : mode === "overlay" ? [{ ...after, kind: "overlay", title: "Overlay" }] : mode === "adjusted" ? [after] : mode === "three" ? an.plans.map((p) => ({ kind: "adjusted", title: p.label, state: p.key === key ? state : states[p.key], editable: p.key === key })) : [before, after];
  const grid = mode === "side" ? { gridTemplateColumns: "1fr 1fr" } : { gridTemplateRows: `repeat(${panes.length || 1}, minmax(0, 1fr))` };
  const hint = pick?.type === "site" ? "Drag the white handle to change the length, or use the arrow keys. Delete removes it." : "Click any stroke, or a +, to add a Kashida there. Click a gold dot to change one.";
  const used = Object.values(state.sites).filter((v) => v > 0).length, short = needPx - added > 1.5;
  return (
    <div className={`app ${cropping ? "at-crop" : ""}`}>
      <Bar onHome={onHome} say={busy ?? (cropping ? "Drag a box around the text you want to widen." : note || hint)} busy={!!busy}>
        {menu}
        {!cropping && <>
          <div className="row"><button className="btn icon" aria-label="Undo" title="Undo (Ctrl or ⌘ Z)" disabled={!H.canUndo || !!busy} onClick={undo}>{I.undo}</button><button className="btn icon" aria-label="Redo" title="Redo (Shift and Ctrl or ⌘ Z)" disabled={!H.canRedo || !!busy} onClick={redo}>{I.redo}</button></div>
          <button className="btn" disabled={!an || !!busy} title="Ctrl or ⌘ S" onClick={() => (onSaveAll ? onSaveAll() : saveProject())}>{from ? "Save batch" : "Save"}</button>
          <button className="btn main" disabled={!an || !!busy} title="Ctrl or ⌘ E" onClick={() => setExporting(true)}>{from ? "Export this one…" : "Export…"}</button></>}
      </Bar>

      {cropping ? <main className="whole">{!pageSrc ? <p className="wait">Opening the page…</p> : <Crop src={pageSrc} area={draft.area} multi={meta.pages.length > 1} page={draft.page} pages={meta.pages.length} busy={!!busy} onPage={turnPage} onArea={(a) => choose({ area: a })} onDone={usePart} onBack={an && kept.current ? () => { setDraft(kept.current); setCropping(false); } : undefined} />}</main> : an && m && plan && <>
        <main className="stage">
          <div className="head">
            <div className="title"><h2 className="clip" title={title ?? meta.name}>{title ?? stem(meta.name)}</h2><p className="soft num">{short ? `${((m.width + added) / m.ppi).toFixed(2)} of ${target.toFixed(2)} in reached` : `${used} ${used === 1 ? "Kashida" : "Kashidas"}, the full width is reached`}</p></div>
            {turn}{extra}
            <div className="sizes"><Num id="w0" label="Written width" unit="in" value={draft.width_in} onCommit={onWritten} /><span aria-hidden>→</span><Num id="w1" label="Needed width" unit="in" value={draft.target_width_in} min={draft.width_in} onCommit={onTarget} /></div>
          </div>
          <div className="views"><div className="seg" role="group" aria-label="View">{MODES.map(([k, t]) => <button key={k} aria-pressed={mode === k} onClick={() => setMode(k)}>{t}</button>)}</div>
            <div className="row zoom"><button className="btn icon" aria-label="Zoom out" onClick={() => zoom(1 / 1.3)}>−</button><button className="btn plain num" title="Fit the artwork in the window (0)" onClick={fit}>{Math.round(100 * view.k)} %</button><button className="btn icon" aria-label="Zoom in" onClick={() => zoom(1.3)}>+</button></div></div>
          <div className="panes" style={grid}>{panes.map((p, i) => <Pane key={p.kind + p.title + i} a={an} spec={p} targetPx={targetPx} targetH={Math.max(m.height, targetH * m.ppi)} view={view} setView={moveView} show={show} pick={pick} setPick={setPick} opacity={opacity} previewUrl={src} onPlace={onPlace} onOpen={open} onLength={onLength} onSize={i === 0 ? onSize : undefined} />)}</div>
          {mode === "overlay" && <label className="balance"><span>Before</span><input type="range" aria-label="Overlay balance" min={0} max={1} step={0.02} value={opacity} onChange={(e) => setOpacity(+e.target.value)} /><span>After</span></label>}
          <div className="plans">{an.plans.map((p, no) => { const st = states[p.key], l = compute(m, st), got = Math.min(...m.lines.map((q) => l.added[q.id])), n = Object.values(st.sites).filter((q) => q > 0).length, w = place(m, l, targetPx).W;
            return <button key={p.key} className="plan" aria-pressed={p.key === key} title={`${p.note} (key ${no + 1})`} onClick={() => H.set((d) => ({ ...d, key: p.key }))}><span className="row"><b><i className="num">{no + 1}</i>{p.label}</b><span className="num soft">{((Math.abs(needPx - got) < 1.5 ? targetPx : m.width + got) / m.ppi).toFixed(2)} in</span></span><svg viewBox={`${-w} 0 ${w} ${m.height}`} aria-hidden><Artwork a={an} state={st} targetPx={targetPx} highlight /></svg><span className="row soft"><span>{n} {n === 1 ? "Kashida" : "Kashidas"}</span><span className="num">{needPx > 0 ? `${Math.round((100 * got) / needPx)}% of the width` : "No extra width"}</span></span></button>; })}</div>
        </main>
        <aside className="side" aria-label="Kashidas and settings">
          <Tabs<Tab> label="What the side shows" now={tab} set={tabTo} all={[...(texts ? [["texts", "Texts", texts.count] as [Tab, string, string]] : []), ["kashidas", "Kashidas", `${used} in use`], ["more", "Settings", `${Math.max(targetH, m.height_in).toFixed(2)} in high`]]} />
          {tab === "texts" && texts?.list}
          {tab === "kashidas" && <Inspector model={m} plan={plan} state={state} mine={mine} added={added} needPx={needPx} pick={pick} setPick={setPick} onOpen={open} seal={H.seal} onSite={setSite} onSuggested={giveBack}
          onGap={(id, px) => change((x) => ({ ...x, gaps: { ...x.gaps, [id]: px } }), `gap-${id}`)} onMark={(id, px) => change((x) => ({ ...x, marks: px == null ? without(x.marks, id) : { ...x.marks, [id]: px } }), `mark-${id}`)} onSag={(id, v) => change((x) => ({ ...x, sag: { ...x.sag, [id]: v } }), `sag-${id}`)}
          onClear={() => { change(() => NOTHING); setPick(null); }} onExtended={() => H.set((d) => ({ ...d, key: "extended" }))} onUseWidth={(w) => onTarget(Math.round(w * 100) / 100)} onGapKind={(id, k) => study({ ...draft, gap_kinds: { ...draft.gap_kinds, [id]: k } })} />}
          {tab === "more" && <TextPanel meta={meta} draft={draft} src={src} model={m} busy={!!busy} targetH={targetH} setTargetH={setTargetH} keep={keep} setKeep={setKeep} onWritten={onWritten} onStudy={study} onStraighten={straighten} onCrop={recrop} show={show} setShow={setShow} />}
        </aside>
      </>}
      {busy && <div className="veil" aria-hidden />}
      {error && <div role="alert" className="toast">{error}<button className="link" onClick={() => setError(null)}>Close</button></div>}
      {tip && !error && <div role="status" className="toast calm">{tip}<button className="link" onClick={() => setTip(null)}>Close</button></div>}
      {m && work && source && !cropping && <Export open={exporting} onClose={() => setExporting(false)} source={source} work={work} state={state} targetH={Math.max(targetH, m.height_in)} wIn={W / m.ppi} onCopy={async () => copyArtwork(front, source, work, state, Math.max(targetH, m.height_in), W / m.ppi)} />}
    </div>
  );
});
