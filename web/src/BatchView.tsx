import { memo, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Artwork } from "@/components/Artwork";
import { batch, pageOf, touched, type Choice, type Item, type Snap } from "@/lib/batch";
import { FormatFields, formatOf, tooLarge, useFormat } from "./Export";
import { native, type Given } from "./files";
import { Drop, KINDS } from "./Home";
import { Num, Switch } from "./Panels";

const VERSIONS: [string, string, string][] = [["conservative", "Conservative", "Few and short"], ["balanced", "Balanced", "The usual choice"], ["extended", "Extended", "Reaches the most width"]];
const MODES: [Choice["mode"], string][] = [["percent", "Percent"], ["equal", "All equal"], ["exact", "Exact size"]];
const long = (ms: number) => (ms < 50000 ? "less than a minute" : ms < 90000 ? "about a minute" : `about ${Math.round(ms / 60000)} minutes`);
const say = (n: number, one = "text", many = "texts") => `${n.toLocaleString()} ${n === 1 ? one : many}`;

/** Many texts at once: one list, one set of settings, and everything saved together. */
export default function BatchView({ lead, snap: b, onOpen, onAdd, onSave, exporting, setExporting }: { lead: ReactNode; snap: Snap; onOpen: (id: string) => void; onAdd: (f: Given[]) => void; onSave: (as?: boolean) => Promise<boolean>; exporting: boolean; setExporting: (b: boolean) => void }) {
  const [chosen, setChosen] = useState<Set<string>>(new Set()), [cur, setCur] = useState(-1), last = useRef(-1), box = useRef<HTMLDivElement>(null), [size, setSize] = useState({ w: 0, h: 0, top: 0 });
  const ids = new Set(b.items.filter((i) => chosen.has(i.id)).map((i) => i.id)), n = b.items.length, count = (s: Item["state"]) => b.items.filter((i) => i.state === s).length;
  const ready = count("ready"), failed = count("failed"), looking = count("looking"), open = count("waiting") + count("working") + looking, slim = size.w > 0 && size.w < 800, tiny = slim && size.w < 520, H = tiny ? 130 : slim ? 110 : 76;
  useLayoutEffect(() => { const el = box.current; if (!el) return; const see = () => setSize((s) => (s.w === el.clientWidth && s.h === el.clientHeight && s.top === el.scrollTop ? s : { w: el.clientWidth, h: el.clientHeight, top: el.scrollTop })); see(); const o = new ResizeObserver(see); o.observe(el); el.addEventListener("scroll", see, { passive: true }); return () => { o.disconnect(); el.removeEventListener("scroll", see); }; }, [n > 0]);
  useEffect(() => { if (!b.note) return; const t = setTimeout(() => batch.set({ note: null }), 9000); return () => clearTimeout(t); }, [b.note]);
  useEffect(() => { if (!b.gone) return; const t = setTimeout(() => batch.set({ gone: null }), 12000); return () => clearTimeout(t); }, [b.gone]);

  const pick = (k: number, e: { shiftKey: boolean }) => { const id = b.items[k].id, c = new Set(ids); if (e.shiftKey && last.current >= 0) { const [x, y] = [last.current, k].sort((p, q) => p - q); b.items.slice(x, y + 1).forEach((i) => c.add(i.id)); } else if (!c.delete(id)) c.add(id); last.current = k; setChosen(c); };
  const remove = (r: Set<string>) => { batch.remove(r); setChosen(new Set()); };
  const show = (k: number) => { setCur(k); const el = box.current; if (!el) return; if (k * H < el.scrollTop) el.scrollTop = k * H; if ((k + 1) * H > el.scrollTop + el.clientHeight) el.scrollTop = (k + 1) * H - el.clientHeight; };
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement; if (!n || t.closest("textarea,select,input:not([type=checkbox])") || document.querySelector("dialog[open]") || b.busy) return;
      const go = (f: () => void) => { e.preventDefault(); f(); };
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "a") return go(() => setChosen(new Set(b.items.map((i) => i.id))));
      if (e.metaKey || e.ctrlKey) return;
      if (e.key === "ArrowDown") return go(() => show(Math.min(n - 1, cur + 1))); if (e.key === "ArrowUp") return go(() => show(Math.max(0, cur < 0 ? n - 1 : cur - 1)));
      if (e.key === "Home") return go(() => show(0)); if (e.key === "End") return go(() => show(n - 1));
      if (t.closest("button,input,summary,a") && !t.closest(".brow")) return;
      if (e.key === "Enter" && cur >= 0 && cur < n && !t.closest("button")) return go(() => onOpen(b.items[cur].id)); if (e.key === " " && cur >= 0 && cur < n && !t.closest("button,input")) return go(() => pick(cur, e));
      if (e.key === "Delete" || e.key === "Backspace") return go(() => { const r = ids.size ? ids : cur >= 0 && cur < n ? new Set([b.items[cur].id]) : null; if (r) remove(r); });
      if (e.key === "Escape") setChosen(new Set());
    };
    window.addEventListener("keydown", on); return () => window.removeEventListener("keydown", on);
  });

  const input = <input className="sr" id="more" type="file" multiple accept={KINDS} disabled={!!b.busy} onChange={(e) => { const f = [...(e.target.files ?? [])]; if (f.length) onAdd(f); e.target.value = ""; }} />;
  const top = <header className="top">{lead}<span className="grow" />{n > 0 && <>
    <label className={`btn ${b.busy ? "off" : ""}`}>{input}Add files</label>
    <button className="btn" disabled={!!b.busy || !!b.out} title="Ctrl or ⌘ S" onClick={() => onSave()}>Save batch</button>
    <button className="btn main" disabled={!ready || !!b.busy || !!b.out} title="Ctrl or ⌘ E" onClick={() => setExporting(true)}>{ids.size ? `Export ${ids.size}` : "Export all"}</button></>}</header>;
  const toast = b.problem ? <div role="alert" className="toast">{b.problem}<button className="link" onClick={() => batch.set({ problem: null })}>Close</button></div> : b.gone ? <div role="status" className="toast calm">{say(b.gone.items.length)} removed.<button className="link" onClick={() => batch.bringBack()}>Undo</button></div> : b.note ? <div role="status" className="toast calm">{b.note}<button className="link" onClick={() => batch.set({ note: null })}>Close</button></div> : null;
  if (!n) return <div className="app at-crop">{top}<main className="whole empty"><Drop id="files" many strong busy={!!b.busy} onFiles={onAdd} title={b.busy ?? "Add your files"}>Choose many files, or drop files and folders here. A PDF brings all its pages, and every line becomes a file of its own. You can also open a saved batch.</Drop></main><footer className="foot" />{toast}</div>;

  const from = Math.max(0, Math.floor(size.top / H) - 3), rows = b.items.slice(from, from + Math.ceil((size.h || 700) / H) + 7), widest = batch.widest(), done = n - open;
  return (
    <div className="app at-batch">
      {top}
      <Settings b={b} ids={ids} widest={widest} />
      <main className="list">
        <div className="lbar">
          <label className="row"><input type="checkbox" aria-label="Choose all" checked={ids.size === n} ref={(el) => { if (el) el.indeterminate = ids.size > 0 && ids.size < n; }} onChange={(e) => setChosen(e.target.checked ? new Set(b.items.map((i) => i.id)) : new Set())} /><b>{ids.size ? `${ids.size} chosen` : say(n)}</b></label>
          <span className="soft num" role="status">{ready} ready{failed ? `, ${failed} not read` : ""}{open && !b.running ? `, ${open} waiting` : ""}</span>
          <span className="grow" />
          {ids.size > 0 && <button className="btn" onClick={() => remove(ids)}>Remove</button>}
          {failed > 0 && <button className="btn" onClick={() => batch.retry()}>Try failed again</button>}
          {open > 0 && (b.running ? <button className="btn" onClick={() => batch.pause()}>Pause</button> : <button className="btn main" onClick={() => batch.start()}>Process all</button>)}
          <button className="btn" onClick={() => { if (!b.changed || confirm("Clear the batch? Changes you have not saved will be lost.")) { batch.clear(); setChosen(new Set()); setCur(-1); } }}>Clear batch</button>
        </div>
        {b.running && <div className="progress" role="progressbar" aria-label="Progress" aria-valuemin={0} aria-valuemax={n} aria-valuenow={done}><i style={{ width: `${(100 * done) / n}%` }} /></div>}
        <div className={`items ${tiny ? "slim tiny" : slim ? "slim" : ""}`} ref={box} role="list" aria-label="Texts of the batch"><div style={{ height: n * H }}>{rows.map((i, k) => <Row key={i.id} i={i} n={from + k} y={(from + k) * H} h={H} on={ids.has(i.id)} cur={cur === from + k} common={b.common} widest={widest} onPick={pick} onOpen={(k) => { setCur(k); onOpen(b.items[k].id); }} onRemove={(id) => remove(new Set([id]))} />)}</div></div>
      </main>
      <footer className="foot" role="status"><span className={b.busy || b.running ? "spin" : ""}>{b.busy ?? (b.running ? (looking ? `Finding the lines on ${say(looking, "page", "pages")}…` : `${done} of ${n}${b.left ? `, ${long(b.left)} left` : ""}`) : "Click a text to see it large and change it.")}</span></footer>
      {b.busy && <div className="veil" aria-hidden />}
      {toast}
      <ExportAll open={exporting} onClose={() => setExporting(false)} b={b} ids={ids} />
    </div>
  );
}

