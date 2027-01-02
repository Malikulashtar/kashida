import { useEffect, useRef } from "react";
const mac = /Mac|iPhone|iPad/.test(navigator.userAgent), C = mac ? "⌘" : "Ctrl ", S = mac ? "⇧" : "Shift ";
const ALL: [string, [string, string][]][] = [
  ["Everywhere", [[`${C}S`, "Save"], [`${S}${C}S`, "Save as"], [`${C}E`, "Export"], [`${S}${C}C`, "Copy the artwork"], [`${C}Z`, "Undo"], [`${S}${C}Z`, "Redo"], [`${S}${C}0`, "Start"], [`${S}${C}1`, "Single artwork"], [`${S}${C}2`, "The batch"]]],
  ["On the artwork", [["1 2 3", "Conservative, Balanced, Extended"], ["← →", "Longer or shorter Kashida (Shift for larger steps)"], ["Delete", "Remove the Kashida"], ["Esc", "Let go of it"], ["+ −", "Zoom"], ["0", "Fit in the window"]]],
  ["In a batch", [["↑ ↓", "Move through the list"], ["Enter", "Open the text"], ["Space", "Choose it"], ["Delete", "Remove it from the batch"], ["Page Up, Page Down", "Previous or next text while one is open"], ["Esc", "Back to the batch"]]],
];
export default function Keys({ open, onClose }: { open: boolean; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { const d = ref.current!; if (open && !d.open) d.showModal(); if (!open && d.open) d.close(); }, [open]);
  return <dialog ref={ref} onClose={onClose} aria-labelledby="kt"><div className="body keys"><h2 id="kt">Keyboard shortcuts</h2>
    {ALL.map(([t, k]) => <section key={t}><h3>{t}</h3><dl>{k.map(([a, b]) => <div key={b}><dt><kbd>{a}</kbd></dt><dd>{b}</dd></div>)}</dl></section>)}
    <div className="acts"><span className="grow" /><button className="btn main" onClick={onClose}>Close</button></div></div></dialog>;
}
