"""Analysis -> editable model.

Every letter body is divided at its joins into *pieces*. A piece is the set of ink pixels
lying on the same side of every join, so pieces follow the stroke topology: the arm of a kaf
or the returning tail of a yeh travels with its own letter even where it overhangs others.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

import cv2
import numpy as np

from . import align, rules
from .candidates import PLACE_TEXT, REJECT_TEXT, Candidate, at_point, clearance, collides, find_in_component, split_at
from .kashida import DEEP, REACH, depth
from .letters import FAM_AR, FAMILIES
from .patches import attach_kind_lut
from .preprocess import Ink, PreprocessOptions
from .recogniser import available, recognise
from .structure import Structure, analyse

RIGHT_JOINERS = [FAMILIES.index(f) for f in ("alef", "dal", "reh", "waw")]


@dataclass
class Settings:
    preprocess: PreprocessOptions = field(default_factory=PreprocessOptions)
    lines: int = 0
    text: str = ""                                    # optional, one text line per written line
    manual: list[dict] = field(default_factory=list)  # [{x, y}] full-res px, user-added joins
    gap_kinds: dict[str, str] = field(default_factory=dict)


@dataclass
class Analysis:
    model: dict
    pid: np.ndarray                                   # int32 full-res map: 0 none, else index into owners
    owners: list[str]                                 # piece / mark id per index
    structure: Structure
    ink: Ink                                          # with ornaments restored


# ---------------------------------------------------------------- measurement at full resolution

def column_edges(a: np.ndarray, x: int, yc: float, reach: float) -> tuple[float, float] | None:
    """Sub-pixel upper and lower edge (alpha = 0.5) of the stroke through (x, yc)."""
    h = a.shape[0]
    if not 0 <= x < a.shape[1]:
        return None
    y0, y1 = max(0, int(yc - reach)), min(h, int(yc + reach) + 1)
    col = a[y0:y1, x]
    on = np.nonzero(col >= 0.5)[0]
    if len(on) == 0:
        return None
    i = on[np.argmin(np.abs(on + y0 - yc))]
    t = i
    while t > 0 and col[t - 1] >= 0.5: t -= 1
    b = i
    while b + 1 < len(col) and col[b + 1] >= 0.5: b += 1
    top = t + y0 + 0.0
    if t > 0 and col[t] > col[t - 1]:
        top = t - (col[t] - 0.5) / (col[t] - col[t - 1]) + y0
    bot = b + y0 + 1.0
    if b + 1 < len(col) and col[b] > col[b + 1]:
        bot = b + (col[b] - 0.5) / (col[b] - col[b + 1]) + y0
    # edges are expressed for pixel centres; +0.5 converts to continuous coordinates
    return float(top + 0.5 if t > 0 else top), float(bot + 0.5 if b + 1 < len(col) else bot)


def _seam(alpha, x, yc, nib, lo=-1e9, hi=1e9):
    """Edges and direction of the stroke exactly at the cut between columns x-1 and x.
    lo, hi: the range of the connecting stroke; beyond it the pen is already in a letter."""
    r = max(2, int(0.45 * nib))
    xs, ts, bs = [], [], []
    y = yc
    for rng in (range(x, x + r), range(x - 1, x - r - 1, -1)):
        y = yc
        for c in rng:
            if not lo <= c <= hi and abs(c + 0.5 - x) > 2:
                break
            e = column_edges(alpha, c, y, 1.1 * nib)
            if e is None or e[1] - e[0] > 2.0 * nib:
                break
            y = (e[0] + e[1]) / 2
            xs.append(c + 0.5); ts.append(e[0]); bs.append(e[1])
    if len(xs) < 3:
        return None
    xs, ts, bs = map(np.array, (xs, ts, bs))
    near = np.argsort(np.abs(xs - x))[:4]
    pt, pb = np.polyfit(xs - x, ts, 1), np.polyfit(xs - x, bs, 1)
    # position from the columns touching the cut, direction from the wider neighbourhood
    top = float(np.mean(ts[near] - pt[0] * (xs[near] - x)))
    bot = float(np.mean(bs[near] - pb[0] * (xs[near] - x)))
    # the two edges may converge a little; keep that, but do not trust noise
    m = -(pt[0] + pb[0]) / 2
    q = float(np.clip((pb[0] - pt[0]) / 2, -0.12, 0.12))
    return top, bot, float(m + q), float(m - q)


LEVEL = 0.12             # a slope (rows per column) too small to show


def _place_cut(alpha, k: Candidate, sc: float, nib: float, splits):
    """Where on its stroke a join is opened. A pen lengthens the level part of a join, not the
    part still coming down from a letter; opening there would give the new stroke an S-bend.
    Returns (x, top, bot) in analysis px, the full-resolution column and its seam."""
    xs, tops, bots = k.features.get("strand", (np.array([k.x]), np.array([k.top]), np.array([k.bot])))
    lo, hi = xs[0] / sc, (xs[-1] + 1) / sc
    here = int(np.argmin(np.abs(xs - k.x)))

    def at(i):
        x = int(round(xs[i] / sc))
        return _seam(alpha, x, (tops[i] + bots[i] + 1) / 2 / sc, nib, lo, hi), x

    seam, xf = at(here)
    best = (int(xs[here]), int(tops[here]), int(bots[here]), xf, seam)
    slope = lambda q: abs(q[2] + q[3]) / 2
    if seam is not None and slope(seam) <= LEVEL:
        return best
    n = len(xs)
    rim = max(1, int(min(0.25 * nib * sc, 0.2 * n)))
    cost = slope(seam) if seam is not None else 9.0
    for i in range(rim, n - rim):
        q, x = at(i)
        if q is None:
            continue
        c = slope(q) + 0.05 * abs(xs[i] - xs[here]) / (nib * sc) + 0.15 * max(0, (q[1] - q[0]) / nib - 1.1)
        if c < cost - 0.02 and splits(int(xs[i]), int(tops[i]), int(bots[i])):
            cost, best = c, (int(xs[i]), int(tops[i]), int(bots[i]), x, q)
    return best


ZONE = (0.09, 25, 97)    # spacing (nibs), fewest and most samples per connection


def _zone(alpha, x: int, top: float, bot: float, nib: float, x0: float, x1: float):
    """The whole connecting stroke around a cut, from letter to letter: walk both ways until the
    underside comes to the point where two strokes meet, or the pen is clearly in a letter."""
    def walk(d):
        far = (x1 - x if d > 0 else x - x0) + 0.9 * nib
        far = min(max(far, 0.5 * nib), 5.5 * nib)
        xs, ts, bs = [], [], []
        y, last, c = (top + bot) / 2, None, x if d > 0 else x - 1
        while abs(c + 0.5 - x) <= far + 0.6 * nib:
            e = column_edges(alpha, c, y, 2.2 * nib)
            if e is None:
                break
            if last is not None and (abs(e[1] - last[1]) > 0.12 * nib + 1 or abs(e[0] - last[0]) > 0.16 * nib + 1.2):
                break
            if e[1] - e[0] > 1.75 * nib:
                break
            y = (e[0] + e[1]) / 2; last = e
            xs.append(c + 0.5); ts.append(e[0]); bs.append(e[1]); c += d
        n = len(xs)
        if n < 2:
            return None
        least = min(n - 1, max(1, int(round(0.17 * nib))))           # the shortest joins are a third of a nib
        b, t = np.array(bs), np.array(ts)
        k = max(3, int(0.12 * nib) | 1)
        sm = lambda v: np.convolve(np.pad(v, k // 2, mode="edge"), np.ones(k) / k, "valid")
        bb, tt = sm(b), sm(t)
        # the point under a letter: the underside has risen to it and falls again behind it
        low = high = bb[0]; at = 0
        for i in range(1, n):
            if bb[i] > low and low - high < 0.05 * nib:              # still going down into the bowl
                low = high = bb[i]; at = i
            elif bb[i] < high:
                high, at = bb[i], i
            if low - high >= 0.05 * nib and bb[i] > high + 0.07 * nib:
                q = max(2, int(0.22 * nib))
                turn = (bb[max(0, at - q)] - bb[at]) / q + (bb[min(n - 1, at + q)] - bb[at]) / q
                return max(at, 1), bool(turn > 0.38), xs, t, b
        w = max(2, int(0.18 * nib))
        stop = n - 1
        for i in range(max(w, least), n):
            if abs(bb[i] - bb[i - w]) / w > 0.85 or abs(tt[i] - tt[i - w]) / w > 1.15 or abs(xs[i] - x) > far:
                stop = max(least, i - w // 2); break
        return stop, False, xs, t, b

    r, l = walk(1), walk(-1)
    if r is None or l is None:
        return None
    ri, rc, rx, rt, rb = r
    li, lc, lx, lt, lb = l
    # stay a hair inside, so that the outline is met once above and once below
    ri, li = max(1, ri - 1), max(1, li - 1)
    X = np.r_[np.array(lx[:li + 1])[::-1], np.array(rx[:ri + 1])]
    T = np.r_[lt[:li + 1][::-1], rt[:ri + 1]]
    B = np.r_[lb[:li + 1][::-1], rb[:ri + 1]]
    a, b = float(X[-1]), float(X[0])
    if a - b < 0.3 * nib:
        return None
    n = int(np.clip(round((a - b) / nib / ZONE[0]), ZONE[1], ZONE[2]))
    u = a - np.linspace(0, a - b, n)
    top_, bot_ = np.interp(u, X, T), np.interp(u, X, B)
    th = bot_ - top_
    mid = slice(int(0.25 * n), int(0.75 * n) + 1)
    m = int(np.argmin(th[mid] + 0.02 * nib * ((np.arange(n)[mid] / (n - 1) - 0.5) / 0.25) ** 2)) + mid.start
    return dict(right=a, left=b, len=a - b, top=[round(float(v), 3) for v in top_], bot=[round(float(v), 3) for v in bot_],
                mid=float((a - b) * m / (n - 1)), corner_right=rc, corner_left=lc, weight=float(th[m]))


def _own_depth(z, nib):
    """Depth of a connection's underside below the line between its ends, and its span (nuqta)."""
    b = np.array(z["bot"])
    return 1.5 * float(np.mean(b - np.linspace(b[0], b[-1], len(b)))) / nib, z["len"] / nib


