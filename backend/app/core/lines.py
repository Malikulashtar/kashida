"""Where the written lines of a page are. Only used to offer them one by one; the real analysis follows for each.

The page is turned straight in numbers only, and the rows are read from where the ink is densest: the baselines.
"""
from __future__ import annotations

import cv2
import numpy as np

from .structure import _components, stroke_width

PEN = 8                                   # px: enough to tell lines apart


def _without_borders(mask: np.ndarray) -> np.ndarray:
    """Takes away the table around the sheet, its edge and dark corners: shapes far thicker than the pen."""
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    thick = np.zeros(n); d = cv2.distanceTransform(mask, cv2.DIST_L2, 3) * 2
    np.maximum.at(thick, lab.ravel(), d.ravel())
    area = stats[:, cv2.CC_STAT_AREA].astype(float); area[0] = 0
    use = (area > 0) & (area < 0.025 * mask.size)
    if not use.any():
        return mask
    o = np.argsort(thick[use]); t, a = thick[use][o], area[use][o]
    pen = t[np.searchsorted(np.cumsum(a), a.sum() / 2)]
    keep = (area > 0) & (thick < 3 * pen)
    return keep[lab].astype(np.uint8)


def find_lines(darkness: np.ndarray, threshold: float) -> list[dict]:
    """From top to bottom: `area` [x0, y0, x1, y1], and `others`, the boxes of strokes in it that belong to the lines
    above and below. All as fractions of the page."""
    first = _without_borders((darkness > threshold).astype(np.uint8))
    nib0 = stroke_width(first)
    if nib0 <= 0:
        return []
    f = min(float(np.clip(PEN / nib0, 0.05, 3.0)), 5000 / max(darkness.shape))
    dark = np.where(cv2.dilate(first, np.ones((3, 3), np.uint8)) > 0, darkness, 0).astype(np.float32)
    mask = (cv2.resize(dark, None, fx=f, fy=f, interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_LINEAR) > threshold).astype(np.uint8)
    del dark, first
    nib = stroke_width(mask) or nib0 * f
    h, w = mask.shape
    lab, comps = _components(mask)
    letters, marks = [], []
    for c in comps.values():
        a, edge = c.area / nib ** 2, c.x <= 1 or c.y <= 1 or c.x2 >= w - 1 or c.y2 >= h - 1
        if a < 0.25 or c.h > 26 * nib or (edge and c.h > 9 * nib and c.w < 4 * nib) or (c.w > 12 * nib and c.h < 1.5 * nib):
            continue                                                            # specks, frames, rules
        (_, (rw, rh), _) = cv2.minAreaRect(cv2.findNonZero((lab[c.y:c.y2, c.x:c.x2] == c.id).astype(np.uint8)))
        if max(rw, rh) > 12 * nib and min(rw, rh) < 1.5 * nib or max(rw, rh) > 40 * nib and min(rw, rh) < 3.5 * nib or c.x <= 1 and c.x2 >= w - 1:
            continue                                                            # a slanting rule, the edge of the paper
        bar = (max(rw, rh) + 1) / (min(rw, rh) + 1) > 2.6 and c.h < 2 * c.w and a < 9 and c.area > 0.55 * rw * rh
        upright = c.h > 2.6 * nib and c.h > 1.8 * c.w
        (letters if (a > 3 and not bar and (c.h > 1.5 * nib or c.w > 3 * nib)) or (upright and a > 1.5) else marks).append(c)
    if not letters:
        return []

    # how far the page is turned: the angle at which the rows of ink stand out most
    lut = np.zeros(max(comps) + 1, np.uint8); lut[[c.id for c in letters]] = 1
    ys, xs = np.nonzero(lut[lab]); step = max(1, len(ys) // 60000); ys, xs = ys[::step].astype(np.float32), xs[::step].astype(np.float32) - w / 2
    size = int(h + 0.18 * w) + 8; off = 0.09 * w + 4
    row = lambda k: np.bincount((ys - k * xs + off).astype(np.int32), minlength=size).astype(np.float32)
    sharp = lambda k: float((cv2.GaussianBlur(row(k)[:, None], (1, 2 * int(1.5 * nib) + 1), 0.6 * nib) ** 2).sum())
    ks = np.arange(-0.08, 0.0801, 0.008); k = ks[int(np.argmax([sharp(v) for v in ks]))]
    ks = k + np.arange(-0.006, 0.0061, 0.002); k = float(ks[int(np.argmax([sharp(v) for v in ks]))])
    at = lambda c: c.cy - k * (c.cx - w / 2) + off
    dense = cv2.GaussianBlur(row(k)[:, None], (1, 2 * int(3 * nib) + 1), 1.1 * nib)[:, 0] * step / nib          # ink across, in pen widths
    rows = []
    for y in np.argsort(-dense):
        if dense[y] < 3.5: break
        if all(abs(y - r) > 6 * nib for r in rows) and dense[y] >= dense[max(0, y - int(nib)):y + int(nib) + 1].max(): rows.append(int(y))
    if not rows:
        return []
    rows = np.array(sorted(rows)); found = [[] for _ in rows]; marked = [[] for _ in rows]
    for c in letters:
        # the row that runs through most of its ink; a word with its marks attached reaches far up and down
        top = at(c) - c.h / 2; here = np.cumsum(np.r_[0, (lab[c.y:c.y2, c.x:c.x2] == c.id).sum(1)])
        cut = lambda v: here[np.clip(np.round(v - top).astype(int), 0, c.h)]
        ink = cut(rows + 1.3 * nib) - cut(rows - 1.3 * nib)
        low = top + c.h - min(0.35 * c.h, 1.5 * nib); i = int(np.argmin(abs(rows - low)))
        if ink.max() > 0.5 * nib ** 2: found[int(np.argmax(ink))].append(c)
        elif c.area < 5 * nib ** 2 and c.h > 1.8 * c.w: marks.append(c)                             # a tall damma, not an alif
        elif abs(rows[i] - low) < 5 * nib: found[i].append(c)

    m, span = 0.9 * nib, []
    for g in found:
        g.sort(key=lambda c: c.x)
        while len(g) > 3:                                                       # a bracket or the edge of the sheet beside the line
            a, b = g[0], g[-1]
            if g[1].x - a.x2 > 5 * nib and a.h > 1.8 * a.w: g.pop(0)
            elif b.x - max(c.x2 for c in g[:-1]) > 5 * nib and b.h > 1.8 * b.w: g.pop()
            else: break
        ok = len(g) > 1 and sum(c.area for c in g) > 14 * nib ** 2 and max(c.x2 for c in g) - g[0].x > 8 * nib      # else a page number, a stray stroke
        span.append((g[0].x - 1.5 * nib, max(c.x2 for c in g) + 1.5 * nib) if ok else None)
    for c in marks:
        near = None
        for i, r in enumerate(rows):
            d = (r - at(c)) / nib                                               # how far above the baseline
            if span[i] and span[i][0] <= c.cx <= span[i][1] and -7 < d < 9:
                e = d - 2 if d > 2 else 1.3 * (2 - d)
                if near is None or e < near[0]: near = e, i
        if near: marked[near[1]].append(c)
    boxes, owned = [], []
    for g, q, s in zip(found, marked, span):
        if s:
            own = g + q
            boxes.append([min(c.x for c in own) - m, min(c.y for c in own) - m, max(c.x2 for c in own) + m, max(c.y2 for c in own) + m]); owned.append(own)
    tall = lambda b: b[3] - b[1]
    i = 1
    while i < len(boxes):                                                       # one line read as two rows: letters stacked on each other
        a, b = boxes[i - 1], boxes[i]
        if min(a[3], b[3]) - max(a[1], b[1]) > 0.6 * min(tall(a), tall(b)):
            boxes[i - 1:i + 1] = [[min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]]; owned[i - 1:i + 1] = [owned[i - 1] + owned[i]]
        else:
            i += 1
    part = lambda b: [round(float(np.clip(v / d, 0, 1)), 6) for v, d in zip(b, (w, h, w, h))]
    out = []
    for b, own in zip(boxes, owned):
        inside = [c for o in owned if o is not own for c in o if c.x < b[2] and c.x2 > b[0] and c.y < b[3] and c.y2 > b[1]]
        out.append(dict(area=part(b), others=[part((c.x, c.y, c.x2, c.y2)) for c in inside]))
    return out
