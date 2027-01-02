import { memo, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Artwork } from "@/components/Artwork";
import { batch, pageOf, touched, type Choice, type Item, type Only, type Snap } from "@/lib/batch";
import { Bar } from "./Bar";
import { FormatFields, formatOf, tooLarge, useFormat } from "./Export";
import { native } from "./files";
import { Num, Switch } from "./Panels";

const VERSIONS: [string, string, string][] = [["conservative", "Conservative", "Few and short"], ["balanced", "Balanced", "The usual choice"], ["extended", "Extended", "Reaches the most width"]];
const MODES: [Choice["mode"], string][] = [["percent", "Percent"], ["equal", "All equal"], ["exact", "Exact size"]];
const long = (ms: number) => (ms < 50000 ? "less than a minute" : ms < 90000 ? "about a minute" : `about ${Math.round(ms / 60000)} minutes`);
const say = (n: number, one = "text", many = "texts") => `${n.toLocaleString()} ${n === 1 ? one : many}`;

const ONLY: [Only, string][] = [["all", "All"], ["short", "Not wide enough"], ["mine", "Changed"], ["failed", "Not read"]];
export type Filter = { only: Only; setOnly: (o: Only) => void };
/** What the list shows, and how many there are of each kind. */
function Filters({ b, only, setOnly }: Filter & { b: Snap }) {
  return <div className="seg" role="group" aria-label="Show">{ONLY.map(([k, t]) => { const n = k === "all" ? b.items.length : b.items.filter((i) => batch.passes(i, k)).length; return (k === "all" || n > 0 || only === k) && <button key={k} aria-pressed={only === k} onClick={() => setOnly(k)}>{t} <span className="num">{n}</span></button>; })}</div>;
}
/** Long lists: only the rows that can be seen are drawn. `H` is the height of one, which may depend on the width there is. */
function useRows(n: number, H: (w: number) => number) {
  const box = useRef<HTMLDivElement>(null), [size, setSize] = useState({ w: 0, h: 0, top: 0 }), h = H(size.w || 1000);
  useLayoutEffect(() => { const el = box.current; if (!el) return; const see = () => setSize((s) => (s.w === el.clientWidth && s.h === el.clientHeight && s.top === el.scrollTop ? s : { w: el.clientWidth, h: el.clientHeight, top: el.scrollTop })); see(); const o = new ResizeObserver(see); o.observe(el); el.addEventListener("scroll", see, { passive: true }); return () => { o.disconnect(); el.removeEventListener("scroll", see); }; }, [n > 0]);
  const show = (k: number) => { const el = box.current; if (!el) return; if (k * h < el.scrollTop) el.scrollTop = k * h; if ((k + 1) * h > el.scrollTop + el.clientHeight) el.scrollTop = (k + 1) * h - el.clientHeight; };
  const from = Math.max(0, Math.min(Math.floor(size.top / h), n - 1) - 3);
  return { box, w: size.w, h, show, from, to: from + Math.ceil((size.h || 700) / h) + 7 };
}

/** What was just done, and the way back. */
export function BatchToast({ b }: { b: Snap }) {
  useEffect(() => { if (!b.note) return; const t = setTimeout(() => batch.set({ note: null }), 9000); return () => clearTimeout(t); }, [b.note]);
  useEffect(() => { if (!b.gone) return; const t = setTimeout(() => batch.set({ gone: null }), 12000); return () => clearTimeout(t); }, [b.gone]);
  return b.problem ? <div role="alert" className="toast">{b.problem}<button className="link" onClick={() => batch.set({ problem: null })}>Close</button></div> : b.gone ? <div role="status" className="toast calm">{say(b.gone.items.length)} removed.<button className="link" onClick={() => batch.bringBack()}>Undo</button></div> : b.note ? <div role="status" className="toast calm">{b.note}<button className="link" onClick={() => batch.set({ note: null })}>Close</button></div> : null;
}