def _hand(sites, nib):
    """How deep this hand bends its joins, against the average of the measured hands (1.0)."""
    r = []
    for x in sites:
        d, span = _own_depth(x["zone"], nib)
        if x["is_join"] > 0.6 and span > 1.8 and (x["zone"]["corner_right"] or x["zone"]["corner_left"]):
            r.append(d / depth(span))
    if len(r) < 3:
        return 1.0, len(r)
    m = float(np.median(r))
    return float(round(np.clip((m * len(r) + 4) / (len(r) + 4), 0.85, 1.5), 3)), len(r)


def _part_zones(sites, nib):
    """Two joins never share ink: where their strokes touch, the short letter between them is kept."""
    by = {}
    for x in sites:
        by.setdefault(x["body"], []).append(x)
    for xs in by.values():
        xs.sort(key=lambda x: -x["x"])
        for a, b in zip(xs, xs[1:]):
            za, zb = a["zone"], b["zone"]
            if za["left"] < zb["right"] + 0.03 * nib and not (a["top"] > b["bot"] or b["top"] > a["bot"]):
                c = (max(za["left"], b["x"]) + min(zb["right"], a["x"])) / 2
                _trim(za, left=c + 0.02 * nib); _trim(zb, right=c - 0.02 * nib)


def _trim(z, left=None, right=None):
    r, l = z["right"] if right is None else right, z["left"] if left is None else left
    u0 = np.linspace(0, z["len"], len(z["top"]))
    u = z["right"] - r + np.linspace(0, r - l, len(u0))
    m = z["right"] - z["mid"]
    for k in ("top", "bot"):
        z[k] = [round(float(v), 3) for v in np.interp(u, u0, z[k])]
    z.update(right=float(r), left=float(l), len=float(r - l), mid=float(np.clip(r - m, 0.2 * (r - l), 0.8 * (r - l))))
    if right is not None: z["corner_right"] = False
    if left is not None: z["corner_left"] = False


