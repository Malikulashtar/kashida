"""Optional: the calligrapher types the text; we align its letters to the strokes on the page.

This is the opposite of OCR + font rendering. The strokes stay the source of truth. The text
only tells us *which* letters each existing join connects, so the Naskh rules can be applied
with certainty and word boundaries are known. Two-level dynamic programme:

  line level  : word-parts of the text  <->  connected bodies on the page (allowing merged,
                broken and non-text bodies such as rosettes)
  body level  : joins of a word-part    <->  detected joins, right to left
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import letters
from .letters import FAMILIES
from .structure import Structure

LOG = lambda p: float(np.log(max(float(p), 1e-4)))
IDX = {f: i for i, f in enumerate(FAMILIES)}
MISS_JOIN = -1.1        # a join in the text that has no detectable stroke (stacked, very short)
POOR = -3.5             # just better than "not text" (-2.2) plus "word-part lost" (-1.6)
EXTRA = -0.2            # a detected stroke that is not a join
# typical advance of each family, in nibs
WIDTH = dict(alef=1.2, beh=2.2, hah=4.0, dal=3.0, reh=2.8, seen=4.6, sad=5.2, tah=4.2, ain=3.0, feh=2.8, kaf=4.4,
             lam=2.2, meem=2.4, noon=3.8, heh=2.6, waw=2.8, yeh=4.4, hamza=1.8)


@dataclass
class Part:
    text: str
    word: int


def parts_of(text: str) -> list[Part]:
    out = []
    for wi, w in enumerate(letters.clean(text).split()):
        out += [Part(p, wi) for p in letters.word_parts(w)]
    return out


def _fam(part: str, i: int) -> str:
    return letters.family(part[i], i == len(part) - 1)


def _joins(parts: list[Part]):
    """All joins in a run of word-parts that sit in one body. None marks a touching (false) join."""
    js = []
    for pi, p in enumerate(parts):
        if pi:
            js.append(None)
        for i in range(len(p.text) - 1):
            js.append((_fam(p.text, i), _fam(p.text, i + 1), i + 1 == len(p.text) - 1,
                       p.text[i] + p.text[i + 1]))
    return js


def _match_joins(js, ks):
    """Monotone alignment. Returns (score, [join index or None per candidate])."""
    n, m = len(js), len(ks)
    D = np.full((n + 1, m + 1), -1e9); B = np.zeros((n + 1, m + 1), np.int8)
    D[0, 0] = 0
    for i in range(n + 1):
        for j in range(m + 1):
            if i and D[i - 1, j] + (MISS_JOIN if js[i - 1] else -0.1) > D[i, j]:
                D[i, j] = D[i - 1, j] + (MISS_JOIN if js[i - 1] else -0.1); B[i, j] = 1
            if j:
                k = ks[j - 1]; pc = k.features.get("p_conn", 0.5)
                e = D[i, j - 1] + EXTRA + 0.8 * LOG(1 - pc)
                if e > D[i, j]:
                    D[i, j] = e; B[i, j] = 2
                if i:
                    q = js[i - 1]
                    if q is None:
                        v = -0.6 + 0.5 * LOG(1 - pc)
                    elif q[0] == "lam" and q[1] == "alef":
                        v = -3.0
                    else:
                        v = 0.8 * LOG(pc) + 0.6 * LOG(k.features["p_right"][IDX[q[0]]]) + 0.6 * LOG(k.features["p_left"][IDX[q[1]]]) + 1.3
                    if D[i - 1, j - 1] + v > D[i, j]:
                        D[i, j] = D[i - 1, j - 1] + v; B[i, j] = 3
    out = [None] * m
    i, j = n, m
    while i or j:
        b = B[i, j]
        if b == 1: i -= 1
        elif b == 2: j -= 1
        else:
            out[j - 1] = i - 1; i -= 1; j -= 1
    return float(D[n, m]), out


def _shape_cost(parts: list[Part], s: Structure, cid: int, ks) -> float:
    """Weak geometric agreement between a body and the text assigned to it."""
    c = s.comps[cid]; nib = s.nib
    w = sum(WIDTH.get(letters.family(p.text[i], i == len(p.text) - 1) if p.text[i] != "ء" else "hamza", 3)
            for p in parts for i in range(len(p.text)))
    long = sum(max(0, k.length - 1.2) for k in ks if k.features.get("p_conn", 0) > .5)
    cost = 0.9 * abs(np.log(max(c.w / nib - 0.8 * long, 0.8) / w))
    one = parts[0].text if len(parts) == 1 else ""
    tall = c.h > 3.0 * nib and c.h > 2.0 * c.w
    if len(one) == 1:
        is_alef = letters._BASE[one] == "alef"
        cost += 0 if is_alef == tall else 1.6
    elif tall and one:
        cost += 1.0
    ascender = any(letters._BASE[ch] in ("alef", "lam", "kaf", "tah") for p in parts for ch in p.text)
    line = s.lines[c.line]
    top = (float(line.base(c.cx)) - c.y) / nib
    if (top > 4.2) != ascender:
        cost += 0.5
    return cost


def align_line(s: Structure, line_id: int, text: str, by_body: dict[int, list]) -> dict:
    """Annotates candidates with features['pair'] and returns word grouping and confidence."""
    parts = parts_of(text)
    bodies = s.lines[line_id].bodies
    N, M = len(parts), len(bodies)
    if not N or not M:
        return dict(ok=False, words=None, confidence=0.0)
    MAXG = 3
    D = np.full((N + 1, M + 1), -1e9); B = {}
    D[0, 0] = 0
    cache = {}

    def group(i0, i1, j):
        key = (i0, i1, j)
        if key not in cache:
            if s.comps[bodies[j]].kind == "ornament":
                cache[key] = (-1e6, [])
                return cache[key]
            ks = by_body.get(bodies[j], [])
            sc, m = _match_joins(_joins(parts[i0:i1]), ks)
            v = sc - _shape_cost(parts[i0:i1], s, bodies[j], ks) - 0.9 * (i1 - i0 - 1)
            if i1 - i0 == 1 and v < POOR:
                # An odd-looking body beside a word-part with no home: far likelier the same thing
                # than a stray shape next to a lost letter. Its joins stay closed.
                v, m = POOR, [None] * len(ks)
            cache[key] = (v, m)
        return cache[key]

    for i in range(N + 1):
        for j in range(M + 1):
            if D[i, j] < -1e8:
                continue
            if j < M:                                    # body that is not text
                v = D[i, j] - (0.1 if s.comps[bodies[j]].kind == "ornament" else 2.2)
                if v > D[i, j + 1]: D[i, j + 1] = v; B[i, j + 1] = (i, j, None)
            if i < N:                                    # word-part lost or attached elsewhere
                v = D[i, j] - (1.6 if len(parts[i].text) == 1 else 2.6)
                if v > D[i + 1, j]: D[i + 1, j] = v; B[i + 1, j] = (i, j, "skip")
            if j < M:
                for g in range(1, MAXG + 1):
                    if i + g > N: break
                    v = D[i, j] + group(i, i + g, j)[0]
                    if v > D[i + g, j + 1]: D[i + g, j + 1] = v; B[i + g, j + 1] = (i, j, "g")
    words = {}
    i, j = N, M
    matched = 0
    while i or j:
        pi, pj, op = B[i, j]
        if op == "g":
            grp = parts[pi:i]; matched += len(grp)
            words[bodies[pj]] = (grp[0].word, grp[-1].word)
            js = _joins(grp)
            of_word = [w for pi_, p in enumerate(grp) for w in ([None] if pi_ else []) + [p.word] * (len(p.text) - 1)]
            for k, q in zip(by_body.get(bodies[pj], []), group(pi, i, pj)[1]):
                k.features["aligned"] = True
                k.features["pair"] = js[q] if q is not None and js[q] is not None else None
                k.features["word"] = of_word[q] if q is not None else None
        i, j = pi, pj
    per = float(D[N, M]) / max(N, 1)
    conf = float(np.clip(1 / (1 + np.exp(-(per + 1.6) * 2.2)), 0, 1)) * matched / N
    return dict(ok=conf > 0.35, words=words, confidence=conf, parts=N, bodies=M, count=parts[-1].word + 1)