/** The texts of the batch at the side of the one that is open. */
export function Texts({ b, now, only, setOnly, onOpen }: Filter & { b: Snap; now: string; onOpen: (id: string) => void }) {
  const list = only === "all" ? b.items : b.items.filter((i) => i.id === now || batch.passes(i, only)), at = list.findIndex((i) => i.id === now), r = useRows(list.length, () => 84);
  useEffect(() => { if (at >= 0) r.show(at); }, [now, at]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="tab texts" role="tabpanel" aria-label="Texts of the batch">
      <div className="filt"><Filters b={b} only={only} setOnly={setOnly} /></div>
      <div className="items" ref={r.box}><div style={{ height: list.length * r.h }}>{list.slice(r.from, r.to).map((i, k) => <button key={i.id} className={`cell ${i.state}`} aria-current={i.id === now} disabled={i.state === "looking"} title={i.name} style={{ transform: `translateY(${(r.from + k) * r.h}px)`, height: r.h - 8 }} onClick={() => onOpen(i.id)}>
        <Picture i={i} /><span className="row"><span className="clip">{i.name}</span>{i.state === "failed" ? <em>Not read</em> : batch.passes(i, "short") ? <em>{Math.round(100 * batch.result(i)!.share)}%</em> : touched(i) ? <i>Changed</i> : null}</span>
      </button>)}</div></div>
    </div>
  );
}
function Picture({ i }: { i: Item }) {
  const r = i.state === "ready" ? batch.result(i) : null, m = i.work?.an.model, l = batch.looks.get(pageOf(i)), a = i.settings?.area ?? [0, 0, 1, 1];
  return <span className="pic">{r && m ? <svg viewBox={`${-r.W} 0 ${r.W} ${m.height}`} aria-hidden><Artwork a={i.work!.an} state={r.state} targetPx={r.targetPx} highlight /></svg>
    : l ? <svg viewBox={`${a[0] * l.w} ${a[1] * l.h} ${(a[2] - a[0]) * l.w} ${(a[3] - a[1]) * l.h}`} aria-hidden><image href={l.url} width={l.w} height={l.h} /></svg> : null}</span>;
}