# ---------------------------------------------------------------- scoring

def _geometry(k: Candidate) -> tuple[float, dict]:
    f = {
        "level": float(np.exp(-(k.slope / 0.42) ** 2)),
        "steady": float(np.exp(-(k.thickness_var / 0.55) ** 2)),
        "straight": float(np.exp(-(k.curvature / 0.5) ** 2)),
        "weight": float(np.clip((1.45 - k.thickness) / 0.35, 0.3, 1) * np.clip(k.thickness / 0.35, 0.3, 1)),
        "baseline": float(np.exp(-(max(0, abs(k.base_offset) - 0.5) / 1.6) ** 2)),
        "room": float(np.clip(0.55 + 0.25 * k.length, 0.6, 1)),
    }
    return float(np.exp(np.mean(np.log(np.maximum(list(f.values()), 0.02))))), f


def _score(k: Candidate, has_text: bool) -> dict:
    R = rules.load()
    p_conn = k.features.get("p_conn", 0.5)
    pair = k.features.get("pair") if k.features.get("aligned") else None
    pr, pl, pf = k.features["p_right"], k.features["p_left"], k.features["p_final"]
    reasons = []
    if pair:
        r, l, fin, txt = pair
        rule = rules.pair(r, l, fin)
        value, limit = rule["value"], R["max_nuqta"][rule["level"]]
        conf, p_conn, letters_known = 0.95, max(p_conn, 0.93), True
        # Naming the letters from the user's text; the text is never drawn.
    else:
        value, limit = rules.expected(pr, pl, pf)
        i, j = int(pr.argmax()), int(pl.argmax())
        r, l, fin = FAMILIES[i], FAMILIES[j], bool(pf > 0.5)
        rule = rules.pair(r, l, fin)
        conf = float(p_conn * np.sqrt(pr[i] * pl[j]))
        letters_known = False
        if has_text:
            p_conn *= 0.35                              # the text has no join here
            conf *= 0.6
    geo, gf = _geometry(k)
    if k.features.get("manual"):
        reasons.append(dict(ok=True, text="You chose this place.", source="you"))
    reasons.append(dict(ok=value >= 0.6, text=rule["text"], source=rule["source"]))
    existing = max(0.0, k.length - 1.2)
    b = R["existing_kashida_bonus"]
    if k.length >= b["min_length_nuqta"] and p_conn > 0.5:
        up = b["level_at_least"] if rule["level"] in ("discouraged", "neutral", "recommended") else "discouraged"
        lv = R["levels"][up]
        if value < lv:
            value, limit = lv, max(limit, R["max_nuqta"][up] * 0.8)
        reasons.append(dict(ok=True, text=f"{b['text']} (already about {k.length:.0f} nuqtas long)", source="this artwork"))
        limit = max(2.0, limit - 0.35 * existing)
    if abs(k.slope) > 0.25:
        reasons.append(dict(ok=False, text=f"The stroke slopes here ({abs(k.slope) * 45:.0f}°).", source="geometry"))
    if gf["steady"] < 0.6:
        reasons.append(dict(ok=False, text="Stroke thickness changes quickly at this join.", source="geometry"))
    if gf["baseline"] < 0.6:
        reasons.append(dict(ok=False, text="The join sits away from the baseline.", source="geometry"))
    if geo > 0.75 and abs(k.slope) <= 0.2:
        reasons.append(dict(ok=True, text="Level, steady stroke on the baseline.", source="geometry"))
    steep = float(np.exp(-(max(0.0, abs(k.slope) - 0.15) / 0.25) ** 2))
    lim = limit * (0.55 + 0.45 * geo) * (0.4 + 0.6 * steep)
    if k.clearance < lim * 1.25:
        lim = max(0.0, min(lim, k.clearance - 0.4))
        reasons.append(dict(ok=False, text=f"Neighbouring ink limits the extension to {max(lim, 0):.1f} nuqtas.", source="geometry"))
    score = p_conn * value * (0.3 + 0.7 * geo) * steep
    if lim < 0.9:
        score *= 0.3
    if p_conn < 0.5:
        reasons.append(dict(ok=False, text="May be part of a single letter rather than a join.", source="recogniser"))
    return dict(score=float(round(score, 3)), limit=float(round(lim, 2)), level=rule["level"],
                forbidden=bool(value <= 0.02 or (rule["level"] == "forbidden" and value < 0.3 and conf > 0.45)),
                confidence=float(round(conf, 3)), uncertain=bool(conf < 0.55 and value * p_conn > 0.12),
                geometry=float(round(geo, 3)), is_join=float(round(p_conn, 3)), reasons=reasons,
                right=dict(family=r, ar=pair[3][0] if pair else FAM_AR[r], p=float(round(1 if pair else pr[FAMILIES.index(r)], 2))),
                left=dict(family=l, ar=pair[3][1] if pair else FAM_AR[l], p=float(round(1 if pair else pl[FAMILIES.index(l)], 2)), final=fin),
                letters_known=letters_known)


