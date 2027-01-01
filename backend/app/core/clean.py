"""Retouching before anything is traced: crop, straighten, find the sheet of paper.

The upload is only read. These functions return a cleaned copy to work on.
"""
from __future__ import annotations

import cv2
import numpy as np


def region(rgba: np.ndarray, area=None, rotate: float = 0.0, around: float = 0.0):
    """The chosen part of the page, straightened. area: x0, y0, x1, y1 as fractions of the page.
    rotate: degrees, positive turns the writing counter-clockwise. With `around`, that share of the
    part's height is added on every side where the page has it; then the offset is returned too."""
    h, w = rgba.shape[:2]
    x0, y0, x1, y1 = area or (0, 0, 1, 1)
    X0, Y0, X1, Y1 = int(round(x0 * w)), int(round(y0 * h)), int(round(x1 * w)), int(round(y1 * h))
    X0, Y0, X1, Y1 = max(0, X0), max(0, Y0), min(w, X1), min(h, Y1)
    if X1 - X0 < 40 or Y1 - Y0 < 20:
        raise ValueError("The chosen part is too small.")
    cx, cy, a = (X0 + X1 - 1) / 2, (Y0 + Y1 - 1) / 2, int(round(around * (Y1 - Y0)))
    ox, oy = X0 - max(0, X0 - a), Y0 - max(0, Y0 - a)
    X0, Y0, X1, Y1 = X0 - ox, Y0 - oy, min(w, X1 + a), min(h, Y1 + a)
    give = lambda v: (v, ox, oy) if around else v
    if abs(rotate) < 0.01:
        return give(rgba[Y0:Y1, X0:X1])
    # turn about the middle of the chosen part, taking what comes into view from the page around it
    m = cv2.getRotationMatrix2D((cx, cy), rotate, 1.0)
    m[0, 2] -= X0; m[1, 2] -= Y0
    return give(cv2.warpAffine(rgba, m, (X1 - X0, Y1 - Y0), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE))


def neighbours(written: np.ndarray, ox: int, oy: int, w: int, h: int, nib: float, others=None) -> tuple[np.ndarray, int]:
    """Lines on a page are often packed so closely that a box around one also catches the tips of the
    next. written: ink of the surroundings, with the box (w, h) at ox, oy. others: boxes of strokes that
    belong to other lines, where that is known. Then nothing is guessed: every other stroke that lies in the box stays.
    Returns the mask, inside the box, of strokes that mostly lie outside it, and the number of
    strokes that belong to the box but are cut off by it. Dots and vowel marks go with the letter
    they are nearest to."""
    n, lab, st, _ = cv2.connectedComponentsWithStats(written.astype(np.uint8), connectivity=8)
    inside = np.bincount(lab[oy:oy + h, ox:ox + w].ravel(), minlength=n)
    crosses = (inside > 0) & (inside < st[:, 4]); crosses[0] = False
    share = inside / np.maximum(st[:, 4], 1)
    letter = st[:, 4] > 9 * nib * nib; letter[0] = False
    mark = (inside > 0) & ~letter; mark[0] = False
    foreign = crosses & (share < 0.5)
    ours, theirs = letter & (share >= 0.5), letter & (share < 0.5)
    if others is None and ours.any() and theirs.any():
        def far(which):
            d = cv2.distanceTransform((~which[lab]).astype(np.uint8), cv2.DIST_L2, 5)
            r = np.full(n, np.inf)
            for i in np.nonzero(mark)[0]:
                x, y, bw, bh = st[i, :4]
                r[i] = d[y:y + bh, x:x + bw][lab[y:y + bh, x:x + bw] == i].min()
            return r
        foreign |= mark & (far(theirs) < 0.85 * far(ours))
    if others is not None and len(others):
        b, i = np.asarray(others, float), np.flatnonzero(inside[1:]) + 1
        x, y, bw, bh = (st[i, k].astype(float)[:, None] for k in range(4))
        over = np.clip(np.minimum(x + bw, b[:, 2]) - np.maximum(x, b[:, 0]), 0, None) * np.clip(np.minimum(y + bh, b[:, 3]) - np.maximum(y, b[:, 1]), 0, None)
        same = over / (bw * bh + (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1]) - over)
        foreign[i[same.max(1) > 0.4]] = True                     # the same stroke, not merely one close by
    cut = crosses & ~foreign & (share >= 0.5) & (st[:, 4] - inside > 0.35 * nib * nib)
    m = foreign[lab[oy:oy + h, ox:ox + w]].astype(np.uint8)
    if m.any():
        m = cv2.dilate(m, np.ones((3, 3), np.uint8), iterations=max(1, int(0.12 * nib)))
        m[(written[oy:oy + h, ox:ox + w] > 0) & ~foreign[lab[oy:oy + h, ox:ox + w]]] = 0
    return m > 0, int(cut.sum())


