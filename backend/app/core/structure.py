"""Page structure in calligraphic units: nib width, lines, baseline, letter bodies, marks.

Works on an *analysis mask* normalised so the nib is about 12 px wide. Everything is
later mapped back to full-resolution pixels.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

NIB_PX = 12.0


@dataclass
class Comp:
    id: int
    x: int
    y: int
    w: int
    h: int
    area: int
    cx: float
    cy: float
    kind: str = "body"       # body | mark | ornament | ignored
    line: int = -1

    @property
    def x2(self): return self.x + self.w
    @property
    def y2(self): return self.y + self.h


@dataclass
class Line:
    id: int
    a: float                 # baseline  y = a*x + b
    b: float
    bodies: list[int] = field(default_factory=list)   # component ids, right -> left
    marks: list[int] = field(default_factory=list)

    def base(self, x): return self.a * np.asarray(x, float) + self.b


@dataclass
class Structure:
    mask: np.ndarray         # uint8 0/1, analysis scale
    labels: np.ndarray       # int32 component labels
    comps: dict[int, Comp]
    lines: list[Line]
    nib: float               # analysis px
    scale: float             # analysis px per full-resolution px
    warnings: list[str] = field(default_factory=list)
    kind_lut: np.ndarray | None = None


def stroke_width(mask: np.ndarray) -> float:
    """Nib width: the upper end of the stroke-thickness distribution along stroke centres."""
    dt = cv2.distanceTransform(mask, cv2.DIST_L2, 5)
    ridge = (dt >= cv2.dilate(dt, np.ones((3, 3), np.uint8)) - 1e-3) & (dt > 0.9)
    v = 2 * dt[ridge]
    if v.size < 20:
        return 0.0
    # weight by thickness so hairlines and noise do not dominate
    v = np.sort(v)
    cw = np.cumsum(v)
    return float(v[np.searchsorted(cw, 0.72 * cw[-1])])


def _components(mask: np.ndarray):
    n, lab, st, cen = cv2.connectedComponentsWithStats(mask, connectivity=8)
    comps = {i: Comp(i, *map(int, st[i]), float(cen[i][0]), float(cen[i][1])) for i in range(1, n)}
    return lab, comps


def roundness(m: np.ndarray) -> float:
    """Filled area as a share of the smallest enclosing circle: disc 1.0, half disc 0.5, letters < 0.6."""
    cs = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]
    if not cs:
        return 0.0
    c = max(cs, key=cv2.contourArea)
    return float(cv2.contourArea(c) / (np.pi * max(cv2.minEnclosingCircle(c)[1], 1) ** 2))


def _coloured_discs(source: np.ndarray, mask: np.ndarray, nib: float) -> list[np.ndarray]:
    """Illuminated verse markers: round patches whose *colour* differs from the paper.

    Gold is often as light as the paper, so it is invisible to a darkness threshold and only the
    broken outline of the rosette is left. Colour finds the whole patch. Ink is coloured too, so
    a patch only counts when it is round and the colour is also there well away from any stroke;
    a false alarm would freeze a letter that could have been extended.
    """
    h, w = mask.shape
    small = cv2.resize(source, (w, h), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(small, cv2.COLOR_RGB2LAB).astype(np.float32)[..., 1:]
    dist = cv2.distanceTransform(1 - mask, cv2.DIST_L2, 5)
    away = dist > 0.8 * nib
    if away.sum() < 100:
        return []
    ref = np.median(lab[away], axis=0)
    raw = cv2.blur(np.hypot(lab[..., 0] - ref[0], lab[..., 1] - ref[1]), (3, 3))
    ch = cv2.GaussianBlur(raw, (0, 0), 0.3 * nib)
    limit = max(4.5, 1.6 * float(np.percentile(ch[away], 90)))
    hot = (ch > limit).astype(np.uint8)
    d = int(round(3 * nib)) | 1
    hot = cv2.morphologyEx(hot, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (d, d)))
    n, lb, st, _ = cv2.connectedComponentsWithStats(hot, connectivity=8)
    out = []
    for i in range(1, n):
        x, y, bw, bh, area = map(int, st[i])
        cut = x <= 1 or x + bw >= w - 1 or y <= 1 or y + bh >= h - 1        # part of a rosette at the edge
        if min(bw, bh) < 3.2 * nib or max(bw, bh) > 18 * nib:
            continue
        blob = lb == i
        clear = blob & (dist > 0.3 * nib)
        if clear.sum() < 0.08 * area:
            continue
        # blurring widened the patch: pull its edge back to where colour or ink really is
        real = (blob & ((raw > 1.25 * limit) | (mask > 0))).astype(np.uint8)
        q = int(round(0.5 * nib)) | 1
        real = cv2.morphologyEx(real, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (q, q)))
        real = cv2.morphologyEx(real, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * q + 1, 2 * q + 1)))
        # drop attachments (the tip of a letter that touches the ornament) before judging the shape
        z = int(0.4 * min(bw, bh)) | 1
        whole = real.sum()
        real = cv2.morphologyEx(cv2.copyMakeBorder(real, z, z, z, z, cv2.BORDER_REPLICATE), cv2.MORPH_OPEN,
                                cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (z, z)))[z:-z, z:-z].copy()
        if real.sum() < 0.85 * whole or roundness(real) < (0.45 if cut else 0.72):
            continue
        cs = cv2.findContours(real, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]
        disc = np.zeros_like(mask)
        cv2.drawContours(disc, [max(cs, key=cv2.contourArea)], -1, 1, -1)
        # Limits read off 116 manuscript lines: stains and ink showing through from the back of
        # the leaf are smaller, paler, or crossed by letters that belong to the text.
        tone = raw[(disc > 0) & (dist > 0.3 * nib)]
        if disc.sum() < (4 * nib) ** 2 * (0.5 if cut else 1) or not tone.size or np.percentile(tone, 20) < 6 or np.median(tone) < 8.5:
            continue
        out.append(disc)
    return out


def _merge_ornaments(discs, mask, lab, comps, nib):
    """Everything inside a disc becomes one component that is moved but never opened."""
    r = int(round(0.6 * nib)) | 1
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    for disc in discs:
        near = cv2.dilate(disc, k) > 0
        inside = np.bincount(lab[near], minlength=max(comps, default=0) + 1)
        ids = [c.id for c in comps.values() if inside[c.id] > 0.6 * c.area]
        ink = np.bincount(lab[disc > 0], minlength=len(inside)); ink[0] = 0
        if not ids or ink[ids].sum() < 0.6 * ink.sum():
            continue
        me = ids[0]
        own = np.isin(lab, ids) | ((disc > 0) & (lab == 0))
        for i in ids[1:]:
            del comps[i]
        lab[own] = me
        mask[own] = 1
        ys, xs = np.nonzero(own)
        comps[me] = Comp(me, int(xs.min()), int(ys.min()), int(np.ptp(xs)) + 1, int(np.ptp(ys)) + 1, len(xs),
                         float(xs.mean()), float(ys.mean()), kind="ornament")


def _find_baselines(mask, comps, lab, nib, expected: int) -> list[float]:
    """Rows where horizontal connecting strokes concentrate."""
    big = np.zeros(int(lab.max()) + 1, np.uint8)
    for c in comps.values():
        if c.area > 5 * nib * nib and c.kind == "body":
            big[c.id] = 1
    m = big[lab]
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (int(2.0 * nib), 1))
    horiz = cv2.morphologyEx(m, cv2.MORPH_OPEN, k)
    # lower edge of horizontal strokes is what sits on the baseline
    edge = (horiz > 0) & (np.vstack([horiz[1:], np.zeros((1, m.shape[1]), np.uint8)]) == 0)
    prof = edge.sum(1).astype(np.float32) + 0.15 * m.sum(1)
    prof = cv2.GaussianBlur(prof.reshape(-1, 1), (1, 2 * int(1.5 * nib) + 1), 0, sigmaY=0.55 * nib).ravel()
    if prof.max() <= 0:
        return []
    peaks = []
    order = np.argsort(-prof)
    used = np.zeros(len(prof), bool)
    for y in order:
        if used[y] or prof[y] < 0.30 * prof.max():
            if prof[y] < 0.30 * prof.max():
                break
            continue
        peaks.append(int(y))
        lo, hi = max(0, int(y - 6.5 * nib)), int(y + 6.5 * nib)
        used[lo:hi] = True
        if expected and len(peaks) == expected:
            break
    if len(peaks) > 1 and not expected:
        # A row of harakat above the text also looks like a "line". A true line has tall
        # letter bodies standing on it.
        def weight(y):
            return sum(c.area for c in comps.values()
                       if c.h > 2.4 * nib and c.y < y - 2.2 * nib and c.y2 > y - 1.6 * nib and c.y2 < y + 7 * nib)
        ws = {y: weight(y) for y in peaks}
        best = max(ws.values()) or 1
        strong = [y for y in peaks if ws[y] > 0.6 * best]
        peaks = [y for y in peaks if ws[y] > 0.22 * best and
                 (y in strong or min((abs(y - q) for q in strong), default=1e9) > 13 * nib)]
        # two strong rows closer than a real line pitch: keep the lower-edge one with more mass
        out = []
        for y in sorted(peaks, key=lambda q: -ws[q]):
            if all(abs(y - q) > 8.5 * nib for q in out):
                out.append(y)
        peaks = out
    return sorted(float(p) for p in peaks)


def tilt(mask, y0, nib) -> float | None:
    """Slope of the sheet read off one written line, or None when the line is too short to tell.
    Many slopes are tried and the good ones averaged: words of one line slope a little differently,
    so picking the single best one would jump between them. Kept apart from the baseline used for
    reading letters, whose recogniser expects a level one."""
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (int(1.6 * nib), 1))
    y1, y2 = max(0, int(y0 - 4.5 * nib)), min(mask.shape[0], int(y0 + 4.5 * nib))
    horiz = cv2.morphologyEx(mask[y1:y2], cv2.MORPH_OPEN, k)
    ys, xs = np.nonzero((horiz > 0) & (np.vstack([horiz[1:], np.zeros((1, mask.shape[1]), np.uint8)]) == 0))
    if len(xs) < 3 * nib or np.ptp(xs) < 24 * nib:
        return None
    j = len(xs) // 6000 + 1
    xs, ys = xs[::j], ys[::j]
    x, w = xs - xs.mean(), 1.1 * nib
    kernel = np.maximum(0, 1 - (np.arange(-w, w + 0.01, 0.1 * nib) / w) ** 2)
    slopes, best = np.linspace(-0.1, 0.1, 101), []
    for q in slopes:
        r = ys - q * x
        e = np.arange(r.min() - 2 * w, r.max() + 2 * w, 0.1 * nib)
        best.append(np.convolve(np.histogram(r, e)[0], kernel, "same").max())      # undersides near one line
    p = (np.array(best) / max(best)) ** 25
    return float((p * slopes).sum() / p.sum())


def _fit_baseline(mask_line, y0, nib, w):
    """Robust straight-line fit to the undersides of horizontal strokes near y0."""
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (int(1.6 * nib), 1))
    y1, y2 = max(0, int(y0 - 2.5 * nib)), min(mask_line.shape[0], int(y0 + 2.5 * nib))
    band = mask_line[y1:y2]
    horiz = cv2.morphologyEx(band, cv2.MORPH_OPEN, k)
    below = np.vstack([horiz[1:], np.zeros((1, w), np.uint8)])
    ys, xs = np.nonzero((horiz > 0) & (below == 0))
    ys = ys + y1
    if len(xs) < 3 * nib:
        return 0.0, y0
    a, b = 0.0, float(np.median(ys))
    span = xs.max() - xs.min()
    for _ in range(8):
        r = ys - (a * xs + b)
        keep = np.abs(r) < 0.9 * nib
        if keep.sum() < 2 * nib:
            break
        if span > 14 * nib:
            a, b = np.polyfit(xs[keep], ys[keep], 1)
            a = float(np.clip(a, -0.12, 0.12)); b = float(np.median(ys[keep] - a * xs[keep]))
        else:
            b = float(np.median(ys[keep]))
    return a, b


def analyse(darkness: np.ndarray, threshold: float, denoise: float, isolate: bool,
            expected_lines: int = 0, colour: np.ndarray | None = None) -> Structure:
    """colour: the untouched RGB image, used only to recognise illuminated ornaments."""
    warnings: list[str] = []
    H, W = darkness.shape
    full = (darkness > threshold).astype(np.uint8)
    # nib at (possibly reduced) full resolution
    pre = min(1.0, 2600 / max(H, W))
    m0 = full if pre == 1 else (cv2.resize(darkness, None, fx=pre, fy=pre, interpolation=cv2.INTER_AREA) > threshold).astype(np.uint8)
    nib0 = stroke_width(m0) / pre
    if nib0 <= 0:
        raise ValueError("No handwriting could be separated from the background. Try adjusting the threshold.")
    scale = float(np.clip(NIB_PX / nib0, 0.05, 3.0))
    if max(H, W) * scale > 9000:
        scale = 9000 / max(H, W)
    interp = cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC
    d = cv2.resize(darkness, (max(1, round(W * scale)), max(1, round(H * scale))), interpolation=interp)
    mask = (d > threshold).astype(np.uint8)
    nib = stroke_width(mask) or nib0 * scale
    if nib0 < 5:
        warnings.append(f"The strokes are only about {nib0:.1f} pixels wide. Scan at a higher resolution for reliable joins.")
    lab, comps = _components(mask)
    if colour is not None:
        _merge_ornaments(_coloured_discs(colour, mask, nib), mask, lab, comps, nib)

    # --- noise, frames, borders -------------------------------------------------------------
    h, w = mask.shape
    for c in comps.values():
        if c.kind == "ornament":
            continue
        if c.area < max(3.0, denoise * nib * nib):
            c.kind = "ignored"
        elif isolate:
            edge = c.x <= 1 or c.y <= 1 or c.x2 >= w - 1 or c.y2 >= h - 1
            thin_rule = (c.w > 0.55 * w and c.h < 1.6 * nib) or (c.h > 0.7 * h and c.w < 1.6 * nib and c.h > 9 * nib)
            frame = c.w > 0.9 * w and c.h > 0.9 * h and c.area < 0.12 * c.w * c.h and edge
            along = 0
            if edge and (c.h > 0.85 * h or c.w > 0.6 * w):          # the shadow of a border runs along the edge; a letter only touches it
                along = max(int((v == c.id).sum()) for v in (lab[0], lab[-1], lab[:, 0], lab[:, -1]))
            if thin_rule or frame or along > max(4 * nib, 0.12 * min(h, w)):
                c.kind = "ignored"

    ys = _find_baselines(mask, {k: c for k, c in comps.items() if c.kind == "body"}, lab, nib, expected_lines)
    if not ys:
        raise ValueError("No horizontal writing line was found. This tool needs a horizontal Naskh composition.")

    # --- first pass: nearest baseline, then fit ---------------------------------------------
    lines = [Line(i, 0.0, y) for i, y in enumerate(ys)]
    for _ in range(2):
        for c in comps.values():
            if c.kind == "ignored":
                continue
            # a body straddles its baseline; ascender-heavy, so compare the lower third
            ref = c.y2 - min(0.35 * c.h, 1.5 * nib)
            c.line = int(np.argmin([abs(ref - float(l.base(c.cx))) + (0.6 * nib if c.y2 < float(l.base(c.cx)) - 6 * nib else 0) for l in lines]))
        lut = np.full(max(comps) + 1, -1, np.int32)
        for c in comps.values():
            if c.kind != "ignored" and c.area > 3 * nib * nib:
                lut[c.id] = c.line
        lut[0] = -1
        lm = lut[lab]
        for l in lines:
            l.a, l.b = _fit_baseline((lm == l.id).astype(np.uint8), float(l.base(w / 2)), nib, w)

    # --- body / mark ------------------------------------------------------------------------
    for c in comps.values():
        if c.kind == "ignored":
            continue
        l = lines[c.line]
        if c.kind == "ornament":
            continue
        base = float(l.base(c.cx))
        top, bot = (base - c.y) / nib, (c.y2 - base) / nib          # heights above / below baseline
        a = c.area / (nib * nib)
        # area actually sitting in the baseline band
        r0, r1 = int(max(0, base - 1.6 * nib)), int(max(0, base + 0.5 * nib))
        in_band = float((lab[r0:r1, c.x:c.x2] == c.id).sum()) / (nib * nib)
        mid = (base - c.cy) / nib
        # fatha / kasra are straight slanted bars: long, and they fill their own oriented box
        pts = cv2.findNonZero((lab[c.y:c.y2, c.x:c.x2] == c.id).astype(np.uint8))
        (_, (rw, rh), _) = cv2.minAreaRect(pts)
        rl, rs = max(rw, rh) + 1, min(rw, rh) + 1
        bar = rl / rs > 2.6 and c.area / (rl * rs) > 0.66
        upright = c.h > 2.0 * c.w
        is_body = (
            (in_band > 1.0 and a > 2.2 and top > 0.9 and bot > -1.0 and not (bar and not upright))
            or (c.h > 2.6 * nib and upright and a > 1.3 and bot > -1.4 and top > 2.6)         # alif
            or (c.h > 3.8 * nib and upright and bot > -3.2)                                    # raised alif
            or (a > 2.2 and top > 3.4 and bot > -1.3 and in_band > 0.25)                       # alif + touching haraka
            or (a > 3.0 and not bar and -1.0 < mid < 2.8 and bot > -1.9)                       # isolated heh, beh ...
            or (a > 4.0 and not bar and c.w > 3.5 * nib and mid > -1.9 and top > 0.3)          # low beh bowl
            or (a > 14 and top > 0.5 and bot > -2.5))
        c.kind = "body" if is_body else "mark"

    if not any(c.kind == "body" for c in comps.values()):
        raise ValueError("No connected letter bodies were found on the baseline.")

    bodies = [c for c in comps.values() if c.kind in ("body", "ornament")]

    # marks belong to the line of the nearest body
    if len(lines) > 1:
        lut = np.zeros(max(comps) + 1, np.uint8)
        for c in bodies:
            lut[c.id] = 1
        bm = lut[lab]
        _, near = cv2.distanceTransformWithLabels((1 - bm).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        ys_b, xs_b = np.nonzero(bm)
        lab_of = np.zeros(near.max() + 1, np.int32)
        lab_of[near[ys_b, xs_b]] = lab[ys_b, xs_b]
        for c in comps.values():
            if c.kind == "mark":
                yy, xx = np.nonzero(lab[c.y:c.y2, c.x:c.x2] == c.id)
                owners = lab_of[near[yy + c.y, xx + c.x]]
                c.line = comps[int(np.bincount(owners).argmax())].line

    for l in lines:
        l.bodies = [c.id for c in sorted((c for c in bodies if c.line == l.id), key=lambda c: -(c.x + c.x2))]
        l.marks = [c.id for c in comps.values() if c.kind == "mark" and c.line == l.id]
    lines = [l for l in lines if l.bodies]
    remap = {l.id: i for i, l in enumerate(lines)}
    for c in comps.values():
        c.line = remap.get(c.line, -1)
        if c.line < 0:
            c.kind = "ignored"
    for i, l in enumerate(lines):
        l.id = i
    return Structure(mask, lab, comps, lines, float(nib), scale, warnings)
