import type { EditState, Model, Plan, Site } from "@/lib/types";
import type { Mine } from "@/lib/fit";
import type { Pick } from "./Viewer";

const LEVEL: Record<string, string> = { recommended: "Recommended", neutral: "Acceptable", discouraged: "Less suited", unlisted: "Not listed", forbidden: "Better not" };
const SRC: Record<string, string> = { B06: "Benatia, Elyaakoubi & Lazrek 2006", Afifi: "Fawzi Afifi", Raqim: "Raqim Naskh patterns" };
/** Keeps the letters joined where the colour changes; Safari needs to be told. */
const J = "\u200d";
const Pair = ({ s }: { s: Site }) => (s.extra ? <span className="pair">✎</span> : <span className="pair" lang="ar">{s.right.ar + J}<i>{`${J}ـــ${J}`}</i>{J + s.left.ar}</span>);
const rtl = (a: Site, b: Site) => a.line - b.line || b.x - a.x;

export default function Inspector({ model: m, plan, state, mine, added, needPx, pick, setPick, onSite, onGap, onMark, onSag, onSuggested, onOpen, seal, onClear, onGapKind, onUseWidth, onExtended }: {
  model: Model; plan: Plan; state: EditState; mine: Mine; added: number; needPx: number; pick: Pick; setPick: (p: Pick) => void;
  onSite: (id: string, px: number, key?: string) => void; onGap: (id: string, px: number) => void; onMark: (id: string, px: number | null) => void; onSag: (id: string, v: number) => void;
  /** Gives one place back to the app. */ onSuggested: (id: string) => void; onOpen: (id: string) => void; seal: () => void; onClear: () => void;
  onGapKind: (id: string, k: "word" | "inner") => void; onUseWidth: (inches: number) => void; onExtended: () => void;
}) {
  const inch = (px: number) => (px / m.ppi).toFixed(2), nq = (px: number) => (px / m.nib).toFixed(1);
  // figures describe the line that gained least, because it decides the finished width
  const sum = (xs: { id: string; line: number }[], v: Record<string, number>, line: number) => xs.filter((x) => x.line === line).reduce((t, x) => t + Math.round(v[x.id] ?? 0), 0);
  const per = m.lines.map((l) => { const k = sum(m.sites, state.sites, l.id); return { k, all: k + sum(m.gaps, state.gaps, l.id), n: m.sites.filter((x) => x.line === l.id && state.sites[x.id] > 0).length }; });
  const least = per.reduce((x, y) => (y.all < x.all ? y : x)), kPx = Math.min(least.k, added), full = Math.max(needPx, added, 1);
  const short = needPx - added;
  const site = pick?.type === "site" ? m.sites.find((s) => s.id === pick.id) : null, gap = pick?.type === "gap" ? m.gaps.find((g) => g.id === pick.id) : null, mark = pick?.type === "mark" ? m.marks.find((g) => g.id === pick.id) : null;
  const L = site ? Math.round(state.sites[site.id] ?? 0) : 0, sag = site ? state.sag[site.id] ?? 1 : 1;
  const used = m.sites.filter((s) => state.sites[s.id] > 0).sort(rtl), free = m.sites.filter((s) => !(state.sites[s.id] > 0) && !s.locked && !s.extra).sort((a, b) => b.score - a.score);
  const own = Object.keys(mine.sites).length + Object.keys(mine.gaps).length;
  const Label = ({ name, value }: { name: string; value: string }) => <span className="row"><span>{name}</span><span className="num">{value}</span></span>;

  return (
    <div className="tab" role="tabpanel" aria-label="Kashidas">
      {site && <section className="block" aria-live="polite">
        <header><h2 className="pick"><span><Pair s={site} /></span>{site.extra ? "Your own place" : L > 0 ? "Kashida" : "Possible Kashida"}</h2><button className="link" onClick={() => setPick(null)}>Done</button></header>
        <label className="field"><Label name="Length" value={`${nq(L)} nuqtas, ${inch(L)} in`} />
          <input id="length" type="range" min={0} max={Math.round(Math.max(14, site.limit * 1.6) * m.nib)} step={1} value={L} onChange={(e) => onSite(site.id, +e.target.value, `len-${site.id}`)} onPointerUp={seal} /></label>
        {!site.extra && L > 0 && L / m.nib > site.limit * 1.27 && <div className="note warn">Longer than advised here. The natural limit is about {site.limit.toFixed(1)} nuqtas.</div>}
        {L > 0 && <label className="field"><Label name="Curve" value={sag < 0.35 ? "nearly straight" : sag > 1.4 ? "deep" : "as in this hand"} /><input id="curve" type="range" min={0} max={2} step={0.05} value={sag} onChange={(e) => onSag(site.id, +e.target.value)} onPointerUp={seal} /></label>}
        <div className="row wrap">
          {L > 0 ? <button className="btn small" onClick={() => onSite(site.id, 0)}>Remove Kashida</button> : <button className="btn small main" onClick={() => onOpen(site.id)}>Add Kashida</button>}
          {!site.extra && site.id in mine.sites && <button className="btn small" onClick={() => onSuggested(site.id)}>Let the app decide</button>}
        </div>
        {!site.extra && <><dl className="kv"><dt>Naskh rule</dt><dd><span className={`dot ${site.level}`} />{LEVEL[site.level]}</dd><dt>Advised limit</dt><dd className="num">{site.limit.toFixed(1)} nuqtas</dd></dl>
          {site.uncertain && <div className="note info">The letters here are hard to tell apart by shape. Check this one yourself, or type the text under “Settings”.</div>}
          <ul className="why">{site.reasons.map((r, i) => <li key={i} className={r.ok ? "ok" : ""}>{r.text}{SRC[r.source] && <span className="soft"> {SRC[r.source]}.</span>}</li>)}</ul></>}
      </section>}

      {gap && <section className="block">
        <header><h2>{gap.kind === "word" ? "Word space" : "Break inside a word"}</h2><button className="link" onClick={() => setPick(null)}>Done</button></header>
        <label className="field"><Label name="Added space" value={`${nq(state.gaps[gap.id] ?? 0)} nuqtas, ${inch(state.gaps[gap.id] ?? 0)} in`} />
          <input type="range" min={0} max={Math.round(5 * m.nib)} step={1} value={state.gaps[gap.id] ?? 0} onChange={(e) => onGap(gap.id, +e.target.value)} onPointerUp={seal} /></label>
        {gap.id in mine.gaps && <button className="btn small" onClick={() => onSuggested(gap.id)}>Let the app decide</button>}
        <button className="link" onClick={() => onGapKind(gap.id, gap.kind === "word" ? "inner" : "word")}>{gap.kind === "word" ? "This is inside one word" : "This separates two words"}</button>
      </section>}

      {mark && <section className="block">
        <header><h2>Dot or mark</h2><button className="link" onClick={() => setPick(null)}>Done</button></header>
        <label className="field"><Label name="Move sideways" value={`${nq(state.marks[mark.id] ?? 0)} nuqtas`} />
          <input type="range" min={Math.round(-6 * m.nib)} max={Math.round(6 * m.nib)} step={1} value={state.marks[mark.id] ?? 0} onChange={(e) => onMark(mark.id, +e.target.value)} onPointerUp={seal} /></label>
        <button className="btn small" onClick={() => onMark(mark.id, null)}>Reset</button>
      </section>}

      {!site && !gap && !mark && <section className="block add"><h2>Add a Kashida yourself</h2><p>Click any <b>+</b>, or any stroke of a letter. The Kashida opens right there.</p></section>}

      <section className="block">
        <h2>Width gained{m.lines.length > 1 ? " (narrowest line)" : ""}</h2>
        <div><span className="big num">{inch(Math.abs(short) < 1.5 ? needPx : added)} in</span> <span className="soft num">of {inch(needPx)} in</span></div>
        <div className="bar" aria-hidden><i className="k" style={{ width: `${(100 * kPx) / full}%` }} /><i className="s" style={{ width: `${(100 * (added - kPx)) / full}%` }} /></div>
        <dl className="kv num"><dt>From Kashidas ({least.n})</dt><dd>{inch(kPx)} in</dd><dt>From word spaces</dt><dd>{inch(added - kPx)} in</dd></dl>
        {short > 1.5 && <div className="note warn" role="status"><span>The canvas is {inch(short)} in wider than the writing. Add a Kashida, or:</span>
          {plan.key !== "extended" && <button className="link" onClick={onExtended}>Try the Extended version</button>}
          <button className="link" onClick={() => onUseWidth((m.width + added) / m.ppi)}>Set the width to {((m.width + added) / m.ppi).toFixed(2)} in</button></div>}
        {short < -1.5 && <div className="note warn" role="status"><span>The writing is {inch(-short)} in wider than you asked for. Shorten a Kashida, or:</span><button className="link" onClick={() => onUseWidth((m.width + added) / m.ppi)}>Set the width to {((m.width + added) / m.ppi).toFixed(2)} in</button></div>}
      </section>

      <section className="block">
        <header><h2>Kashidas in use</h2>{own > 0 && <button className="link" onClick={onClear}>Undo all my changes</button>}</header>
        {used.length === 0 && <p className="soft">None yet.</p>}
        <ul className="list">{used.map((s) => <li key={s.id}><button className="item" aria-current={pick?.id === s.id} onClick={() => setPick({ type: "site", id: s.id })}><Pair s={s} /><span>{s.id in mine.sites ? <><span className="dot own" />{s.extra ? "Your own place" : "Set by you"}</> : <><span className={`dot ${s.level}`} />{LEVEL[s.level]}{s.uncertain ? ", check" : ""}</>}</span><span className="num">{nq(state.sites[s.id])}</span></button></li>)}</ul>
      </section>
      {free.length > 0 && <section className="block" style={{ border: 0 }}>
        <h2>Other places found</h2>
        <ul className="list">{free.map((s) => <li key={s.id}><button className="item" aria-label={`Add a Kashida at ${s.right.ar} ${s.left.ar}`} onClick={() => onOpen(s.id)}><Pair s={s} /><span><span className={`dot ${s.level}`} />{LEVEL[s.level]}</span><span className="plus" aria-hidden>+</span></button></li>)}</ul>
      </section>}
    </div>
  );
}
