import { useEffect, useRef, useState, type ReactNode } from "react";
import Stop from "./Stop";

/** The bar at the top of every screen: the name, what is going on, and what can be done. */
export function Bar({ onHome, say, busy, slow, children }: { onHome?: () => void; say: ReactNode; busy: boolean; slow?: boolean; children?: ReactNode }) {
  return (
    <header className="top">
      <button className="home" title="Start" disabled={!onHome} onClick={onHome}><b>Kashida</b><span className="mark" lang="ar" aria-hidden>كشيدة</span></button>
      <span className="say" role="status"><span className={busy ? "spin" : ""}>{say}</span><Stop on={slow ?? busy} /></span>
      {children}
    </header>
  );
}

export type Entry = { text: string; run: () => void; off?: boolean; hint?: string } | null;
/** A button with a list under it. Null draws a line. */
export function Menu({ label, title, items }: { label: string; title: string; items: Entry[] }) {
  const [open, setOpen] = useState(false), box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: Event) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => {
      const all = [...box.current!.querySelectorAll<HTMLButtonElement>("[role=menuitem]:not(:disabled)")], n = all.indexOf(document.activeElement as HTMLButtonElement);
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); setOpen(false); box.current!.querySelector("button")!.focus(); }
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); e.stopPropagation(); all[(n + (e.key === "ArrowDown" ? 1 : n < 0 ? 0 : -1) + all.length) % all.length]?.focus(); }
    };
    window.addEventListener("pointerdown", away, true); window.addEventListener("keydown", key, true);
    return () => { window.removeEventListener("pointerdown", away, true); window.removeEventListener("keydown", key, true); };
  }, [open]);
  return (
    <div className="menu" ref={box}>
      <button className="btn" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>{label}</button>
      {open && <div className="drop-down" role="menu" aria-label={label}><p className="soft clip" title={title}>{title}</p>{items.map((i, n) => i ? <button key={n} role="menuitem" disabled={i.off} title={i.hint} onClick={() => { setOpen(false); i.run(); }}>{i.text}</button> : <hr key={n} />)}</div>}
    </div>
  );
}

/** Tabs with a small line under each name, as on the cards of an index. */
export function Tabs<T extends string>({ all, now, set, label }: { all: [T, string, string][]; now: T; set: (t: T) => void; label: string }) {
  return <div className="sidetabs" role="tablist" aria-label={label}>{all.map(([k, t, d]) => <button key={k} role="tab" aria-selected={now === k} onClick={() => set(k)}><b>{t}</b><small className="num">{d}</small></button>)}</div>;
}