# ---------------------------------------------------------------- gaps, words, marks

def _gap_width(s: Structure, right_id: int, left_id: int) -> float:
    """Nearest horizontal approach of two neighbouring bodies, in nibs."""
    nib = int(round(s.nib))
    a, b = s.comps[right_id], s.comps[left_id]
    y0, y1 = min(a.y, b.y), max(a.y2, b.y2)
    x0, x1 = min(a.x, b.x), max(a.x2, b.x2)
    sub = s.labels[y0:y1, x0:x1]
    k = np.ones((2 * nib + 1, 1), np.uint8)
    A = cv2.dilate((sub == right_id).astype(np.uint8), k) > 0
    B = cv2.dilate((sub == left_id).astype(np.uint8), k) > 0
    rows = A.any(1) & B.any(1)
    if not rows.any():
        return (a.x - b.x2) / s.nib
    left_edge = A[rows].argmax(1)
    right_edge = B.shape[1] - 1 - B[rows][:, ::-1].argmax(1)
    return float(np.min(left_edge - right_edge) / s.nib)


def _group_marks(s: Structure, ids: list[int]) -> list[list[int]]:
    """The dots of one letter must move as one."""
    nib = s.nib
    dots = [i for i in ids if s.comps[i].area < 2.6 * nib ** 2 and max(s.comps[i].w, s.comps[i].h) < 2.4 * nib]
    parent = {i: i for i in ids}
    def root(i):
        while parent[i] != i: i = parent[i]
        return i
    for n, i in enumerate(dots):
        for j in dots[n + 1:]:
            a, b = s.comps[i], s.comps[j]
            gx = max(a.x, b.x) - min(a.x2, b.x2); gy = max(a.y, b.y) - min(a.y2, b.y2)
            if gx < 0.75 * nib and gy < 0.6 * nib:
                parent[root(i)] = root(j)
    g: dict[int, list[int]] = {}
    for i in ids:
        g.setdefault(root(i), []).append(i)
    return list(g.values())


# ---------------------------------------------------------------- main

