import { describe, expect, it } from "vitest";
import { combine, NOTHING, type Mine } from "../src/lib/fit";
import type { EditState, Model } from "../src/lib/types";

const site = (id: string, line = 0, limit = 6, more = {}) => ({ id, line, limit, ...more }), gap = (id: string, line = 0) => ({ id, line });
const model = (sites: object[], gaps: object[], lines = 1) => ({ nib: 20, sites, gaps, lines: Array.from({ length: lines }, (_, id) => ({ id })) }) as unknown as Model;
const plan = (sites: Record<string, number>, gaps: Record<string, number> = {}): EditState => ({ sites, gaps, marks: {}, sag: {} }), mine = (sites: Record<string, number>, gaps = {}): Mine => ({ ...NOTHING, sites, gaps });
const total = (s: EditState) => [...Object.values(s.sites), ...Object.values(s.gaps)].reduce((a, b) => a + b, 0);

describe("own choices inside a suggestion", () => {
  const m = model([site("a"), site("b"), site("c"), site("x", 0, 0)], [gap("g"), gap("h")]), p = plan({ a: 90, b: 60 }, { g: 15, h: 15 });
  it("changes nothing when nothing was set by hand", () => expect(combine(m, p, NOTHING, 180, true)).toMatchObject({ sites: p.sites, gaps: p.gaps }));
  it("keeps the width to the pixel and never touches what was set by hand", () => {
    for (const L of [10, 41, 60, 77, 100, 150]) { const s = combine(m, p, mine({ x: L }), 180, true); expect(s.sites.x).toBe(L); expect(total(s)).toBe(180); expect(Math.min(...Object.values(s.sites), ...Object.values(s.gaps))).toBeGreaterThanOrEqual(0); }
  });
  it("never comes out wider than needed when that falls between two pixels", () => { for (const need of [180.2, 180.5, 180.99]) expect(total(combine(m, p, mine({ x: 50 }), need, true))).toBe(180); });
  it("leaves out Kashidas that would become stubs", () => { const s = combine(m, p, mine({ x: 150 }), 180, true); for (const k of ["a", "b"]) expect(s.sites[k] === 0 || s.sites[k] >= 18).toBe(true); });
  it("lets the others grow after a removal, up to their natural limit", () => { const s = combine(m, p, mine({ a: 0 }), 180, true); expect(s.sites.a).toBe(0); expect(s.sites.b).toBeGreaterThan(60); expect(s.sites.b).toBeLessThanOrEqual(120); expect(total(s)).toBe(180); });
  it("goes over the width when the hand-made ones alone are longer", () => { const s = combine(m, p, mine({ x: 250 }), 180, true); expect(total(s)).toBe(250); });
  it("leaves the suggestion alone when the width is not kept", () => { const s = combine(m, p, mine({ x: 50 }), 180, false); expect(s.sites).toEqual({ a: 90, b: 60, x: 50 }); });
  it("ignores places that no longer exist and lines that were not touched", () => {
    const two = model([site("a"), site("b", 1), site("c", 1, 6, { locked: true })], [], 2), s = combine(two, plan({ a: 100, b: 100 }), mine({ b: 40, c: 30, gone: 70 }), 100, true);
    expect(s.sites).toEqual({ a: 100, b: 40 });
  });
});
