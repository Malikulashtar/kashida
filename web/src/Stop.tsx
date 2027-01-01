import { useEffect, useState } from "react";
import { front } from "./engine";
/** Appears only when something takes unusually long. */
export default function Stop({ on }: { on: boolean }) {
  const [late, setLate] = useState(false);
  useEffect(() => { setLate(false); if (!on) return; const t = setTimeout(() => setLate(true), 12000); return () => clearTimeout(t); }, [on]);
  return late && front.canStop ? <span className="late">This is taking long. <button type="button" className="link" onClick={() => front.restart("Stopped. Your work is still here.")}>Stop</button></span> : null;
}