/** Many texts at once: one list, one set of settings, and everything saved together. */
export default function BatchView({ onHome, menu, snap: b, only, setOnly, onOpen, onSave, exporting, setExporting }: Filter & { onHome: () => void; menu: ReactNode; snap: Snap; onOpen: (id: string) => void; onSave: (as?: boolean) => Promise<boolean>; exporting: boolean; setExporting: (b: boolean) => void }) {
  const [chosen, setChosen] = useState<Set<string>>(new Set()), [cur, setCur] = useState(-1), last = useRef(-1), list = only === "all" ? b.items : b.items.filter((i) => batch.passes(i, only));
  const ids = new Set(b.items.filter((i) => chosen.has(i.id)).map((i) => i.id)), n = list.length, all = b.items.length, count = (s: Item["state"]) => b.items.filter((i) => i.state === s).length;
  const ready = count("ready"), failed = count("failed"), looking = count("looking"), open = count("waiting") + count("working") + looking, r = useRows(n, (w) => (w < 520 ? 130 : w < 760 ? 110 : 84)), slim = r.w > 0 && r.w < 760, tiny = slim && r.w < 520;

  const pick = (k: number, e: { shiftKey: boolean }) => { const id = list[k].id, c = new Set(ids); if (e.shiftKey && last.current >= 0) { const [x, y] = [last.current, k].sort((p, q) => p - q); list.slice(x, y + 1).forEach((i) => c.add(i.id)); } else if (!c.delete(id)) c.add(id); last.current = k; setChosen(c); };
  const remove = (r: Set<string>) => { batch.remove(r); setChosen(new Set()); };
  const show = (k: number) => { setCur(k); r.show(k); };
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement; if (!n || t.closest("textarea,select,input:not([type=checkbox])") || document.querySelector("dialog[open]") || b.busy) return;
      const go = (f: () => void) => { e.preventDefault(); f(); };
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "a") return go(() => setChosen(new Set(list.map((i) => i.id))));
      if (e.metaKey || e.ctrlKey) return;
      if (e.key === "ArrowDown") return go(() => show(Math.min(n - 1, cur + 1))); if (e.key === "ArrowUp") return go(() => show(Math.max(0, cur < 0 ? n - 1 : cur - 1)));
      if (e.key === "Home") return go(() => show(0)); if (e.key === "End") return go(() => show(n - 1));
      if (t.closest("button,input,summary,a") && !t.closest(".brow")) return;
      if (e.key === "Enter" && cur >= 0 && cur < n && !t.closest("button")) return go(() => onOpen(list[cur].id)); if (e.key === " " && cur >= 0 && cur < n && !t.closest("button,input")) return go(() => pick(cur, e));
      if (e.key === "Delete" || e.key === "Backspace") return go(() => { const gone = ids.size ? ids : cur >= 0 && cur < n ? new Set([list[cur].id]) : null; if (gone) remove(gone); });
      if (e.key === "Escape") setChosen(new Set());
    };
    window.addEventListener("keydown", on); return () => window.removeEventListener("keydown", on);
  });

  const widest = batch.widest(), done = all - open;
  return (
    <div className="app at-batch">
      <Bar onHome={onHome} busy={!!b.busy || b.running} slow={false} say={b.busy ?? (b.running ? (looking ? `Finding the lines on ${say(looking, "page", "pages")}…` : `${done} of ${all}${b.left ? `, ${long(b.left)} left` : ""}`) : `${say(ready)} ready${failed ? `, ${failed} not read` : ""}${open ? `, ${open} waiting` : ""}. Click one to see it large and change it.`)}>
        {menu}
        <button className="btn" disabled={!!b.busy || !!b.out} title="Ctrl or ⌘ S" onClick={() => onSave()}>Save batch</button>
        <button className="btn main" disabled={!ready || !!b.busy || !!b.out} title="Ctrl or ⌘ E" onClick={() => setExporting(true)}>{ids.size ? `Export ${ids.size}…` : "Export all…"}</button>
      </Bar>
      <main className="list">
        <div className="lbar">
          <label className="row"><input type="checkbox" aria-label="Choose all" checked={n > 0 && list.every((i) => ids.has(i.id))} ref={(el) => { if (el) el.indeterminate = ids.size > 0 && !list.every((i) => ids.has(i.id)); }} onChange={(e) => setChosen(e.target.checked ? new Set(list.map((i) => i.id)) : new Set())} />{ids.size > 0 && <b>{ids.size} chosen</b>}</label>
          <Filters b={b} only={only} setOnly={setOnly} />
          <span className="grow" />
          {ids.size > 0 && <button className="btn" onClick={() => remove(ids)}>Remove</button>}
          {failed > 0 && <button className="btn" onClick={() => batch.retry()}>Try failed again</button>}
          {open > 0 && (b.running ? <button className="btn" onClick={() => batch.pause()}>Pause</button> : <button className="btn main" onClick={() => batch.start()}>Process all</button>)}
          <button className="btn" onClick={() => { if (!b.changed || confirm("Clear the batch? Changes you have not saved will be lost.")) { batch.clear(); setChosen(new Set()); setCur(-1); } }}>Clear batch</button>
        </div>
        {b.running && <div className="progress" role="progressbar" aria-label="Progress" aria-valuemin={0} aria-valuemax={all} aria-valuenow={done}><i style={{ width: `${(100 * done) / all}%` }} /></div>}
        <div className={`items ${tiny ? "slim tiny" : slim ? "slim" : ""}`} ref={r.box} role="list" aria-label="Texts of the batch">{n ? <div style={{ height: n * r.h }}>{list.slice(r.from, r.to).map((i, k) => <Row key={i.id} i={i} n={r.from + k} y={(r.from + k) * r.h} h={r.h - 8} on={ids.has(i.id)} cur={cur === r.from + k} common={b.common} widest={widest} onPick={pick} onOpen={(k) => { setCur(k); onOpen(list[k].id); }} onRemove={(id) => remove(new Set([id]))} />)}</div> : <p className="wait">There are none of these.</p>}</div>
      </main>
      <Settings b={b} ids={ids} widest={widest} />
      {b.busy && <div className="veil" aria-hidden />}
      <ExportAll open={exporting} onClose={() => setExporting(false)} b={b} ids={ids} />
    </div>
  );
}

