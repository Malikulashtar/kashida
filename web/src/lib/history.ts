import { useCallback, useRef, useState } from "react";

/** Undo / redo. Edits with the same key in quick succession (a slider drag) become one step. */
export function useHistory<T>(initial: T) {
  const [h, setH] = useState<{ past: T[]; now: T; next: T[] }>({ past: [], now: initial, next: [] });
  const last = useRef<{ key: string; t: number }>({ key: "", t: 0 });
  const set = useCallback((f: (v: T) => T, key = "") => {
    const t = Date.now(), merge = key !== "" && key === last.current.key && t - last.current.t < 900;
    last.current = { key, t };
    setH((s) => { const v = f(s.now); return v === s.now ? s : { past: merge ? s.past : [...s.past.slice(-199), s.now], now: v, next: [] }; });
  }, []);
  const seal = useCallback(() => { last.current = { key: "", t: 0 }; }, []);
  const undo = useCallback(() => { seal(); setH((s) => (s.past.length ? { past: s.past.slice(0, -1), now: s.past.at(-1)!, next: [s.now, ...s.next] } : s)); }, [seal]);
  const redo = useCallback(() => { seal(); setH((s) => (s.next.length ? { past: [...s.past, s.now], now: s.next[0], next: s.next.slice(1) } : s)); }, [seal]);
  const reset = useCallback((v: T) => { seal(); setH({ past: [], now: v, next: [] }); }, [seal]);
  return { value: h.now, set, seal, undo, redo, reset, canUndo: h.past.length > 0, canRedo: h.next.length > 0 };
}
