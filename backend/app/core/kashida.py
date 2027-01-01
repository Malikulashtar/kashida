"""The shape of a lengthened Kashida: one bowl from letter to letter.

A straight piece set into a join looks like a splint, so nothing is inserted. The whole
connecting stroke, from where it leaves the right letter to where it enters the left one,
is drawn again at its new length, as a scribe would.

Measured on 951 joins in 36 pages of modern Naskh handwriting:
  * the underside of every connection, short or long, is a parabola hung between the letters;
  * its depth under the line from end to end grows with the span S (nuqta) as
    DEEP * (1 - exp(-S / REACH));
  * the stroke keeps its own thickness in the middle and swells where it enters the next letter.

What is kept from this artwork: both ends with their direction, the way the stroke thickens
into each letter, and how deep this hand bends its joins.

web/src/lib/kashida.ts is a line-by-line port; tests compare the two.
"""
from __future__ import annotations

import numpy as np

DEEP, REACH = 1.2, 4.0
TURN = 0.8                           # how far the pen turns from a letter's direction into the bowl's
FOOT, FADE = 0.45, 0.15              # round foot before an upright letter: usual share of the depth, length in spans
STEPS = 14                           # contact points tried on each side


def depth(span: float) -> float:
    """Depth of a bowl of this span, both in nuqta."""
    return DEEP * (1 - np.exp(-max(span, 0.0) / REACH))


def _at(v, S, u):
    """Value at u of samples spaced evenly over 0..S."""
    return np.interp(u, np.linspace(0, S, len(v)), v)