function Settings({ b, ids, widest }: { b: Snap; ids: Set<string>; widest: number }) {
  const some = b.items.filter((i) => ids.has(i.id)), c: Choice = { ...b.common, ...(some[0]?.own ?? {}) }, set = (p: Partial<Choice>) => batch.choose(p, ids);
  const first = some[0] ?? b.items.find((i) => i.settings), size = first?.settings ? batch.size(first, widest) : [10, 12.5];
  return (
    <aside className="side l" aria-label="Settings of the batch">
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
    </aside>
  );
}

const Row = memo(function Row({ i, n, y, h, on, cur, common, widest, onPick, onOpen, onRemove }: { i: Item; n: number; y: number; h: number; on: boolean; cur: boolean; common: Choice; widest: number; onPick: (n: number, e: { shiftKey: boolean }) => void; onOpen: (n: number) => void; onRemove: (id: string) => void }) {
  const r = i.state === "ready" ? batch.result(i) : null, m = i.work?.an.model, old = batch.stale(i, widest), l = batch.looks.get(pageOf(i)), a = i.settings?.area ?? [0, 0, 1, 1], got = r && m ? (r.share > 0.995 ? i.work!.an.target_width_in : (m.width + r.got) / m.ppi) : 0;
  const say = i.state === "looking" ? "Finding its lines…" : i.state === "waiting" ? "Waiting" : i.state === "working" ? "Reading…" : i.state === "failed" ? i.error : null, short = r && r.share < 0.985;
  return (
    <div className={`brow ${i.state} ${on ? "on" : ""} ${cur ? "cur" : ""}`} role="listitem" style={{ transform: `translateY(${y}px)`, height: h }} onClick={(e) => { if (!(e.target as HTMLElement).closest("input,.x,label")) onOpen(n); }}>
      <label className="tick"><input type="checkbox" aria-label={`Choose ${i.name}`} checked={on} onClick={(e) => { e.preventDefault(); onPick(n, e); }} onChange={() => {}} /></label>
      <span className="pic">{r && m ? <svg viewBox={`${-r.W} 0 ${r.W} ${m.height}`} aria-hidden><Artwork a={i.work!.an} state={r.state} targetPx={r.targetPx} highlight /></svg>
        : l ? <svg viewBox={`${a[0] * l.w} ${a[1] * l.h} ${(a[2] - a[0]) * l.w} ${(a[3] - a[1]) * l.h}`} aria-hidden><image href={l.url} width={l.w} height={l.h} /></svg> : null}</span>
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
