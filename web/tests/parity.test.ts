import { describe, expect, it } from "vitest";
import cases from "./kashida.fixture.json";
import { edges } from "../src/lib/kashida";

describe("browser preview matches the server's stroke", () => {
  it.each(cases)("L = $L, curve $curve", (c) => {
    const f = edges(c.zone, c.L, c.nib, c.hand, c.curve);
    c.u.forEach((u, i) => { const [t, b] = f(u); expect(t).toBeCloseTo(c.top[i], 5); expect(b).toBeCloseTo(c.bot[i], 5); });
  });
});