def _smooth(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def _hung(z: dict, b: np.ndarray, nib: float, L: float, hand: float, curve: float, u: np.ndarray) -> np.ndarray:
    """Path of the pen at distances u from its right end for an added length L. b: the path in
    the original."""
    S = z["len"]
    gb = np.gradient(b, S / (len(b) - 1))
    l = L / nib
    lean = 1 - np.exp(-l / 1.5)                                     # a small change stays close to the original

    def target(p, q):
        """Depth wanted between contacts p (right) and q (left)."""
        a = np.linspace(p, q, 25)
        yp, yq = _at(b, S, p), _at(b, S, q)
        own = 1.5 * float(np.mean(_at(b, S, a) - (yp + (yq - yp) * (a - p) / max(q - p, 1e-9)))) / nib
        s0 = (q - p) / nib
        full = max(hand * depth(s0 + l), own + hand * (depth(s0 + l) - depth(s0)))
        return (own + (full - own) * lean) * curve * nib, yp, yq

    upright = not z["corner_left"]                                  # no tooth: the stroke runs up into an alif, dal, lam ...

    def left(d, s, foot):
        """Slope at the left end: an even bowl of depth d, part of it taken by a quick round foot."""
        tau = min(FADE * s, 0.9 * nib)
        return (4 * (1 - 0.49 * foot) * d + foot * d * (s / tau - 1)) / s

    # The bowl touches each letter where the letter already runs in the bowl's own direction.
    # Under a tooth there is a sharp corner, which can take any direction.
    P = np.zeros(1) if z["corner_right"] else np.linspace(0, 0.42 * S, STEPS)
    Q = np.linspace(S, 0.58 * S, STEPS) if upright else np.full(1, S)
    p, q = float(P[0]), float(Q[0])
    if len(P) > 1 or len(Q) > 1:
        W = wp = wq = 0.0
        for a in P:
            for c in Q:
                d, yp, yq = target(a, c)
                s = c - a + L
                k = (yq - yp) / s
                e = 0.02 * ((a / nib) ** 2 + ((S - c) / nib) ** 2)
                if len(P) > 1: e += (_at(gb, S, a) - (k + 4 * d / s)) ** 2
                if upright: e += (_at(gb, S, c) - (k - left(d, s, FOOT))) ** 2
                w = np.exp(-e / 0.004) + 1e-12 * np.exp(-e)
                W += w; wp += w * a; wq += w * c
        p, q = wp / W, wq / W
    d, yp, yq = target(p, q)
    s = q - p + L
    k, tau, foot = (yq - yp) / s, min(FADE * s, 0.9 * nib), 0.0
    ep, eq = float(_at(gb, S, p)), float(_at(gb, S, q))             # directions of the letters there
    if upright and d > 1e-9:
        # as round as the letter's own direction allows without bending the other way
        foot = float(np.clip(((k - eq) * s / d - 4) / (s / tau - 1 - 4 * 0.49), 0, 0.6))
    body, f = (1 - 0.49 * foot) * d, foot * d
    r = 4 * body / s
    gr = k + r + f / s
    mp = gr if z["corner_right"] else ep + TURN * (gr - ep)
    mq = k - left(d, s, foot)
    # the even bowl is one cubic, its handles set so that the middle hangs at its depth
    bp, bq = mp - f / s, k - r
    h = float(np.clip((8 * body / 3) / max((bp - k) * s + r * s, 1e-9), 0.18, 0.46)) if d > 1e-9 else 1 / 3
    t = np.linspace(0, 1, 121)
    v = 1 - t
    x = p + s * (3 * v * v * t * h + 3 * v * t * t * (1 - h) + t ** 3)
    y = yp * (v ** 3 + 3 * v * v * t) + yq * (3 * v * t * t + t ** 3) + 3 * v * v * t * bp * h * s - 3 * v * t * t * bq * h * s
    a = np.clip(q + L - u, 0, s)
    out = np.interp(u, x, y) + f * (1 - np.exp(-a / tau) - a / s * (1 - np.exp(-s / tau)))
    # a letter with a level foot: the pen turns into the bowl within about a nib
    e = min(1.6 * nib, 0.35 * s)
    if not z["corner_right"]:
        a = np.clip((u - p) / e, 0, 1); out = out + (ep - mp) * e * a * (1 - a) ** 2
    if not z["corner_left"]:
        a = np.clip((q + L - u) / e, 0, 1); out = out - (eq - mq) * e * a * (1 - a) ** 2
    out = np.where(u < p, _at(b, S, u), out)
    return np.where(u > q + L, _at(b, S, u - L), out)


def edges(z: dict, L: float, u, nib: float, hand: float = 1.0, curve: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    """Upper and lower edge of a connection opened by L, at distances u (0..len + L) to the
    left of its right end. z is the measured original: len, top, bot, mid, corner_*, weight."""
    u = np.asarray(u, float)
    S, S1 = z["len"], z["len"] + L
    t0, b0 = np.asarray(z["top"], float), np.asarray(z["bot"], float)
    if L <= 0:
        return _at(t0, S, u), _at(b0, S, u)
    # where on the original each part of the new stroke takes its weight from: both ends keep
    # theirs, the added length continues the level middle
    m = z["mid"]
    w = 0.7 * min(m, S - m)
    lo = lambda a: np.where(np.abs(a - m) >= w, np.minimum(a, m), np.minimum(a, m) - (w - np.abs(a - m)) ** 2 / (4 * w))
    hi = lambda a: np.where(np.abs(a - m) >= w, np.maximum(a, m), np.maximum(a, m) + (w - np.abs(a - m)) ** 2 / (4 * w))
    # The pen is followed along the underside; where it swells into a letter without a tooth,
    # along its middle, because there the inner edge turns up earlier than the underside.
    at = np.linspace(0, S, len(b0))
    thin = _at(b0, S, m) - _at(t0, S, m)
    path = b0 - (b0 - t0 - thin) / 2 * np.where(at < m, not z["corner_right"], not z["corner_left"])
    fade = np.exp(-(L / nib) / 1.2)                                 # what is personal in a short join fades as it grows
    e = 0.3 * nib

    def stroke(u):
        f = np.clip(lo(u) + hi(u - L) - m, 0, S)
        c = _hung(z, path, nib, L, hand, curve, u)
        if fade > 1e-3:
            c = c + fade * (_at(path, S, u * S / S1) - _hung(z, path, nib, 0.0, hand, curve, u * S / S1))
        move = c - _at(path, S, f)
        grow = (z["weight"] - thin) * _smooth(np.minimum(u, S1 - u) / (0.45 * S1)) * min(1.0, L / (3 * nib))
        # both ends stay exactly where they are
        return _at(t0, S, f) + move * _smooth(u / e) * _smooth((S1 - u) / e) - grow, _at(b0, S, f) + move

    top, bot = stroke(u)
    # beside a tooth the inner edge only runs down into the bowl: no notch at its root
    n = min(0.6 * nib, 0.3 * S1)
    g = np.linspace(0, n, 25)
    for corner, q, d in ((z["corner_right"], g, u), (z["corner_left"], S1 - g, S1 - u)):
        if corner:
            y = stroke(q)[0]
            y = np.maximum(np.minimum.accumulate(y[::-1])[::-1], y[0])
            top = np.where(d < n, np.interp(d, g, y), top)
    return top, bot


def drop(z: dict, L: float, nib: float, hand: float = 1.0) -> float:
    """How much lower than before the stroke hangs (px)."""
    u = np.linspace(0, z["len"] + L, 80)
    return float(edges(z, L, u, nib, hand)[1].max() - max(z["bot"]))