def _at(k: Candidate, x: float) -> tuple[float, float]:
    xs, tops, bots = k.features["strand"]
    j = int(np.clip(np.searchsorted(xs, x), 0, len(xs) - 1))
    return tops[j], bots[j]


def _chosen(s: Structure, everything: dict[int, list[Candidate]], mx: float, my: float, fits) -> Candidate | str:
    """What a place the person pointed at means: the stroke already found there, or a new spot on a letter."""
    nib, best, least = s.nib, None, 0.45 * s.nib
    for ks in everything.values():
        for k in ks:
            if "parts" not in k.features:
                continue
            xs, tops, bots = k.features["strand"]
            j = int(np.clip(np.searchsorted(xs, mx), 0, len(xs) - 1))
            d = float(np.hypot(max(xs[0] - mx, mx - xs[-1], 0), max(tops[j] - my, my - bots[j] - 1, 0)))
            if d < least:
                best, least = k, d
    if best is not None:
        return "turn" if collides(s, best) else best
    k = at_point(s, mx, my, fits)
    if isinstance(k, str):
        return k
    for q in everything.setdefault(k.comp, []):              # right beside a stroke that is known already
        if "parts" in q.features and q.x0 - 0.2 * nib <= k.x <= q.x1 + 0.2 * nib and not (_at(q, k.x)[0] > k.bot or k.top > _at(q, k.x)[1]):
            return "turn" if collides(s, q) else q
    if collides(s, k):
        return "turn"
    k.features["free"] = True
    everything[k.comp].append(k)
    return k


