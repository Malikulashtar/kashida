/** Port of backend/app/core/kashida.py. tests/parity.test.ts checks both against the same fixture. */
export const DEEP = 1.2, REACH = 4.0, TURN = 0.8, FOOT = 0.45, FADE = 0.15, STEPS = 14;
export type Zone = { right: number; left: number; len: number; top: number[]; bot: number[]; mid: number; corner_right: boolean; corner_left: boolean; weight: number };

const clip = (v: number, a: number, b: number) => Math.min(b, Math.max(a, v));
const smooth = (t: number) => { t = clip(t, 0, 1); return t * t * (3 - 2 * t); };
const linspace = (a: number, b: number, n: number) => Array.from({ length: n }, (_, i) => a + ((b - a) * i) / (n - 1));

/** Depth of a bowl of this span, both in nuqta. */
export const depth = (span: number) => DEEP * (1 - Math.exp(-Math.max(span, 0) / REACH));

/** Value at u of samples spaced evenly over 0..S. */
function at(v: number[], S: number, u: number) {
  const q = clip((u / S) * (v.length - 1), 0, v.length - 1), i = Math.min(Math.floor(q), v.length - 2);
  return v[i] + (v[i + 1] - v[i]) * (q - i);
}
const gradient = (v: number[], h: number) => v.map((_, i) => i === 0 ? (v[1] - v[0]) / h : i === v.length - 1 ? (v[i] - v[i - 1]) / h : (v[i + 1] - v[i - 1]) / (2 * h));

/** Path of the pen for an added length L, as a function of the distance from its right end. b: the path in the original. */
function hung(z: Zone, b: number[], nib: number, L: number, hand: number, curve: number): (u: number) => number {
  const S = z.len, gb = gradient(b, S / (b.length - 1)), l = L / nib, lean = 1 - Math.exp(-l / 1.5), upright = !z.corner_left;
  const target = (p: number, q: number): [number, number, number] => {
    const yp = at(b, S, p), yq = at(b, S, q);
    let sum = 0;
    for (const a of linspace(p, q, 25)) sum += at(b, S, a) - (yp + ((yq - yp) * (a - p)) / Math.max(q - p, 1e-9));
    const own = (1.5 * (sum / 25)) / nib, s0 = (q - p) / nib;
    const full = Math.max(hand * depth(s0 + l), own + hand * (depth(s0 + l) - depth(s0)));
    return [(own + (full - own) * lean) * curve * nib, yp, yq];
  };
  const fadeOf = (s: number) => Math.min(FADE * s, 0.9 * nib);
  const left = (d: number, s: number, foot: number) => (4 * (1 - 0.49 * foot) * d + foot * d * (s / fadeOf(s) - 1)) / s;
  const P = z.corner_right ? [0] : linspace(0, 0.42 * S, STEPS), Q = upright ? linspace(S, 0.58 * S, STEPS) : [S];
  let p = P[0], q = Q[0];
  if (P.length > 1 || Q.length > 1) {
    let W = 0, wp = 0, wq = 0;
    for (const a of P) for (const c of Q) {
      const [d, yp, yq] = target(a, c), s = c - a + L, k = (yq - yp) / s;
      let e = 0.02 * ((a / nib) ** 2 + ((S - c) / nib) ** 2);
      if (P.length > 1) e += (at(gb, S, a) - (k + (4 * d) / s)) ** 2;
      if (upright) e += (at(gb, S, c) - (k - left(d, s, FOOT))) ** 2;
      const w = Math.exp(-e / 0.004) + 1e-12 * Math.exp(-e);
      W += w; wp += w * a; wq += w * c;
    }
    p = wp / W; q = wq / W;
  }
  const [d, yp, yq] = target(p, q), s = q - p + L, k = (yq - yp) / s, tau = fadeOf(s);
  const ep = at(gb, S, p), eq = at(gb, S, q);
  const foot = upright && d > 1e-9 ? clip((((k - eq) * s) / d - 4) / (s / tau - 1 - 4 * 0.49), 0, 0.6) : 0;
  const body = (1 - 0.49 * foot) * d, f = foot * d, r = (4 * body) / s, gr = k + r + f / s;
  const mp = z.corner_right ? gr : ep + TURN * (gr - ep), mq = k - left(d, s, foot), bp = mp - f / s, bq = k - r;
  const h = d > 1e-9 ? clip((8 * body) / 3 / Math.max((bp - k) * s + r * s, 1e-9), 0.18, 0.46) : 1 / 3;
  const X: number[] = [], Y: number[] = [];
  for (const t of linspace(0, 1, 121)) {
    const v = 1 - t;
    X.push(p + s * (3 * v * v * t * h + 3 * v * t * t * (1 - h) + t ** 3));
    Y.push(yp * (v ** 3 + 3 * v * v * t) + yq * (3 * v * t * t + t ** 3) + 3 * v * v * t * bp * h * s - 3 * v * t * t * bq * h * s);
  }
  const e = Math.min(1.6 * nib, 0.35 * s), all = 1 - Math.exp(-s / tau);
  return (u) => {
    if (u < p) return at(b, S, u);
    if (u > q + L) return at(b, S, u - L);
    let i = 0, j = X.length - 1;
    while (j - i > 1) { const m = (i + j) >> 1; if (X[m] <= u) i = m; else j = m; }
    let y = u >= X[X.length - 1] ? Y[Y.length - 1] : Y[i] + ((Y[j] - Y[i]) * (u - X[i])) / (X[j] - X[i]);
    const c = clip(q + L - u, 0, s);
    y += f * (1 - Math.exp(-c / tau) - (c / s) * all);
    if (!z.corner_right) { const a = clip((u - p) / e, 0, 1); y += (ep - mp) * e * a * (1 - a) ** 2; }
    if (upright) { const a = clip((q + L - u) / e, 0, 1); y -= (eq - mq) * e * a * (1 - a) ** 2; }
    return y;
  };
}

