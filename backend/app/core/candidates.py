"""Where could a Kashida physically go?

A Kashida lengthens the stroke that *joins two letters*. In image terms that stroke is a
bridge: cut it and the connected word-part falls into exactly two pieces, each holding a
real letter. This module finds every such bridge and measures it. It makes no claim about
calligraphic taste; that is the rule engine's job.

Rejections are kept with their reason so the editor can explain "why not here?".
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from .structure import Comp, Structure, roundness


@dataclass
class Strand:
    """A stretch of single, unbranched stroke inside one component (analysis px, absolute)."""
    x: np.ndarray            # consecutive columns, ascending
    top: np.ndarray          # first ink row
    bot: np.ndarray          # last ink row


@dataclass
class Side:
    """What stands on one side of the join (up to the next join), in nibs."""
    height: float            # above baseline
    depth: float             # below baseline
    width: float
    area: float
    holes: int
    dots_above: int = 0
    dots_below: int = 0
    terminal: bool = False   # no further join beyond this side


@dataclass
class Candidate:
    comp: int
    line: int
    x: int                   # cut column: ink at >= x stays with the right side
    top: float
    bot: float
    x0: int                  # usable stroke range
    x1: int
    slope: float             # rows per column walking LEFT (positive = descending)
    thickness: float         # nibs
    thickness_var: float
    curvature: float
    base_offset: float       # underside relative to baseline, nibs (positive = below)
    length: float            # nibs
    right: Side | None = None
    left: Side | None = None
    clearance: float = 99.0  # nibs the join can grow before touching static ink
    reject: str | None = None
    order: int = 0           # index of the join inside its word-part, right -> left
    features: dict = field(default_factory=dict)


def _runs_per_column(m: np.ndarray):
    """List per column of (start, end) inclusive ink runs."""
    h, w = m.shape
    p = np.zeros((h + 2, w), np.int8)
    p[1:-1] = m
    d = np.diff(p, axis=0)
    sy, sx = np.nonzero(d.T == 1)[::-1]
    ey, ex = np.nonzero(d.T == -1)[::-1]
    runs = [[] for _ in range(w)]
    for y0, y1, x in zip(sy, ey, sx):
        runs[x].append((int(y0), int(y1) - 1))
    return runs


def _strands(m: np.ndarray, ox: int, oy: int) -> list[Strand]:
    runs = _runs_per_column(m)
    w = m.shape[1]
    # overlap links between neighbouring columns
    chains: list[list[tuple[int, int, int]]] = []
    active: dict[int, int] = {}            # run index in previous column -> chain id
    for x in range(w):
        cur = runs[x]
        prev = runs[x - 1] if x else []
        links_p = [[] for _ in prev]
        links_c = [[] for _ in cur]
        for i, (a, b) in enumerate(prev):
            for j, (c, d) in enumerate(cur):
                if a <= d + 1 and c <= b + 1:
                    links_p[i].append(j); links_c[j].append(i)
        nxt = {}
        for j, (c, d) in enumerate(cur):
            if len(links_c[j]) == 1 and len(links_p[links_c[j][0]]) == 1 and links_c[j][0] in active:
                cid = active[links_c[j][0]]
            else:
                cid = len(chains); chains.append([])
            chains[cid].append((x, c, d)); nxt[j] = cid
        active = nxt
    out = []
    for ch in chains:
        a = np.array(ch)
        out.append(Strand(a[:, 0] + ox, a[:, 1] + oy, a[:, 2] + oy))
    return out


def _smooth(v: np.ndarray, s: float) -> np.ndarray:
    if len(v) < 3:
        return v.astype(float)
    r = max(1, int(2.5 * s))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / s) ** 2)
    pad = np.pad(v.astype(float), r, mode="edge")
    return np.convolve(pad, k / k.sum(), "valid")


def _holes(m: np.ndarray, min_area: float) -> int:
    inv = cv2.copyMakeBorder((1 - m).astype(np.uint8), 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=1)
    n, lab, st, _ = cv2.connectedComponentsWithStats(inv, connectivity=4)
    bg = lab[0, 0]
    return int(sum(1 for i in range(1, n) if i != bg and st[i, 4] >= min_area))


def split_at(m: np.ndarray, x: int, top: int, bot: int):
    """Cut a component mask at one stroke (local coords). Returns (right, left) boolean masks,
    or None if the stroke is not a bridge."""
    cut = m.copy()
    cut[top:bot + 1, x - 1] = 0            # open a one-column gap on the left side of the cut
    n, lab = cv2.connectedComponents(cut, connectivity=8)
    if n < 3:
        return None
    r = np.bincount(lab[top:bot + 1, x], minlength=n); r[0] = 0
    if x - 2 < 0:
        return None
    lc = np.bincount(lab[top:bot + 1, x - 2], minlength=n); lc[0] = 0
    if not r.any() or not lc.any():
        return None
    ri, li = int(r.argmax()), int(lc.argmax())
    if ri == li:
        return None
    right = lab == ri
    left = m.astype(bool) & ~right
    return right, left


def _side(m: np.ndarray, sub: np.ndarray, line, ox, oy, nib) -> Side:
    ys, xs = np.nonzero(sub)
    if len(ys) == 0:
        return Side(0, 0, 0, 0, 0)
    base = float(line.base(xs.mean() + ox)) - oy
    return Side(height=(base - ys.min()) / nib, depth=(ys.max() - base) / nib,
                width=(xs.max() - xs.min() + 1) / nib, area=len(ys) / nib ** 2,
                holes=_holes(sub.astype(np.uint8), 0.06 * nib * nib))


def is_ornament(m: np.ndarray, nib: float) -> bool:
    """Rosettes and verse markers: compact, large, and divided into many small cells."""
    h, w = m.shape
    if min(h, w) < 4.5 * nib or not 0.6 < w / h < 1.7:
        return False
    closed = cv2.morphologyEx(cv2.copyMakeBorder(m, 9, 9, 9, 9, cv2.BORDER_CONSTANT), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    return roundness(closed) > 0.72 and (_holes(closed, 0.12 * nib * nib) >= 4 or m.mean() > 0.62)


def find_in_component(s: Structure, c: Comp, permissive: bool = False) -> list[Candidate]:
    nib = s.nib
    line = s.lines[c.line]
    pad = 2
    y0, x0 = max(0, c.y - pad), max(0, c.x - pad)
    m = (s.labels[y0:c.y2 + pad, x0:c.x2 + pad] == c.id).astype(np.uint8)
    cands: list[Candidate] = []
    segs = []
    if c.kind == "ornament" or is_ornament(m[pad:-pad, pad:-pad] if m.shape[0] > 2 * pad else m, nib):
        c.kind = "ornament"
        return []
    for st in _strands(m, x0, y0):
        if len(st.x) < 0.45 * nib:
            continue
        t = (st.bot - st.top + 1).astype(float)
        mid = (st.top + st.bot) / 2
        sm = _smooth(mid, 0.22 * nib)
        slope = np.gradient(sm) if len(sm) > 1 else np.zeros(1)      # rows per column, left->right
        base = line.base(st.x)
        off = (st.bot - base) / nib
        lo_t = np.percentile(t, 12)
        ok = (t <= min(1.45 * nib, max(1.75 * lo_t, 0.85 * nib))) & (t >= 0.18 * nib) \
            & (np.abs(slope) <= 0.62) & (off > -2.4) & (off < 3.2)
        # split into maximal valid stretches
        idx = np.nonzero(ok)[0]
        if len(idx) == 0:
            continue
        for g in np.split(idx, np.nonzero(np.diff(idx) > 1)[0] + 1):
            if len(g) >= 0.42 * nib:
                segs.append((st, g, t, slope, off))

    for st, g, t, slope, off in segs:
        xs, tt, sl = st.x[g], t[g], slope[g]
        curv = np.abs(np.gradient(_smooth(sl, 0.25 * nib))) * nib if len(g) > 2 else np.zeros(len(g))
        dt = np.abs(np.gradient(_smooth(tt, 0.2 * nib))) if len(g) > 2 else np.zeros(len(g))
        n = len(g)
        edge = np.minimum(np.arange(n), np.arange(n)[::-1]) / nib
        # On a stroke that is already long, open it at the level bottom of its curve.
        lvl = 1.1 + 2.4 * np.clip((n / nib - 2.5) / 2.5, 0, 1)
        cost = lvl * np.abs(sl) + 1.6 * dt + 0.5 * curv + 0.9 * np.clip(0.45 - edge, 0, None) \
            + 0.35 * tt / nib + 0.12 * np.abs(off[g])
        # Allow the cut only where both neighbours exist inside the strand.
        cost[:1] = 9; cost[-1:] = 9
        i = int(np.argmin(cost))
        x = int(xs[i])
        top, bot = int(st.top[g][i]), int(st.bot[g][i])
        k0, k1 = max(0, i - int(0.6 * nib)), min(n, i + int(0.6 * nib) + 1)
        cd = Candidate(
            comp=c.id, line=c.line, x=x, top=float(top), bot=float(bot), x0=int(xs[0]), x1=int(xs[-1]),
            slope=float(-sl[i]), thickness=float(np.median(tt[k0:k1]) / nib),
            thickness_var=float(np.ptp(tt[k0:k1]) / max(np.median(tt[k0:k1]), 1)),
            curvature=float(curv[i]), base_offset=float(off[g][i]), length=float(n / nib))
        cd.features["strand"] = (xs, st.top[g], st.bot[g])
        parts = split_at(m, x - x0, top - y0, bot - y0)
        if parts is None:
            cd.reject = "loop"
        else:
            cd.features["parts"] = parts
        cands.append(cd)

    good = sorted((k for k in cands if k.reject is None), key=lambda k: -k.x)
    _structural_tests(s, c, m, x0, y0, good)
    _order(cands)
    if not permissive:
        for k in cands:
            k.features.pop("parts", None)
    return cands


def _structural_tests(s: Structure, c: Comp, m, ox, oy, good: list[Candidate]):
    """Describe the letter on each side and reject strokes that belong *inside* a letter."""
    nib, line = s.nib, s.lines[c.line]
    # Nucleus = the component with all candidate strands' central columns removed
    cut = m.copy()
    for k in good:
        a, b = int(k.x0 - ox), int(k.x1 - ox)
        for x in range(a, b + 1):
            col = np.nonzero(m[:, x])[0]
            if len(col):
                # only the run belonging to this strand
                y = int((k.top + k.bot) / 2 - oy + (x - (k.x - ox)) * -k.slope)
                j = np.argmin(np.abs(col - y)); y = col[j]
                t = y
                while t > 0 and m[t - 1, x]: t -= 1
                e = y
                while e + 1 < m.shape[0] and m[e + 1, x]: e += 1
                if e - t + 1 < 1.8 * nib:
                    cut[t:e + 1, x] = 0
    n, lab = cv2.connectedComponents(cut, connectivity=8)
    for k in good:
        right, left = k.features["parts"]
        for name, part in (("right", right), ("left", left)):
            # nucleus on this side: ink of this side that is not strand, nearest to the cut
            nuc = part & (cut > 0)
            sd = None
            if nuc.any():
                ids = np.unique(lab[nuc]); ids = ids[ids > 0]
                best, bd = None, 1e9
                for i in ids:
                    xs = np.nonzero((lab == i).any(0))[0]
                    area = (lab == i).sum()
                    if area < 0.25 * nib * nib:
                        continue
                    dx = (xs.min() - (k.x - ox)) if name == "right" else ((k.x - ox) - xs.max())
                    if dx < bd and dx > -3 * nib:
                        best, bd = i, dx
                if best is not None:
                    sd = _side(m, lab == best, line, ox, oy, nib)
                    others = [o for o in good if o is not k and ((o.x > k.x) if name == "right" else (o.x < k.x))]
                    sd.terminal = not others
            if sd is None:
                sd = Side(0, 0, 0, 0, 0, terminal=True)
            setattr(k, name, sd)
        L, R = k.left, k.right
        total_left = left.sum() / nib ** 2
        total_right = right.sum() / nib ** 2
        ys, xs = np.nonzero(left)
        lh = (float(line.base(xs.mean() + ox)) - oy - ys.min()) / nib if len(ys) else 0
        ld = (ys.max() - (float(line.base(xs.mean() + ox)) - oy)) / nib if len(ys) else 0
        if total_right < 0.7 or (R.area < 0.35 and R.terminal):
            k.reject = "no_letter_right"
        elif total_left < 0.7 or (L.area < 0.35 and L.terminal):
            k.reject = "no_letter_left"
        elif L.terminal and lh < 2.7 and ld < 1.5 and L.holes == 0 and L.area < 3.2 and L.width < 1.9 \
                and L.height < 2.7 and L.depth < 1.4:
            # nothing but a small upturned tip: the flat bowl of a final beh / feh / kaf
            k.reject = "final_bowl"
        elif k.base_offset > 1.15 and abs(k.slope) < 0.5 and L.terminal and L.holes == 0 and lh < 3.0:
            k.reject = "descending_bowl"     # bottom of noon / ya / seen / lam bowls


def _run(m, x, y):
    """The unbroken run of ink in column x that holds row y: first and last row."""
    a = b = y
    while a > 0 and m[a - 1, x]: a -= 1
    while b + 1 < m.shape[0] and m[b + 1, x]: b += 1
    return a, b


def collides(s: Structure, k: Candidate) -> bool:
    """Where a stroke turns back on itself, its left end carries letters that stand on the right:
    moving them left would push them straight into the part that stays."""
    right, left = k.features["parts"]
    for n in (0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4):
        d = int(round(n * s.nib))
        if d < left.shape[1] and (left[:, d:] & right[:, :-d]).sum() > 0.12 * s.nib ** 2:
            return True
    return False


def at_point(s: Structure, mx: float, my: float, fits=lambda k: True) -> Candidate | str:
    """A place on a letter that the person points at, whether or not it is a join between letters.
    Returns the nearest spot where the stroke can be opened, or the reason why it cannot.
    fits: whether a new stroke can be drawn at a candidate."""
    nib, (H, W) = s.nib, s.labels.shape
    r = int(1.1 * nib)
    ax, ay = max(0, int(mx) - r), max(0, int(my) - r)
    win = s.labels[ay:int(my) + r + 1, ax:int(mx) + r + 1]
    ys, xs = np.nonzero(win)
    if len(ys) == 0:
        return "nothing"
    d = np.hypot(xs + ax - mx, ys + ay - my)
    i = int(d.argmin())
    c = s.comps[int(win[ys[i], xs[i]])]
    if c.kind != "body":
        return {"mark": "mark", "ornament": "ornament"}.get(c.kind, "nothing")
    line = s.lines[c.line]
    oy, ox = max(0, c.y - 2), max(0, c.x - 2)
    m = (s.labels[oy:c.y2 + 2, ox:c.x2 + 2] == c.id).astype(np.uint8)
    x, y = int(xs[i] + ax - ox), int(ys[i] + ay - oy)
    # follow the stroke to both sides of the chosen place
    cols = {x: _run(m, x, y)}
    for step in (1, -1):
        a, b = cols[x]
        for q in range(x + step, x + step * int(5.5 * nib), step):
            if not 0 < q < m.shape[1] - 1:
                break
            on = np.nonzero(m[a:b + 1, q])[0]
            if len(on) == 0:
                break
            mid = on[np.argmin(np.abs(on + a - (a + b) / 2))] + a
            a, b = _run(m, q, int(mid))
            cols[q] = (a, b)
            if b - a + 1 > 3.2 * nib:
                break
    xs = np.array(sorted(cols)); top = np.array([cols[q][0] for q in xs]); bot = np.array([cols[q][1] for q in xs])
    t = (bot - top + 1) / nib
    slope = np.gradient(_smooth((top + bot) / 2, 0.22 * nib)) if len(xs) > 2 else np.zeros(len(xs))
    able = (t <= 1.75) & (np.abs(slope) <= 1.0)
    if not able.any():
        return "steep"
    able &= np.abs(xs - x) <= 1.6 * nib
    if not able.any():
        return "steep"
    cost = np.abs(xs - x) / nib + 0.7 * np.abs(slope) + 0.5 * np.clip(t - 1, 0, None)
    why = "loop"
    for i in [i for i in np.argsort(cost) if able[i]][::2]:
        parts = split_at(m, int(xs[i]), int(top[i]), int(bot[i]))
        if parts is None:
            continue
        if min(parts[0].sum(), parts[1].sum()) < 0.35 * nib * nib:
            why = "end"
            continue
        # the stretch of stroke that belongs to this place
        good = (t <= 1.9) & (np.abs(slope) <= 1.25)
        a = b = i
        while a > 0 and good[a - 1]: a -= 1
        while b + 1 < len(xs) and good[b + 1]: b += 1
        cut = slice(max(a, int(i - 0.8 * nib)), min(b, int(i + 0.8 * nib)) + 1)      # opened near the chosen place
        near = slice(max(a, i - int(0.5 * nib)), min(b, i + int(0.5 * nib)) + 1)
        k = Candidate(comp=c.id, line=c.line, x=int(xs[i] + ox), top=float(top[i] + oy), bot=float(bot[i] + oy), x0=int(xs[a] + ox), x1=int(xs[b] + ox),
                      slope=float(-slope[i]), thickness=float(np.median(t[near])), thickness_var=float(np.ptp(t[near]) / max(float(np.median(t[near])), 0.05)),
                      curvature=0.0, base_offset=float((bot[i] + oy - float(line.base(xs[i] + ox))) / nib), length=float((b - a + 1) / nib))
        k.features.update(strand=(xs[cut] + ox, top[cut] + oy, bot[cut] + oy), parts=parts)
        if not fits(k):
            why = "short"
            continue
        k.right, k.left = (_side(m, q, line, ox, oy, nib) for q in parts)
        return k
    return why


def _order(cands: list[Candidate]):
    for i, k in enumerate(sorted((k for k in cands if k.reject is None), key=lambda k: -k.x)):
        k.order = i


def clearance(s: Structure, k: Candidate, right_mask: np.ndarray, ox: int, oy: int) -> float:
    """How far the join can grow before running into ink that does not move with the left side.

    The left part slides away, so what matters is ink that stays: letters and tails to the
    right of the cut, or previous words, that hang over the area the Kashida will occupy."""
    nib = s.nib
    y0, y1 = int(k.top - 0.35 * nib), int(k.bot + 1.15 * nib)     # a longer bowl also hangs lower
    reach = int(14 * nib)
    xa, xb = max(0, k.x - reach), k.x
    band = s.labels[max(0, y0):y1 + 1, xa:xb]
    static = np.zeros_like(band, bool)
    line = s.lines[k.line]
    order = {cid: i for i, cid in enumerate(line.bodies)}
    mine = order.get(k.comp, 0)
    ids = np.unique(band); ids = ids[ids > 0]
    for i in ids:
        c = s.comps[i]
        if c.kind == "body" and i != k.comp and order.get(int(i), 99) < mine:
            static |= band == i
    rm = np.zeros_like(band, bool)
    yy0, xx0 = max(0, y0) - oy, xa - ox
    h, w = band.shape
    for r in range(h):
        rr = r + yy0
        if 0 <= rr < right_mask.shape[0]:
            a0 = max(0, xx0); a1 = min(right_mask.shape[1], xx0 + w)
            if a1 > a0:
                rm[r, a0 - xx0:a1 - xx0] = right_mask[rr, a0:a1]
    # ignore the join stroke itself next to the cut
    static |= rm
    cols = np.nonzero(static.any(0))[0]
    if len(cols) == 0:
        return 99.0
    return float((xb - 1 - (cols.max() + xa)) / nib)


REJECT_TEXT = {
    "loop": "Inside a closed form (sad, tah, meem, heh...). Opening it would break the letter.",
    "no_letter_right": "No complete letter on the right of this stroke.",
    "no_letter_left": "This stroke ends here; it is a tail, not a connection.",
    "final_bowl": "Flat bowl of a final letter (beh, feh, kaf family). Lengthening it would stretch the letter itself.",
    "descending_bowl": "Bottom of a descending bowl, not a connection between letters.",
    "seen_teeth": "Between the teeth of seen or sheen.",
    "not_connection": "The shape reads as part of one letter rather than a join.",
}


def find_all(s: Structure) -> list[Candidate]:
    out = []
    for l in s.lines:
        for cid in l.bodies:
            c = s.comps[cid]
            ks = find_in_component(s, c, permissive=True)
            for k in ks:
                p = k.features.get("parts")
                if p is not None and k.reject is None:
                    k.clearance = clearance(s, k, p[0], max(0, c.x - 2), max(0, c.y - 2))
                k.features.pop("parts", None)
            out += ks
    return out

# why a place the person chose cannot be opened
PLACE_TEXT = {
    "nothing": "There is no writing here. Click on a stroke of a letter.",
    "mark": "This is a dot or a vowel mark. Click on the stroke of a letter.",
    "ornament": "This is an ornament, not a letter.",
    "steep": "The pen goes up and down here. A Kashida needs a stroke that runs sideways: click a little lower, or beside it.",
    "loop": "This is inside a closed loop. Opening it would break the letter: click on the stroke beside it.",
    "turn": "The stroke turns back here. A Kashida would push the letters into each other.",
    "end": "This is the very end of the stroke. Click a little further in.",
    "short": "The stroke is too short here. Click a little to the left or right.",
    "outline": "The letters overlap here, so this place cannot be opened. Click a little to the left or right.",
}