def build(ink: Ink, st: Settings, ppi: float) -> Analysis:
    ink = ink if ink.source is None else replace(ink, rgb=ink.rgb.copy(), alpha=ink.alpha.copy())
    s = analyse(ink.darkness, ink.threshold, st.preprocess.denoise, st.preprocess.isolate_strokes, st.lines, ink.source)
    attach_kind_lut(s)
    sc, nib = s.scale, s.nib
    nib_full = nib / sc
    H, W = ink.alpha.shape
    warnings = list(s.warnings)
    if not available():
        warnings.append("The letter recogniser model is missing; suggestions use stroke geometry only.")

    # joins ---------------------------------------------------------------------------------
    by_body: dict[int, list[Candidate]] = {}
    rejected = []
    everything = {}
    for l in s.lines:
        for cid in l.bodies:
            everything[cid] = find_in_component(s, s.comps[cid], permissive=True)

    def fits(k):
        m = s.labels == k.comp
        x, top, bot, xf, seam = _place_cut(ink.alpha, k, sc, nib_full, lambda a, b, c: split_at(m.astype(np.uint8), a, b, c) is not None)
        return seam is not None and _zone(ink.alpha, xf, seam[0], seam[1], nib_full, k.x0 / sc, (k.x1 + 1) / sc) is not None

    placed = [_chosen(s, everything, m["x"] * sc, m["y"] * sc, fits) for m in st.manual]      # a Candidate, or why not
    recognise(s, [k for ks in everything.values() for k in ks])
    for cid, ks in everything.items():
        c = s.comps[cid]
        keep = []
        for k in ks:
            hit = k.features["manual"] = any(k is q for q in placed)
            pc = k.features.get("p_conn", 0)
            if k.reject == "loop" or "parts" not in k.features:
                why = k.reject or "loop"
            elif hit:
                k.features["extra"] = bool(k.features.get("free") or k.reject or pc < 0.22)      # only there because the person asked
                why = None
            elif k.reject in ("no_letter_right", "no_letter_left"):
                why = k.reject
            elif k.reject and pc < 0.75:
                why = k.reject
            elif not k.reject and pc < 0.22:
                why = "not_connection"
            else:
                why = None
            if why:
                rejected.append(dict(x=k.x / sc, y=(k.top + k.bot) / 2 / sc, reason=why, text=REJECT_TEXT[why]))
            else:
                k.reject = None
                keep.append(k)
        by_body[cid] = sorted(keep, key=lambda k: -k.x)
    found = {cid: [k for k in ks if not k.features.get("extra")] for cid, ks in by_body.items()}      # what the writing itself shows

    # optional text ---------------------------------------------------------------------------
    texts = [t for t in st.text.splitlines() if t.strip()]
    info = {}
    if texts:
        if len(texts) != len(s.lines):
            warnings.append(f"The text has {len(texts)} line(s) but {len(s.lines)} written line(s) were found; the text was not used.")
        else:
            for l, t in zip(s.lines, texts):
                r = align.align_line(s, l.id, t, found)
                info[l.id] = r
                if not r["ok"]:
                    warnings.append(f"Line {l.id + 1}: the text does not match the strokes well, so it was ignored there.")
                    for cid in l.bodies:
                        for k in found[cid]:
                            k.features.pop("aligned", None); k.features.pop("pair", None)

    # this calligrapher's own long joins set the thickness of new ones ------------------------------
    own = [k for ks in found.values() for k in ks if k.length >= 4 and k.features.get("p_conn", 0) > .6 and abs(k.slope) < .3]
    t_ref = float(np.median([k.thickness for k in own])) if len(own) >= 2 else None

    # pieces ---------------------------------------------------------------------------------
    owners = [""]
    pid_a = np.zeros_like(s.labels)
    lines, pieces, sites, gaps, marks = [], [], [], [], []
    cut_fix, site_of = [], {}
    for l in s.lines:
        L = dict(id=l.id, a=float(l.a), b=float(l.b / sc), bodies=[], text_confidence=info.get(l.id, {}).get("confidence"))
        has_text = bool(info.get(l.id, {}).get("ok"))
        prev = None
        for order, cid in enumerate(l.bodies):
            c = s.comps[cid]
            oy, ox = max(0, c.y - 2), max(0, c.x - 2)
            m = (s.labels[oy:c.y2 + 2, ox:c.x2 + 2] == cid)
            code = np.zeros(m.shape, np.int64)
            ks, ids = [], []
            for k in by_body[cid]:
                local = m.astype(np.uint8)
                x, top, bot, xf, seam = _place_cut(ink.alpha, k, sc, nib_full, lambda a, b, c: split_at(local, a - ox, b - oy, c - oy) is not None)
                if seam is None:
                    continue
                k.x, k.top, k.bot, k.slope = x, float(top), float(bot), (seam[2] + seam[3]) / 2
                parts = split_at(local, k.x - ox, int(k.top) - oy, int(k.bot) - oy)
                if parts is None:
                    continue
                k.clearance = clearance(s, k, parts[0], ox, oy)
                zone = _zone(ink.alpha, xf, seam[0], seam[1], nib_full, k.x0 / sc, (k.x1 + 1) / sc)
                if zone is None:
                    continue
                k.features.update(xf=xf, seam=seam, zone=zone)
                code[parts[1]] |= 1 << len(ks)
                ks.append(k); ids.append(f"s{l.id}-{xf}-{int(seam[0])}")
            body = dict(id=f"b{cid}", sites=ids, pieces=[], gap=None, x=c.x / sc, w=c.w / sc)
            idx_of = {}
            for v in np.unique(code[m]):
                q = m & (code == v)
                pidn = f"p{cid}-{int(v)}"
                ys, xs = np.nonzero(q)
                owners.append(pidn); idx_of[int(v)] = len(owners) - 1
                pid_a[oy:c.y2 + 2, ox:c.x2 + 2][q] = len(owners) - 1
                body["pieces"].append(dict(id=pidn, after=[ids[i] for i in range(len(ks)) if int(v) >> i & 1]))
                pieces.append(dict(id=pidn, line=l.id, body=body["id"], kind="body"))
            for i, k in enumerate(ks):
                y, x = int((k.top + k.bot) / 2) - oy, k.x - ox
                cr, cl = int(code[y, x]), int(code[y, x - 2])
                after = [ids[j] for j in range(len(ks)) if j != i and cr >> j & 1]
                top, bot, m_top, m_bot = k.features["seam"]
                th = bot - top
                z = k.features["zone"]
                if t_ref is not None:                                # settle towards the weight of this hand's own long joins
                    z["weight"] = float(np.clip(0.5 * z["weight"] + 0.5 * t_ref * nib_full, 0.92 * z["weight"], 1.3 * z["weight"]))
                sites.append(dict(id=ids[i], line=l.id, body=body["id"], order=i, x=k.features["xf"], top=top, bot=bot,
                                  slope_top=m_top, slope_bot=m_bot, x0=k.x0 / sc, x1=(k.x1 + 1) / sc, after=after, existing=float(round(k.length, 1)),
                                                    zone=k.features["zone"], thickness=th, manual=bool(k.features.get("manual")), extra=bool(k.features.get("extra")), word=0,
                                  clearance=float(round(k.clearance, 1)), **_score(k, has_text)))
                site_of[id(k)] = ids[i]
                cut_fix.append((k.features["xf"], top, bot, idx_of[cr], idx_of[cl]))
            if prev is not None:
                g = dict(id=f"g{l.id}-{order}", line=l.id, width=_gap_width(s, prev, cid),
                         x=float(((s.comps[prev].x + c.x2) / 2) / sc), y=float(l.base(c.x2) / sc))
                gaps.append(g); body["gap"] = g["id"]
            L["bodies"].append(body); prev = cid
        lines.append(L)

    hand = _hand(sites, nib_full)
    _part_zones(sites, nib_full)
    _words(s, lines, gaps, sites, found, info, st.gap_kinds)
    _attach_marks(s, sc, lines, sites, marks, pid_a, owners)

    # full-resolution ownership map -----------------------------------------------------------
    near_d, near = cv2.distanceTransformWithLabels((pid_a == 0).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    lut = np.zeros(near.max() + 1, np.int32)
    on = pid_a > 0
    lut[near[on]] = pid_a[on]
    vor = lut[near]
    ign = np.isin(s.labels, [c.id for c in s.comps.values() if c.kind == "ignored"])
    vor[(near_d > 0.8 * nib) | ign] = 0
    pid = cv2.resize(vor.astype(np.float32), (W, H), interpolation=cv2.INTER_NEAREST).astype(np.int32)
    r = int(np.ceil(3 / sc)) + 2
    for xf, top, bot, ir, il in cut_fix:
        y0, y1 = max(0, int(top - 0.9 * nib_full)), min(H, int(bot + 0.9 * nib_full))
        z = pid[y0:y1, max(0, xf - r):xf + r]
        both = (z == ir) | (z == il)
        xs = np.arange(max(0, xf - r), max(0, xf - r) + z.shape[1])[None]
        z[both & (xs >= xf)] = ir
        z[both & (xs < xf)] = il
        # the fringe of a letter that begins right at the cut must travel with that letter
        a = ink.alpha[y0:y1, max(0, xf - r):xf + r] * both
        rows = np.arange(y0, y1)
        off = (a > 0.02) & ((rows < top - 1.5) | (rows > bot + 1.5))[:, None]
        n, lb = cv2.connectedComponents(off.astype(np.uint8), connectivity=8)
        for i in range(1, n):
            q = lb == i
            z[q] = ir if a[q & (xs >= xf)].sum() >= a[q & (xs < xf)].sum() else il

    _keep_ornaments(ink, s, pid, pid_a, sc)
    _bounds(pid, owners, pieces, marks)
    ys, xs = np.nonzero(pid_a)
    model = dict(kind="raster", width=W, height=H, ppi=ppi, nib=nib_full, lines=lines, pieces=pieces, sites=sites, gaps=gaps,
                 marks=marks, rejected=rejected, warnings=warnings,
                 placed=[dict(site=None, text=PLACE_TEXT[k]) if isinstance(k, str) else dict(site=site_of[id(k)], text="") if id(k) in site_of
                         else dict(site=None, text=PLACE_TEXT["short"]) for k in placed],
                 ink=dict(x0=float(xs.min() / sc), x1=float(xs.max() / sc), y0=float(ys.min() / sc), y1=float(ys.max() / sc)),
                 hand=dict(own_long_joins=len(own), thickness=t_ref, curve=hand[0], measured=hand[1], law=[DEEP, REACH]))
    return Analysis(model, pid, owners, s, ink)


def _keep_ornaments(ink: Ink, s: Structure, pid, pid_a, sc):
    """Gold and coloured fillings are lighter than ink; keep each ornament whole, in its own colours."""
    if ink.source is None:
        return
    for c in s.comps.values():
        if c.kind != "ornament":
            continue
        p = int(round(s.nib))
        m = cv2.copyMakeBorder((s.labels[c.y:c.y2, c.x:c.x2] == c.id).astype(np.uint8), p, p, p, p, cv2.BORDER_CONSTANT)
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (p, p)))
        full = np.zeros_like(m)
        cv2.drawContours(full, cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], -1, 1, -1)
        x0, y0 = int((c.x - p) / sc), int((c.y - p) / sc)
        w, h = int(round(m.shape[1] / sc)), int(round(m.shape[0] / sc))
        a = cv2.GaussianBlur(cv2.resize(full.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR), (0, 0), 0.8)
        X0, Y0, X1, Y1 = max(0, x0), max(0, y0), min(pid.shape[1], x0 + w), min(pid.shape[0], y0 + h)
        a = a[Y0 - y0:Y1 - y0, X0 - x0:X1 - x0]
        me = int(np.bincount(pid_a[s.labels == c.id]).argmax())
        z = pid[Y0:Y1, X0:X1]
        inside = (a > 0.02) & ((z == me) | (z == 0) | (a > 0.98))
        z[inside] = me
        al = ink.alpha[Y0:Y1, X0:X1]
        solid = inside & (a > al)
        ink.rgb[Y0:Y1, X0:X1][solid] = ink.source[Y0:Y1, X0:X1][solid]
        al[solid] = a[solid]