/** Upper and lower edge of a connection opened by L, for distances u (0..len + L) from its right end. */
export function edges(z: Zone, L: number, nib: number, hand = 1, curve = 1): (u: number) => [number, number] {
  const S = z.len, S1 = S + L, t0 = z.top, b0 = z.bot;
  if (L <= 0) return (u) => [at(t0, S, u), at(b0, S, u)];
  const m = z.mid, w = 0.7 * Math.min(m, S - m), thin = at(b0, S, m) - at(t0, S, m);
  const near = (a: number) => { const d = w - Math.abs(a - m); return d <= 0 ? 0 : (d * d) / (4 * w); };
  const lo = (a: number) => Math.min(a, m) - near(a), hi = (a: number) => Math.max(a, m) + near(a);
  const path = b0.map((b, i) => (((S * i) / (b0.length - 1) < m ? z.corner_right : z.corner_left) ? b : b - (b - t0[i] - thin) / 2));
  const B = hung(z, path, nib, L, hand, curve), fade = Math.exp(-(L / nib) / 1.2), B0 = fade > 1e-3 ? hung(z, path, nib, 0, hand, curve) : null;
  const e = 0.3 * nib, swell = z.weight - thin, much = Math.min(1, L / (3 * nib));
  const stroke = (u: number): [number, number] => {
    const f = clip(lo(u) + hi(u - L) - m, 0, S);
    let c = B(u);
    if (B0) c += fade * (at(path, S, (u * S) / S1) - B0((u * S) / S1));
    const move = c - at(path, S, f);
    return [at(t0, S, f) + move * smooth(u / e) * smooth((S1 - u) / e) - swell * smooth(Math.min(u, S1 - u) / (0.45 * S1)) * much, at(b0, S, f) + move];
  };
  // beside a tooth the inner edge only runs down into the bowl: no notch at its root
  const n = Math.min(0.6 * nib, 0.3 * S1), g = linspace(0, n, 25);
  const clean = (at0: (d: number) => number) => {
    const y = g.map((d) => stroke(at0(d))[0]), y0 = y[0];
    for (let i = y.length - 2; i >= 0; i--) y[i] = Math.min(y[i], y[i + 1]);
    return y.map((v) => Math.max(v, y0));
  };
  const R = z.corner_right ? clean((d) => d) : null, Q = z.corner_left ? clean((d) => S1 - d) : null;
  return (u) => {
    const v = stroke(u);
    if (R && u < n) v[0] = at(R, n, u);
    if (Q && S1 - u < n) v[0] = at(Q, n, S1 - u);
    return v;
  };
}

/** Both edges of an opened connection as points, right to left; x is the distance from its right end. */
export function bowl(z: Zone, L: number, nib: number, hand: number, curve: number): { u: number; t: number; b: number }[] {
  const S = z.len + L, n = Math.ceil(S / (0.06 * nib)), f = edges(z, L, nib, hand, curve);
  return Array.from({ length: n + 1 }, (_, i) => { const u = (S * i) / n, [t, b] = f(u); return { u, t, b }; });
}