function Settings({ b, ids, widest }: { b: Snap; ids: Set<string>; widest: number }) {
  const some = b.items.filter((i) => ids.has(i.id)), c: Choice = { ...b.common, ...(some[0]?.own ?? {}) }, set = (p: Partial<Choice>) => batch.choose(p, ids);
  const first = some[0] ?? b.items.find((i) => i.settings), size = first?.settings ? batch.size(first, widest) : [10, 12.5];
  return (
    <aside className="side" aria-label="Settings of the batch"><div className="tab">
      <section className="block"><h2>{ids.size ? `For the ${say(ids.size, "chosen text", "chosen texts")}` : "For all texts"}</h2>
        {ids.size > 0 ? some.some((i) => i.own) && <button className="btn" onClick={() => batch.common(ids)}>Use batch settings</button> : <p className="soft">Tick some in the list to give them settings of their own.</p>}
      </section>
      <section className="block"><h2>Width</h2>
        <div className="seg wide" role="group" aria-label="Width">{MODES.map(([k, t]) => <button key={k} aria-pressed={c.mode === k} onClick={() => set(k === "exact" && !c.written ? { mode: k, written: size[0], needed: size[1] } : { mode: k })}>{t}</button>)}</div>
        {c.mode === "percent" && <><Num id="pc" label="Wider by" unit="%" min={0} max={200} value={c.percent} onCommit={(v) => set({ percent: v })} /><p className="soft">Every text grows by this share of its own width.</p></>}
        {c.mode === "equal" && <><Num id="wide" label="Width of every text" unit="in" value={c.wide || widest} onCommit={(v) => set({ wide: v })} />{c.wide > 0 && <button className="link" onClick={() => set({ wide: 0 })}>As wide as the widest ({widest.toFixed(2)} in)</button>}<p className="soft">{c.wide ? "Texts that are wider already stay as they are." : "Now as wide as the widest text. Good for the lines of a poem."}</p></>}
        {c.mode === "exact" && <><div className="two"><Num id="ew" label="Written width" unit="in" value={c.written || size[0]} onCommit={(v) => set({ written: v, needed: Math.max(v, c.needed) })} /><Num id="en" label="Needed width" unit="in" min={c.written} value={c.needed || size[1]} onCommit={(v) => set({ needed: v })} /></div><p className="soft">For texts that were all written at the same size.</p></>}
      </section>
      <section className="block"><h2>Version</h2>
        <div className="choices" role="group" aria-label="Version">{VERSIONS.map(([k, t, d]) => <button key={k} aria-pressed={c.version === k} onClick={() => set({ version: k })}><b>{t}</b><span className="soft">{d}</span></button>)}</div>
      </section>
      {!ids.size && <section className="block"><h2>Pages with several lines</h2>
        <Switch id="split" on={b.split} set={(s) => { if (!b.items.some((i) => i.own || touched(i)) || confirm("Divide the pages anew? What you changed by hand in this batch will be lost.")) batch.setSplit(s); }}>Each line its own file</Switch>
        <p className="soft">{b.split ? "Each line gets the full width, and you can leave out the ones you do not need." : "A page stays together. With many lines on it, less width can be reached."}</p>
      </section>}
    </div></aside>
  );
}