def _bounds(pid, owners, pieces, marks):
    ys, xs = np.nonzero(pid)
    v = pid[ys, xs]
    n = len(owners)
    x0, y0 = np.full(n, 1 << 30), np.full(n, 1 << 30); x1, y1 = np.zeros(n, int), np.zeros(n, int)
    np.minimum.at(x0, v, xs); np.minimum.at(y0, v, ys); np.maximum.at(x1, v, xs); np.maximum.at(y1, v, ys)
    where = {o: i for i, o in enumerate(owners)}
    for p in pieces + marks:
        i = where[p["id"]]
        if x1[i] >= x0[i]:
            p.update(i=i, x=int(x0[i]), y=int(y0[i]), w=int(x1[i] - x0[i] + 1), h=int(y1[i] - y0[i] + 1))
        else:
            p.update(i=i, x=0, y=0, w=0, h=0)


def _words(s, lines, gaps, sites, by_body, info, forced):
    """Word spaces versus the natural breaks inside a word."""
    gi = {g["id"]: g for g in gaps}
    si = {}
    for x in sites:
        si.setdefault(x["body"], []).append(x)
    word = 0
    for L in lines:
        ws = np.array([gi[b["gap"]]["width"] for b in L["bodies"] if b["gap"]])
        cut = 1.0
        if len(ws) >= 5:
            q = np.sort(np.clip(ws, -1, 4))
            best = min(((q[:i].var() * i + q[i:].var() * (len(q) - i)), (q[i - 1] + q[i]) / 2) for i in range(1, len(q)))
            cut = float(np.clip(best[1], 0.5, 1.8))
        al = info.get(L["id"], {})
        words = al.get("words") if al.get("ok") else None
        ids = [int(b["id"][1:]) for b in L["bodies"]]
        for n, b in enumerate(L["bodies"]):
            if b["gap"]:
                g = gi[b["gap"]]
                cid, pid = int(b["id"][1:]), int(L["bodies"][n - 1]["id"][1:])
                why = "spacing"
                kind = "word" if g["width"] > cut else "inner"
                if words is not None:
                    # a piece that is not in the text takes its reading from the text on both sides
                    a = next((words[q][1] for q in reversed(ids[:n]) if q in words), None)
                    c = next((words[q][0] for q in ids[n:] if q in words), None)
                    if pid in words and cid in words or a is not None and a == c:
                        kind, why = "word" if a != c else "inner", "text"
                    elif "ornament" in (s.comps[pid].kind, s.comps[cid].kind):
                        kind, why = "word", "ornament"
                else:
                    # Only alef, dal, reh and waw break a word from inside. If the previous body
                    # ends in any other letter, the word must have ended there.
                    ks = by_body.get(pid, [])
                    if ks and ks[-1].features.get("p_conn", 0) > .6:
                        p = 1 - ks[-1].features["p_left"][RIGHT_JOINERS].sum()
                        if p > 0.8 and ks[-1].features["p_final"] > .6 and g["width"] > 0.1:
                            kind, why = "word", "letter form"
                if g["id"] in forced:
                    kind, why = forced[g["id"]], "you"
                g.update(kind=kind, why=why)
                if kind == "word":
                    word += 1
            b["word"] = word
            ks = {round(k.features["xf"]): k for k in by_body.get(int(b["id"][1:]), []) if "xf" in k.features}
            for x in si.get(b["id"], []):
                # two words that touch share a body, so take the word of each join from the text
                t = ks[x["x"]].features.get("word") if words is not None and x["x"] in ks else None
                x["word"] = word if t is None else 1000 + t
        if words is not None:
            L["words"] = al["count"]
        word += 1


