"""Handwriting -> clean vector outlines.

1. The edge of the ink is located with sub-pixel accuracy (where the darkness crosses the ink
   threshold), at a working size of about 30 px per pen width.
2. Gaps left by a drying pen are closed; the real eyes of letters (feh, meem, heh...) stay open.
3. Sharp points (teeth, dots, the notch where two strokes meet) are found and kept sharp.
4. Between sharp points the edge is smoothed a little and fitted with as few cubic Bezier
   curves as the tolerance allows, joined without kinks.

Nothing is replaced by a font: the curves follow this handwriting, and the distance between
the scan and the curve is measured for every point and reported.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .vector import Contour, Shape

WORK = 30.0                          # px per nib while tracing
RAW = (0.012, 0.030)                 # edge tremble (nibs) of a clean scan and of a grainy photo


@dataclass
class TraceOptions:
    smooth: float = 0.35             # 0 follows every tremor of the edge, 1 irons it out
    close_gaps: bool = True          # fill streaks left by a dry pen or marker
    pure_black: bool = True          # dark neutral ink becomes solid black; coloured ink keeps its colour
    extrema: bool = True             # anchors on the highest, lowest and outermost points, with level handles

    @classmethod
    def from_dict(cls, d: dict | None) -> "TraceOptions":
        return cls(**{k: v for k, v in (d or {}).items() if k in cls.__dataclass_fields__})


# ------------------------------------------------------------------ edge location

def _sample(f, p):
    return cv2.remap(f, p[None, :, 0].astype(np.float32), p[None, :, 1].astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0]


def _outlines(f: np.ndarray, level: float, nib: float, close_gaps: bool):
    """Closed polylines on the iso-line f = level: [(points, is_hole)], grouped by ink blob."""
    m = (f > level).astype(np.uint8)
    cs, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if not cs:
        return []
    gx, gy = cv2.Sobel(f, cv2.CV_32F, 1, 0, ksize=3) / 8, cv2.Sobel(f, cv2.CV_32F, 0, 1, ksize=3) / 8

    def refine(c):
        p = c[:, 0].astype(np.float64)
        q = p.copy()
        for _ in range(3):
            v, dx, dy = _sample(f, q), _sample(gx, q), _sample(gy, q)
            g2 = np.maximum(dx * dx + dy * dy, 1e-5)
            s = (level - v) / g2
            step = np.stack([dx * s, dy * s], 1)
            ln = np.hypot(*step.T)
            q += step * np.minimum(1, 0.8 / np.maximum(ln, 1e-9))[:, None]
        off = np.hypot(*(q - p).T) > 2.2
        q[off] = p[off]
        return q

    groups = []
    for i, c in enumerate(cs):
        if hier[0][i][3] >= 0 or len(c) < 6:
            continue
        a = cv2.contourArea(c)
        if a < 0.05 * nib * nib:
            continue
        parts = [(refine(c), False)]
        j = hier[0][i][2]
        while j >= 0:
            h = cs[j]
            if len(h) >= 6:
                x, y, w, hh = cv2.boundingRect(h)
                hm = np.zeros((hh, w), np.uint8)
                cv2.drawContours(hm, [h - [x, y]], -1, 1, -1)
                sub = np.where(hm > 0, f[y:y + hh, x:x + w], 9)
                sub[m[y:y + hh, x:x + w] > 0] = 9
                area = int((sub < 9).sum())
                # An eye of a letter shows bare paper. A streak of a dry pen is only paler ink.
                bare = float(sub.min()) if area else 1.0
                real = area >= 0.012 * nib * nib and bare < 0.45 * level or area >= 0.35 * nib * nib and bare < 0.8 * level
                if real or not close_gaps and area >= 0.01 * nib * nib:
                    parts.append((refine(h), True))
            j = hier[0][j][0]
        groups.append(parts)
    return groups


# ------------------------------------------------------------------ polyline -> Beziers

def _resample(p, step):
    q = np.vstack([p, p[:1]])
    d = np.hypot(*np.diff(q, axis=0).T)
    keep = np.r_[True, d > 1e-9]
    q = q[keep]; s = np.r_[0, np.cumsum(d[d > 1e-9])]
    n = max(8, int(round(s[-1] / step)))
    t = np.linspace(0, s[-1], n, endpoint=False)
    return np.stack([np.interp(t, s, q[:, 0]), np.interp(t, s, q[:, 1])], 1), s[-1] / n


def _turn(p, w):
    a = p - np.roll(p, w, 0)
    b = np.roll(p, -w, 0) - p
    return np.arctan2(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0], (a * b).sum(1))


def corners(p, h, nib, rough: float = 0.0) -> np.ndarray:
    """Indices of sharp points. A round end also turns a lot, but its turn halves when seen from
    half the distance; the turn of a real corner does not."""
    w = max(3, int(round((0.26 + 0.09 * rough) * nib / h)))
    if len(p) < 4 * w:
        return np.array([], int)
    if rough > 0.05:                              # find the points on a calmer copy of the edge
        k = int(4 * 0.1 * rough * nib / h) + 2
        p = _gauss(np.vstack([p[-k:], p, p[:k]]), 0.1 * rough * nib / h)[k:-k]
    far, near = _turn(p, w), _turn(p, max(2, w // 2))
    a = np.abs(far)
    n = len(p)
    best = np.max([np.roll(a, k) for k in range(-w, w + 1)], axis=0)
    sharp = np.max([np.abs(np.roll(near, k)) for k in range(-2, 3)], axis=0)
    c = np.flatnonzero((a >= best - 1e-12) & (a > np.radians(42 + 10 * rough)) & (sharp > 0.57 * a))
    out = []
    for i in c:                                   # one per place
        if not out or (i - out[-1]) > w * 0.8:
            out.append(int(i))
    if len(out) > 1 and out[0] + n - out[-1] <= w * 0.8:
        out.pop()
    # the true tip is where the fine-scale turn is greatest
    fine = np.abs(_turn(p, max(1, w // 4)))
    k = max(1, w // 3)
    return np.unique([int(max(range(i - k, i + k + 1), key=lambda j: fine[j % n]) % n) for i in out])


def _smooth_open(p, sig):
    """Smoothing of an open run; its two ends stay exactly where they are. The second pass gives
    back what the first took from the curves, so round forms do not shrink."""
    if sig < 0.3 or len(p) < 5:
        return p
    g = _gauss(p, sig)
    return g + _gauss(p - g, sig)


def _gauss(p, sig):
    r = int(3 * sig)
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sig) ** 2); k /= k.sum()
    r2 = min(r, len(p) - 1)
    a = 2 * p[0] - p[r2:0:-1]; b = 2 * p[-1] - p[-2:-r2 - 2:-1]
    q = np.vstack([a, p, b])
    if r2 < r:
        q = np.vstack([np.repeat(q[:1], r - r2, 0), q, np.repeat(q[-1:], r - r2, 0)])
    return np.stack([np.convolve(q[:, i], k, "valid") for i in (0, 1)], 1)


def _unit(v):
    n = np.hypot(*v)
    return v / n if n > 1e-12 else np.array([1.0, 0.0])


def _bez(b, t):
    s = 1 - t
    return (s ** 3)[:, None] * b[0] + (3 * s * s * t)[:, None] * b[1] + (3 * s * t * t)[:, None] * b[2] + (t ** 3)[:, None] * b[3]


SWEEP = 1.2                                        # freedom of one sweep between two extrema, in tolerances
M = 40                                             # points that judge one curve


def _span(p, a, b):
    """M evenly spaced points of the run between each a and b."""
    x = a[:, None] + (b - a)[:, None] * np.linspace(0, 1, M)
    i = np.minimum(x.astype(int), len(p) - 2)
    f = (x - i)[..., None]
    return p[i] * (1 - f) + p[i + 1] * f


def _cubics(q, u1, u2, its):
    """Least-squares cubic for each of K point runs q (K, M, 2) with given end directions.
    Returns control points (K, 4, 2), greatest and mean-square error."""
    K = len(q)
    d = np.sqrt((np.diff(q, axis=1) ** 2).sum(2))
    s = np.concatenate([np.zeros((K, 1)), np.cumsum(d, 1)], 1)
    arc = np.maximum(s[:, -1], 1e-9)
    t = s / arc[:, None]
    p0, p3 = q[:, 0], q[:, -1]
    third = np.hypot(*(p3 - p0).T) / 3
    c12_ = (u1 * u2).sum(1)
    for it in range(its):
        r = 1 - t
        b1, b2 = 3 * r * r * t, 3 * r * t * t
        h0, h3 = r ** 3 + b1, t ** 3 + b2
        res = q - h0[..., None] * p0[:, None] - h3[..., None] * p3[:, None]
        g1, g2 = (res * u1[:, None]).sum(2), (res * u2[:, None]).sum(2)
        c11, c22, c12 = (b1 * b1).sum(1), (b2 * b2).sum(1), (b1 * b2).sum(1) * c12_
        x1, x2 = (b1 * g1).sum(1), (b2 * g2).sum(1)
        det = c11 * c22 - c12 * c12
        det = np.where(np.abs(det) > 1e-9, det, np.inf)
        a1, a2 = (x1 * c22 - x2 * c12) / det, (c11 * x2 - c12 * x1) / det
        bad = ~((a1 > 0.02 * arc) & (a1 < 1.6 * arc) & (a2 > 0.02 * arc) & (a2 < 1.6 * arc))
        a1, a2 = np.where(bad, third, a1), np.where(bad, third, a2)
        c = np.stack([p0, p0 + a1[:, None] * u1, p3 + a2[:, None] * u2, p3], 1)
        e = (r ** 3)[..., None] * c[:, None, 0] + b1[..., None] * c[:, None, 1] + b2[..., None] * c[:, None, 2] + (t ** 3)[..., None] * c[:, None, 3] - q
        if it < its - 1:                           # slide every point to its nearest place on the curve
            d1 = 3 * np.diff(c, axis=1); d2 = 2 * np.diff(d1, axis=1)
            v = (r * r)[..., None] * d1[:, None, 0] + (2 * r * t)[..., None] * d1[:, None, 1] + (t * t)[..., None] * d1[:, None, 2]
            w = r[..., None] * d2[:, None, 0] + t[..., None] * d2[:, None, 1]
            den = (v * v).sum(2) + (e * w).sum(2)
            t = np.clip(t - (e * v).sum(2) / np.where(np.abs(den) > 1e-12, den, 1), 0, 1)
            t[:, 0], t[:, -1] = 0, 1
            t = np.maximum.accumulate(t, 1)
    e2 = (e ** 2).sum(2)
    return c, np.sqrt(e2.max(1)), e2.mean(1)


def _tangents(p, r):
    """Direction of travel at every point, from a parabola through the neighbours up to r away."""
    n = len(p)
    k = np.arange(-r, r + 1)
    i = np.clip(np.arange(n)[:, None] + k, 0, n - 1)
    x = (i - np.arange(n)[:, None]).astype(float)
    w = np.exp(-0.5 * (k / (0.6 * r)) ** 2)
    m = [(w * x ** j).sum(1) for j in range(5)]
    d = np.empty((n, 2))
    M = np.stack([np.stack([m[0], m[1], m[2]], 1), np.stack([m[1], m[2], m[3]], 1), np.stack([m[2], m[3], m[4]], 1)], 1)
    M += np.eye(3) * 1e-9
    for c in (0, 1):
        v = p[i, c]
        rhs = np.stack([(w * v).sum(1), (w * x * v).sum(1), (w * x * x * v).sum(1)], 1)
        d[:, c] = np.linalg.solve(M, rhs[..., None])[:, 1, 0]
    return d / np.maximum(np.hypot(*d.T), 1e-12)[:, None]


# Fitting asks for thousands of small least-squares solutions. The functions below are generators that
# hand out their questions and wait; _solve answers the questions of all strokes together, in one
# array operation. The answers are the same as one at a time.

def _gather(gens):
    """Several generators side by side; returns the list of their results."""
    out, wait = [None] * len(gens), {}

    def step(i, answer):
        try:
            wait[i] = gens[i].send(answer)
        except StopIteration as e:
            out[i] = e.value; wait.pop(i, None)
    for i in range(len(gens)):
        step(i, None)
    while wait:
        asked = list(wait.items())
        answers, k = (yield [q for _, a in asked for q in a]), 0
        for i, a in asked:
            step(i, answers[k:k + len(a)]); k += len(a)
    return out


def _solve(gen, most=6000):
    answers = None
    while True:
        try:
            ask = gen.send(answers)
        except StopIteration as e:
            return e.value
        answers = [None] * len(ask)
        for its in {q[3] for q in ask}:
            todo = [i for i, q in enumerate(ask) if q[3] == its]
            while todo:
                n, rows = 0, 0
                while n < len(todo) and (n == 0 or rows + len(ask[todo[n]][0]) <= most):
                    rows += len(ask[todo[n]][0]); n += 1
                now, todo = todo[:n], todo[n:]
                c, e, r = _cubics(*(np.concatenate([ask[i][j] for i in now]) for j in range(3)), its)
                k = 0
                for i in now:
                    m = len(ask[i][0]); answers[i] = (c[k:k + m], e[k:k + m], r[k:k + m]); k += m


def fit(p, t1, t2, tol, h, nib):
    return _solve(_fit(p, t1, t2, tol, h, nib))


def _fit(p, t1, t2, tol, h, nib):
    """Fewest cubics through an open run of points: each one reaches as far as the tolerance
    allows, then the directions at the joints are tuned so that neighbours agree."""
    n = len(p)
    if n < 4:
        d = np.hypot(*(p[-1] - p[0])) / 3
        return [np.array([p[0], p[0] + d * t1, p[-1] + d * t2, p[-1]])]
    T = _tangents(p, max(2, int(round(0.32 * nib / h))))
    T[0], T[-1] = t1, -t2
    least = max(2, int(round(0.18 * nib / h)))

    def reach(a, ends):
        (_, e, r), = yield [(_span(p, np.full(len(ends), a, float), ends.astype(float)), np.repeat(T[a][None], len(ends), 0), -T[ends], 4)]
        return (e <= tol * 1.5) & (r <= (tol * 0.62) ** 2)

    cut = [0]
    while cut[-1] < n - 1:
        a = cut[-1]
        room = n - 1 - a
        g = np.unique(np.minimum(np.round(np.geomspace(least, max(room, least + 1), 14)).astype(int), room))
        g = g[g > 0]
        ok = np.flatnonzero((yield from reach(a, a + g)))
        lo = g[ok[-1]] if len(ok) else 0
        good = lo
        if lo < room:                              # look closer between the last fit and the next failure
            hi = g[ok[-1] + 1] if len(ok) else g[0]
            f = np.unique(np.linspace(lo, hi, 10).astype(int)[1:-1]); f = f[(f > lo) & (f < hi)]
            if len(f):
                o2 = np.flatnonzero((yield from reach(a, a + f)))
                good = f[o2[-1]] if len(o2) else lo
        good = a + max(good, min(room, least))
        if 0 < n - 1 - good < least:
            good = max(a + 1, n - 1 - least)
        cut.append(int(good))
    if len(cut) > 3 and cut[-1] - cut[-2] < 0.5 * (cut[-2] - cut[-3]):       # share the last two evenly
        m = (cut[-3] + cut[-1]) // 2
        if (yield from reach(cut[-3], np.array([m])))[0] and (yield from reach(m, np.array([cut[-1]])))[0]:
            cut[-2] = m
    C = np.array(cut)
    D = T[C].copy()
    runs = _span(p, C[:-1].astype(float), C[1:].astype(float))
    size = np.diff(C).astype(float)
    turn = lambda v, d: np.stack([v[..., 0] * np.cos(d) - v[..., 1] * np.sin(d), v[..., 0] * np.sin(d) + v[..., 1] * np.cos(d)], -1)
    for span in np.radians((6.0, 2.5)):
        for start in (1, 2):                       # every other joint at once: they do not touch
            j = np.arange(start, len(C) - 1, 2)
            if not len(j):
                continue
            tries = [turn(D[j], d) for d in (-span, 0.0, span)]
            got = yield [(np.concatenate([runs[j - 1], runs[j]]), np.concatenate([D[j - 1], v]), np.concatenate([-v, -D[j + 1]]), 4) for v in tries]
            c = [r[:len(j)] * size[j - 1] + r[len(j):] * size[j] for _, _, r in got]
            den = c[0] - 2 * c[1] + c[2]
            D[j] = turn(D[j], span * np.where(den > 1e-12, np.clip(0.5 * (c[0] - c[2]) / np.where(den > 1e-12, den, 1), -1, 1), 0.0))
    (c, e, _), = yield [(runs, D[:-1], -D[1:], 8)]
    out = []
    for k in range(len(c)):
        if e[k] > 2.2 * tol and C[k + 1] - C[k] > 2 * least:                  # a sharp bend inside: divide it there
            m = (C[k] + C[k + 1]) // 2
            (cc, _, _), = yield [(_span(p, np.array([C[k], m], float), np.array([m, C[k + 1]], float)), np.stack([D[k], T[m]]), np.stack([-T[m], -D[k + 1]]), 6)]
            out += list(cc)
        else:
            out.append(c[k])
    return out


def _turning(segs, nib):
    """Places where smooth curves turn back in x or y: (curve, t, axis, direction), in order.
    Ripples that turn back by less than a fiftieth of a pen width do not count."""
    spots = []
    for i, c in enumerate(segs):
        d = np.diff(c, axis=0)
        for ax in (0, 1):
            a, b, e = d[0, ax] - 2 * d[1, ax] + d[2, ax], 2 * (d[1, ax] - d[0, ax]), d[0, ax]
            for t in np.atleast_1d(np.roots([a, b, e])) if max(abs(a), abs(b)) > 1e-9 else []:
                if abs(t.imag) < 1e-9 and 0 <= t.real < 1:
                    t = float(t.real)
                    p = _bez(c, np.array([t]))[0]
                    v = (1 - t) ** 2 * d[0] + 2 * (1 - t) * t * d[1] + t * t * d[2]
                    spots.append((i, t, ax, np.sign(v[1 - ax]) or 1.0, p))
    spots.sort(key=lambda s: (s[0], s[1]))
    keep = []
    for s in spots:                                # two turns in the same place are a ripple or one rounded tip
        if keep and np.hypot(*(s[4] - keep[-1][4])) < 0.10 * nib:
            continue
        keep.append(s)
    return keep


def _area(segs) -> float:
    """Signed area inside a ring of cubics (exact)."""
    a = 0.0
    for p, q, r, s in segs:
        x = lambda u, v: u.real * v.imag - u.imag * v.real
        a += (6 * x(p, q) + 3 * x(p, r) + x(p, s) + 3 * x(q, r) + 3 * x(q, s) + 6 * x(r, s)) / 20
    return a


def _on_extrema(run, segs, t1, t2, tol, h, nib, loop):
    """Draws a run again with its anchors on the extrema and one sweep from each to the next."""
    spots = _turning(segs, nib)
    if not loop:
        spots = [s for s in spots if min(np.hypot(*(s[4] - run[0])), np.hypot(*(s[4] - run[-1]))) > 0.16 * nib]
    if not spots or loop and len(spots) < 2:
        return segs
    n = len(run) - 1
    at = np.array([int(((run - s[4]) ** 2).sum(1).argmin()) for s in spots])
    if loop: at %= n                               # the loop's last point is its first
    order, gap = np.argsort(at, kind="stable"), max(3, int(0.08 * nib / h))
    keep = []
    for i in order:
        if not keep or at[i] - at[keep[-1]] >= gap:
            keep.append(i)
    if loop and len(keep) > 1 and at[keep[0]] + n - at[keep[-1]] < gap:
        keep.pop()
    if loop and len(keep) < 2:
        return segs
    spots, at = [spots[i] for i in keep], at[keep]
    way = lambda s: np.array([s[3], 0.0]) if s[2] == 1 else np.array([0.0, s[3]])
    marks = [(a, s[4], way(s)) for a, s in zip(at, spots)]
    if loop:
        chain = marks + [(marks[0][0] + n, marks[0][1], marks[0][2])]
        pts = np.vstack([run[:-1], run])
    else:
        chain = [(0, run[0], t1)] + marks + [(len(run) - 1, run[-1], -t2)]
        pts = run
    jobs = []
    for (a, p, u), (b, q, v) in zip(chain, chain[1:]):
        body = pts[a + 1:b]
        gap = max(1, int(0.03 * nib / h))
        if len(body) > 4 * gap: body = body[gap:-gap]
        jobs.append(_fit(_even(np.vstack([p, body, q]), h), u, -v, SWEEP * tol, h, nib))
    return [c for part in (yield from _gather(jobs)) for c in part]


def roughness(polys, nib) -> float:
    """How rough the scanned edges are: 0 = clean scan, 1 = grainy phone photo. Measured as the
    typical distance between an edge and the same edge smoothed over a third of a pen width."""
    r = []
    for p in polys:
        q, h = _resample(p, 0.04 * nib)
        if len(q) < 60:
            continue
        t = np.abs(_turn(q, max(3, int(0.3 * nib / h))))
        w = int(4 * 0.3 * nib / h)
        s = _smooth_open(np.vstack([q[-w:], q, q[:w]]), 0.3 * nib / h)[w:-w]
        e = np.hypot(*(q - s).T)[t < np.radians(40)]
        r.append(e)
    r = np.concatenate(r) if r else np.zeros(1)
    r = float(np.percentile(r, 75) / nib)
    return float(np.clip((r - RAW[0]) / (RAW[1] - RAW[0]), 0, 1.5))


def _line(p):
    c = p.mean(0)
    d = np.linalg.svd(p - c, full_matrices=False)[2][0]
    return c, d if d @ (p[-1] - p[0]) >= 0 else -d


def _rebuild_corner(before, after, tip, nib, h, reach):
    """A scan rounds off every sharp point. Continue both sides to where they meet.
    Returns (corner, points to drop before it, points to drop after it)."""
    cut, far = max(1, int(round(0.10 * nib / h))), max(4, int(round(0.30 * nib / h)))
    if len(before) < cut + 4 or len(after) < cut + 4:
        return tip, 0, 0
    A, B = before[-min(far, len(before)):-cut], after[cut:min(far, len(after))]
    if len(A) < 3 or len(B) < 3:
        return tip, 0, 0
    (ca, da), (cb, db) = _line(A), _line(B)
    det = da[0] * db[1] - da[1] * db[0]
    if abs(det) > np.sin(np.radians(28)):
        d = cb - ca
        k = (d[0] * db[1] - d[1] * db[0]) / det
        x = ca + k * da
        off = np.hypot(*(x - tip))
        if k > 0 and off < 3 * reach * nib:
            return tip + (x - tip) * min(1.0, reach * nib / max(off, 1e-9)), cut, cut
    c2 = max(1, cut // 2)
    return tip, c2, c2


def curve(p, nib, opt: TraceOptions, rough: float = 0.0):
    return _solve(_curve(p, nib, opt, rough))


def _curve(p, nib, opt: TraceOptions, rough: float = 0.0):
    """One closed outline -> cubic segments; returns (segments, distance of the scan to the curve,
    segments of the closest fit, from which letters are recognised)."""
    q, h = _resample(p, 0.04 * nib)
    cor = corners(q, h, nib, rough)
    k = opt.smooth / 0.35                                   # 1 = the default, matched to this scan
    sig = float(np.clip((0.12 + 0.20 * rough) * k, 0.0, 0.5)) * nib / h + 0.01
    tol = float(np.clip((0.030 + 0.030 * rough) * (0.3 + 0.7 * k), 0.008, 0.12)) * nib
    n = len(q)
    if len(cor) == 0:
        # begin on the calmest stretch and treat the outline as one smooth loop
        i0 = int(np.abs(_turn(q, max(3, int(0.4 * nib / h)) if n > 60 else 2)).argmin())
        q = np.roll(q, -i0, 0)
        r = min(n - 1, int(4 * sig) + 4)
        ring = np.vstack([q[-r:], q, q[:r + 1]])
        sm = _smooth_open(ring, sig)[r:r + n + 1]
        t = _unit(np.vstack([sm[1] - sm[-2]])[0])
        first = segs = yield from _fit(sm, t, -t, tol, h, nib)
        if opt.extrema: segs = yield from _on_extrema(sm, segs, t, -t, tol, h, nib, True)
        runs = [(np.vstack([q, q[:1]]), segs)]
    else:
        reach = 0.09 * min(1.0, k)
        ends = list(zip(cor, np.r_[cor[1:], cor[0] + n]))
        raw = [q[np.arange(a, b + 1) % n] for a, b in ends]
        fixed = [_rebuild_corner(raw[i - 1], raw[i], raw[i][0], nib, h, reach) for i in range(len(raw))]
        def one(i, src):
            (c0, _, d0), (c1, d1, _) = fixed[i], fixed[(i + 1) % len(raw)]
            body = src[1 + d0:len(src) - 1 - d1]
            if len(body) < 3:
                body = src[1:-1]
            run = _even(np.vstack([c0, body, c1]), h)
            sm = _smooth_open(run, min(sig, len(run) / 6))
            m = min(len(sm) - 1, max(1, int(0.14 * nib / h)))
            a, b = _unit(sm[m] - sm[0]), _unit(sm[-1 - m] - sm[-1])
            near = segs = yield from _fit(sm, a, b, tol, h, nib)
            if opt.extrema: segs = yield from _on_extrema(sm, segs, a, b, tol, h, nib, False)
            return src, segs, near
        done = yield from _gather([one(i, src) for i, src in enumerate(raw)])
        runs, first = [(src, segs) for src, segs, _ in done], [c for _, _, near in done for c in near]
    first = [tuple(complex(*z) for z in s) for s in first]
    new = [tuple(complex(*z) for z in s) for _, segs in runs for s in segs]
    if abs(_area(new) - _area(first)) > 0.03 * abs(_area(first)) + 0.02 * nib * nib:       # never trade the shape for tidy anchors
        runs = [(np.vstack([src for src, _ in runs]), [np.array([(z.real, z.imag) for z in s]) for s in first])]
    out, dist = [], []
    tt = np.linspace(0, 1, 24)
    for src, segs in runs:
        out += [tuple(complex(*z) for z in s) for s in segs]
        c = np.vstack([_bez(s, tt) for s in segs])
        for i in range(0, len(src), 400):                  # true distance from the scanned edge to the curve
            a = src[i:i + 400]
            d0 = c[:-1]; v = c[1:] - d0; L2 = np.maximum((v * v).sum(1), 1e-12)
            w = np.clip(((a[:, None] - d0) * v).sum(2) / L2, 0, 1)
            dist.append(np.sqrt((((d0 + w[..., None] * v) - a[:, None]) ** 2).sum(2).min(1)))
    return out, np.concatenate(dist), first


def _even(p, h):
    """Evenly spaced points along an open run."""
    s = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
    k = np.r_[True, np.diff(s) > 1e-9]
    s, p = s[k], p[k]
    t = np.linspace(0, s[-1], max(3, int(round(s[-1] / h)) + 1))
    return np.stack([np.interp(t, s, p[:, 0]), np.interp(t, s, p[:, 1])], 1)


# ------------------------------------------------------------------ ink colour

def _palette(cols: list[np.ndarray], areas: list[float], pure_black: bool, paper):
    """Few, exact fill colours: parts written with one ink get one colour. A thin or dry stroke of
    the same ink is paler only because paper shows through, so its colour lies between the two."""
    order = np.argsort(-np.array(areas))
    centres, out = [], [None] * len(cols)
    for i in order:
        c = np.asarray(cols[i], float)
        for g, fill in centres:
            to = paper - g
            t = float(np.clip((c - g) @ to / max(to @ to, 1e-9), 0, 0.6))
            if np.linalg.norm(c - g - t * to) < 30:
                out[i] = fill; break
        else:
            neutral = c.mean() < 135 and np.ptp(c) < 38
            fill = (0, 0, 0) if neutral and pure_black else tuple(int(round(v)) for v in c)
            centres.append((c, fill)); out[i] = fill
    return out


def ornaments(rgb: np.ndarray, paper: np.ndarray, nib: float):
    """Gold and coloured fillings (rosettes, bands): broad coloured areas, unlike anything a pen of
    this width writes. Returns (mask, shapes), each ornament as a few flat colour layers."""
    k = max(1, int(nib / 8))
    s = cv2.resize(rgb, None, fx=1 / k, fy=1 / k, interpolation=cv2.INTER_AREA) if k > 1 else rgb
    n = nib / k
    lab = cv2.cvtColor(cv2.GaussianBlur(s, (0, 0), 1.0), cv2.COLOR_RGB2LAB).astype(np.float32)
    ref = cv2.cvtColor(np.uint8([[paper]]), cv2.COLOR_RGB2LAB)[0, 0].astype(np.float32)
    ref[1:] = np.median(lab[lab[..., 0] >= np.percentile(lab[..., 0], 60)][:, 1:], 0)
    col = (np.hypot(lab[..., 1] - ref[1], lab[..., 2] - ref[2]) > 20).astype(np.uint8)
    el = lambda d: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(3, int(d) | 1),) * 2)
    m = cv2.morphologyEx(cv2.copyMakeBorder(col, 9, 9, 9, 9, cv2.BORDER_CONSTANT), cv2.MORPH_CLOSE, el(0.5 * n))[9:-9, 9:-9]
    m = cv2.dilate(cv2.erode(m, el(1.7 * n)), el(2.1 * n)) & cv2.dilate(m, el(0.3 * n))     # broader than a pen stroke
    c, lb, st, _ = cv2.connectedComponentsWithStats(m)
    mask, shapes = np.zeros(rgb.shape[:2], bool), []
    for i in range(1, c):
        x, y, w, h, a = st[i]
        part = cv2.copyMakeBorder((lb[y:y + h, x:x + w] == i).astype(np.uint8), 1, 1, 1, 1, cv2.BORDER_CONSTANT)
        if a < 9 * n * n or a > 0.5 * m.size or cv2.distanceTransform(part, cv2.DIST_L2, 5).max() < 1.5 * n:
            continue                                                 # coloured writing, however bold, is writing
        solid = np.zeros((h + 6, w + 6), np.uint8)
        cs, _ = cv2.findContours(cv2.copyMakeBorder((lb[y:y + h, x:x + w] == i).astype(np.uint8), 3, 3, 3, 3, cv2.BORDER_CONSTANT), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        cv2.drawContours(solid, cs, -1, 1, -1)
        X, Y, W, H = (x - 3) * k, (y - 3) * k, (w + 6) * k, (h + 6) * k
        px, py = max(0, -X), max(0, -Y)
        whole = cv2.resize(solid.astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)[py:, px:]
        X, Y = X + px, Y + py
        crop = rgb[Y:Y + whole.shape[0], X:X + whole.shape[1]]
        whole = whole[:crop.shape[0], :crop.shape[1]]
        inside = whole > 0.5
        q = cv2.bilateralFilter(crop, 7, 30, 3)
        pts = q[inside].astype(np.float32)
        if len(pts) < 50:
            continue
        cv2.setRNGSeed(1)
        K = 5
        _, _, cen = cv2.kmeans(pts[:: max(1, len(pts) // 20000)], K, None, (3, 30, 0.5), 3, cv2.KMEANS_PP_CENTERS)
        near = np.argmin(((q[..., None, :].astype(np.float32) - cen) ** 2).sum(3), 2)
        order = sorted(range(K), key=lambda j: -int((near[inside] == j).sum()))
        first = True
        for j in order:
            f = whole if first else ((near == j) & inside).astype(np.float32)
            z = float(np.clip(20 / nib, 0.5, 3))
            f = cv2.GaussianBlur(cv2.resize(f, None, fx=z, fy=z, interpolation=cv2.INTER_LINEAR), (0, 0), 1.0)
            f = cv2.copyMakeBorder(f, 3, 3, 3, 3, cv2.BORDER_CONSTANT)
            for parts in _outlines(f, 0.5, nib * z, False):
                cts = [Contour([tuple(complex((v.real - 2.5) / z + X, (v.imag - 2.5) / z + Y) for v in g) for g in curve(p, nib * z, TraceOptions(), 0.2)[0]], True) for p, _ in parts]
                shapes.append(Shape(cts, tuple(int(round(v)) for v in cen[j]), evenodd=True))
            first = False
        mask[Y:Y + whole.shape[0], X:X + whole.shape[1]] |= inside
    return mask, shapes


def trace(rgb: np.ndarray, dark: np.ndarray, level: float, nib: float, opt: TraceOptions, paper=(255, 255, 255)):
    """rgb: colours of the scan; dark: 0..1 darkness. Returns (shapes in scan px, statistics, the
    closest fit of the same shapes, for measuring)."""
    H, W = dark.shape
    z = float(np.clip(WORK / nib, 0.3, 5))
    z = min(z, (70e6 / (H * W)) ** 0.5)
    f = dark.astype(np.float32)
    if z > 1:
        f = cv2.GaussianBlur(f, (0, 0), 0.55)                       # JPEG blocks and scanner noise
        f = cv2.resize(f, None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC)
    elif z < 1:
        f = cv2.resize(f, None, fx=z, fy=z, interpolation=cv2.INTER_AREA)
    zx, zy = f.shape[1] / W, f.shape[0] / H
    n = nib * z
    if opt.close_gaps:
        k = max(3, int(0.09 * n) | 1)
        c = cv2.morphologyEx(f, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        inner = cv2.erode((c > level).astype(np.uint8), np.ones((3, 3), np.uint8), iterations=max(1, int(0.10 * n)))
        f = np.where(inner > 0, np.maximum(f, np.minimum(c, level + 0.25)), f)   # only inside strokes, never at their edge
    pad = 3

    def field(blur):
        g = cv2.GaussianBlur(f, (0, 0), max(0.8, blur * n))
        # A hairline is paler than a full stroke, because its light edges run together. Judge it by its
        # own darkness, so that fine lines keep their weight and do not break. Paper grain is paler
        # still and gets no help, and beside a full stroke nothing changes.
        k = max(3, int(0.34 * n) * 2 + 1)
        peak = cv2.dilate(g, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        peak = cv2.GaussianBlur(peak, (0, 0), 0.08 * n)
        help_ = np.clip((peak - 0.62 * level) / (0.2 * level), 0, 1)
        g = g * (1 + help_ * (1 / np.clip(peak, 0.66, 1.0) - 1))
        return cv2.copyMakeBorder(g, pad, pad, pad, pad, cv2.BORDER_CONSTANT)

    groups = _outlines(field(0.032), level, n, opt.close_gaps)
    big = sorted((g[0][0] for g in groups), key=len, reverse=True)[:40]
    rough = roughness(big, n)
    if rough > 0.1:                                                  # grainy photo: calm the edge first
        groups = _outlines(field(0.032 + 0.085 * rough), level, n, opt.close_gaps)
    shapes, dist, cols, areas, close, keep = [], [], [], [], [], []
    for parts in groups:
        p = parts[0][0]
        x0, y0 = np.maximum(((p.min(0) - pad) / z).astype(int), 0); x1, y1 = ((p.max(0) - pad) / z).astype(int) + 2
        sub, sd = rgb[y0:y1, x0:x1], dark[y0:y1, x0:x1]
        if cv2.contourArea(p.astype(np.float32)) < 1.2 * n * n and np.percentile(sd, 95) < 1.12 * level:
            continue                                                 # a stain or grain of the paper, too pale for ink
        keep.append((parts, sub, sd))
    drawn = iter(_solve(_gather([_curve(p - pad, n, opt, rough) for parts, _, _ in keep for p, _ in parts])))
    for parts, sub, sd in keep:
        cts, raw = [], []
        for p, hole in parts:
            segs, d, first = next(drawn)
            # pixel centres of the enlarged picture -> continuous scan coordinates
            place = lambda c: Contour([tuple(complex((v.real + 0.5) / zx, (v.imag + 0.5) / zy) for v in g) for g in c], True)
            cts.append(place(segs)); raw.append(place(first)); dist.append(d)
        core = sd >= max(level, np.percentile(sd[sd > level], 45) if (sd > level).any() else level)
        cols.append(np.median(sub[core], 0) if core.any() else np.array([0, 0, 0])); areas.append(cv2.contourArea(p.astype(np.float32)))
        shapes.append(Shape(cts, None, evenodd=True)); close.append(Shape(raw, None, evenodd=True))
    for s, r, c in zip(shapes, close, _palette(cols, areas, opt.pure_black, np.asarray(paper, float))):
        s.fill = r.fill = c
    d = np.concatenate(dist) / n if dist else np.zeros(1)
    stats = dict(roughness=rough, outlines=len(shapes), nodes=int(sum(len(c.segs) for s in shapes for c in s.contours)),
                 mean=float(d.mean()), p99=float(np.percentile(d, 99)), max=float(d.max()))
    return shapes, stats, close