const Row = memo(function Row({ i, n, y, h, on, cur, common, widest, onPick, onOpen, onRemove }: { i: Item; n: number; y: number; h: number; on: boolean; cur: boolean; common: Choice; widest: number; onPick: (n: number, e: { shiftKey: boolean }) => void; onOpen: (n: number) => void; onRemove: (id: string) => void }) {
  const r = i.state === "ready" ? batch.result(i) : null, m = i.work?.an.model, old = batch.stale(i, widest), got = r && m ? (r.share > 0.995 ? i.work!.an.target_width_in : (m.width + r.got) / m.ppi) : 0;
  const say = i.state === "looking" ? "Finding its lines…" : i.state === "waiting" ? "Waiting" : i.state === "working" ? "Reading…" : i.state === "failed" ? i.error : null, short = r && r.share < 0.985;
  return (
    <div className={`brow ${i.state} ${on ? "on" : ""} ${cur ? "cur" : ""}`} role="listitem" style={{ transform: `translateY(${y}px)`, height: h }} onClick={(e) => { if (!(e.target as HTMLElement).closest("input,.x,label")) onOpen(n); }}>
      <label className="tick"><input type="checkbox" aria-label={`Choose ${i.name}`} checked={on} onClick={(e) => { e.preventDefault(); onPick(n, e); }} onChange={() => {}} /></label>
      <Picture i={i} />
      <span className="what"><button className="name clip" title={i.name}>{i.name}</button><span className="tags">{i.own && <i>Own settings</i>}{touched(i) && <i>Own Kashidas</i>}</span></span>
      <span className={`how num ${i.state === "failed" ? "warn-text" : "soft"}`}>{say ?? (old ? "Sharing out the space…" : <><b>{got.toFixed(2)} in</b><span>{r!.count} {r!.count === 1 ? "Kashida" : "Kashidas"}{short ? <em title="Try Extended, or add Kashidas of your own.">{Math.round(100 * r!.share)}% of the width</em> : null}</span></>)}</span>
      {i.state === "failed" && <button className="btn x" onClick={() => batch.retry(new Set([i.id]))}>Try again</button>}
      <button className="btn icon plain x" aria-label={`Remove ${i.name}`} title="Remove" onClick={() => onRemove(i.id)}>×</button>
    </div>
  );
});

function ExportAll({ open, onClose, b, ids }: { open: boolean; onClose: () => void; b: Snap; ids: Set<string> }) {
  const ref = useRef<HTMLDialogElement>(null), [v, set] = useFormat(), [how, setHow] = useState<"folder" | "zip">(native ? "folder" : "zip"), [msg, setMsg] = useState<{ bad: boolean; text: string } | null>(null), [going, setGoing] = useState(false);
  useEffect(() => { const d = ref.current!; if (open && !d.open) { setMsg(null); d.showModal(); } if (!open && d.open) d.close(); }, [open]);
  const list = open ? b.items.filter((i) => i.state === "ready" && (!ids.size || ids.has(i.id))) : [], most = list.reduce<[number, number]>((m, i) => { const [w, t] = batch.size(i), h = Math.max(i.targetH, (w * i.work!.an.model.height) / i.work!.an.model.width); return t * h > m[0] * m[1] ? [t, h] : m; }, [1, 1]), left = b.items.filter((i) => i.state !== "ready" && (!ids.size || ids.has(i.id))).length;
  const run = async () => { setGoing(true); setMsg(null); try { const t = await batch.exportAll(formatOf(v), how, ids); setMsg({ bad: false, text: t ?? "Not saved." }); } catch (e) { setMsg({ bad: true, text: (e as Error).message }); } setGoing(false); };
  return (
    <dialog ref={ref} onClose={onClose} onCancel={(e) => { if (going) e.preventDefault(); }} aria-labelledby="exa"><div className="body">
      <h2 id="exa">Export {say(list.length, "file", "files")}</h2>
      {left > 0 && <p className="soft">{say(left, "text is", "texts are")} not ready and will be left out.</p>}
      <FormatFields v={v} set={set} most={most} one={false} />
      {native && <div className="field"><span>Where</span><div className="seg wide" role="group" aria-label="Where"><button aria-pressed={how === "folder"} onClick={() => setHow("folder")}>In a folder</button><button aria-pressed={how === "zip"} onClick={() => setHow("zip")}>In one ZIP file</button></div></div>}
      {b.out && <div className="progress" role="progressbar" aria-label="Exporting" aria-valuemin={0} aria-valuemax={b.out.of} aria-valuenow={b.out.done}><i style={{ width: `${(100 * b.out.done) / b.out.of}%` }} /></div>}
      {msg && <div className={`note ${msg.bad ? "bad" : "good"}`} role="status">{msg.text}</div>}
      <div className="acts"><span className="grow" />{b.out ? <button className="btn" onClick={() => batch.halt()}>Stop</button> : <button className="btn plain" onClick={onClose}>Close</button>}
        <button className="btn main" disabled={going || !list.length || tooLarge(v, most)} onClick={run}>{b.out ? `${b.out.done} of ${b.out.of}` : native && how === "folder" ? "Choose the folder" : "Save ZIP file"}</button></div>
    </div></dialog>
  );
}