def _attach_marks(s, sc, lines, sites, marks, pid_a, owners):
    nib = s.nib
    pts = {}
    ys, xs = np.nonzero(pid_a)
    v = pid_a[ys, xs]
    for i in np.unique(v):
        q = np.nonzero(v == i)[0][:: 5]
        pts[owners[i]] = np.stack([xs[q], ys[q]], 1).astype(float)
    for L in lines:
        line = s.lines[L["id"]]
        plist = [p["id"] for b in L["bodies"] for p in b["pieces"]]
        body_of = {p["id"]: b["id"] for b in L["bodies"] for p in b["pieces"]}
        for grp in _group_marks(s, line.marks):
            A = sum(s.comps[i].area for i in grp)
            cx = sum(s.comps[i].cx * s.comps[i].area for i in grp) / A
            cy = sum(s.comps[i].cy * s.comps[i].area for i in grp) / A
            best = min(plist, key=lambda p: np.min(np.hypot(1.9 * (pts[p][:, 0] - cx), pts[p][:, 1] - cy)))
            ride, t = None, 0.0
            for x in sites:
                if x["body"] != body_of[best]:
                    continue
                a, b = x["x0"] * sc, x["x1"] * sc
                if b - a > 2.4 * nib and a + 0.6 * nib < cx < b - 0.6 * nib and abs(cy - (x["top"] + x["bot"]) / 2 * sc) < 7 * nib:
                    ride, t = x["id"], float((b - cx) / (b - a))
            mid = f"m{grp[0]}"
            owners.append(mid)
            for i in grp:
                c = s.comps[i]
                sub = pid_a[c.y:c.y2, c.x:c.x2]
                sub[s.labels[c.y:c.y2, c.x:c.x2] == i] = len(owners) - 1
            marks.append(dict(id=mid, line=L["id"], piece=best, ride=ride, t=t, kind="mark"))