def paper_mask(rgb: np.ndarray) -> np.ndarray | None:
    """Mask of the sheet of paper in a photograph, or None when the sheet fills the picture.

    The table, cloth, book edges and fingers around a photographed sheet are not artwork."""
    h, w = rgb.shape[:2]
    k = 700 / max(h, w)
    s = cv2.resize(rgb, (max(8, int(w * k)), max(8, int(h * k))), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(s, cv2.COLOR_RGB2HSV)
    val, sat = hsv[..., 2].astype(np.float32), hsv[..., 1].astype(np.float32)
    # brightest broad tone in the picture = paper
    broad = cv2.morphologyEx(val, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    top = float(np.percentile(broad, 90))
    if top < 110:                                            # light writing on dark ground
        return None
    page = ((broad > top * 0.80) & (cv2.blur(sat, (7, 7)) < 60)).astype(np.uint8)
    page = cv2.morphologyEx(page, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13)))
    n, lab, st, _ = cv2.connectedComponentsWithStats(page, connectivity=4)
    if n < 2:
        return None
    i = 1 + int(st[1:, 4].argmax())
    if st[i, 4] < 0.12 * page.size:
        return None
    full = np.zeros_like(page)
    cs, _ = cv2.findContours((lab == i).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    cv2.drawContours(full, [max(cs, key=cv2.contourArea)], -1, 1, -1)
    # bold writing that reaches the edge must not bite into the sheet
    full = cv2.morphologyEx(cv2.copyMakeBorder(full, 60, 60, 60, 60, cv2.BORDER_REPLICATE), cv2.MORPH_CLOSE,
                            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (45, 45)))[60:-60, 60:-60]
    full = _cut_at_edge_shadows(full, val, top)
    if full.mean() > 0.985:
        return None
    # what would be cut off is mostly paper as well: letters divide the page, not the edge of a sheet
    like = (val > top * 0.80) & (cv2.blur(sat, (7, 7)) < 60)
    if like[full == 0].mean() > 0.5:
        return None
    # the edge of the sheet throws a shadow: stay clear of it, but not of the picture's own border
    full = cv2.erode(full, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13)), borderType=cv2.BORDER_CONSTANT, borderValue=1)
    return cv2.resize(full.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR) > 0.5


def _cut_at_edge_shadows(full, val, top):
    """A book gutter or the edge of a sheet below: a long thin dark band that runs out of the picture."""
    h, w = val.shape
    dark = cv2.morphologyEx((val < 0.72 * top).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
    band = np.zeros_like(full)
    for i in range(1, n):
        x, y, bw, bh, a = st[i]
        tall = bh > 0.5 * h and (y < 0.03 * h or y + bh > 0.97 * h) and a / bh < 0.07 * w
        wide = bw > 0.5 * w and (x < 0.03 * w or x + bw > 0.97 * w) and a / bw < 0.05 * h
        if tall or wide:
            band[lab == i] = 1
    if not band.any():
        return full
    cut = full & (1 - cv2.dilate(band, np.ones((5, 5), np.uint8)))
    n, lab, st, _ = cv2.connectedComponentsWithStats(cut, connectivity=4)
    if n < 2:
        return full
    i = 1 + int(st[1:, 4].argmax())
    return (lab == i).astype(np.uint8) if st[i, 4] > 0.4 * full.sum() else full


def blank_outside(rgba: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Everything outside the sheet takes the paper's own tone (smoothly continued)."""
    out = rgba.copy()
    rgb = rgba[..., :3]
    g = rgb.min(2)
    lit = mask & (g >= np.percentile(g[mask], 40))
    k = max(1, max(mask.shape) // 500)
    m = lit[::k, ::k].astype(np.float32)
    v = cv2.GaussianBlur(rgb[::k, ::k].astype(np.float32) * m[..., None], (0, 0), 25)
    d = cv2.GaussianBlur(m, (0, 0), 25)[..., None]
    med = np.median(rgb[lit], axis=0)
    tone = cv2.resize((v + 1e-3 * med.astype(np.float32)) / (d + 1e-3), (mask.shape[1], mask.shape[0]), interpolation=cv2.INTER_LINEAR)
    out[..., :3][~mask] = np.clip(tone[~mask], 0, 255)
    return out
