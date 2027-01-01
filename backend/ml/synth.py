"""Synthetic training lines for the join recogniser.

Open-licensed Naskh fonts are used ONLY here, to obtain connected Naskh shapes whose joins
are known exactly. Outlines are bent, sheared, thickened and re-spaced to imitate a hand.
No font is ever used to produce the user's artwork.

    python synth.py --fonts DIR --corpus corpus.txt --out data.npz --lines 4000
"""
import argparse
import os
import random
import sys
from multiprocessing import Pool

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.core import letters  # noqa: E402
from app.core.candidates import find_all  # noqa: E402
from app.core.patches import attach_kind_lut, patch, scalars  # noqa: E402
from app.core.structure import analyse  # noqa: E402

TAT = "\u0640"
TOUCH = float(os.environ.get("TOUCH", "0.15"))
_fonts = {}


def load_font(path):
    if path not in _fonts:
        import uharfbuzz as hb
        from fontTools.pens.recordingPen import DecomposingRecordingPen
        from fontTools.ttLib import TTFont
        tt = TTFont(path)
        _fonts[path] = (hb.Font(hb.Face(hb.Blob.from_file_path(path))), tt.getGlyphSet(), tt.getGlyphOrder(),
                        tt["head"].unitsPerEm, DecomposingRecordingPen, {})
    return _fonts[path]


def glyph_polys(fd, gid):
    _, gs, order, upm, Pen, cache = fd
    if gid in cache:
        return cache[gid]
    pen = Pen(gs)
    gs[order[gid]].draw(pen)
    polys, cur, p0 = [], [], None
    for op, a in pen.value:
        if op == "moveTo":
            cur = [a[0]]; p0 = a[0]
        elif op == "lineTo":
            q = cur[-1]; n = max(1, int(np.hypot(a[0][0] - q[0], a[0][1] - q[1]) / (upm * .02)))
            cur += [(q[0] + (a[0][0] - q[0]) * t / n, q[1] + (a[0][1] - q[1]) * t / n) for t in range(1, n + 1)]
        elif op == "qCurveTo":
            pts = list(a)
            q = cur[-1]
            offs, end = pts[:-1], pts[-1]
            for i, o in enumerate(offs):
                e = end if i == len(offs) - 1 else ((o[0] + offs[i + 1][0]) / 2, (o[1] + offs[i + 1][1]) / 2)
                for t in np.linspace(0, 1, 7)[1:]:
                    cur.append(((1 - t) ** 2 * q[0] + 2 * t * (1 - t) * o[0] + t * t * e[0],
                                (1 - t) ** 2 * q[1] + 2 * t * (1 - t) * o[1] + t * t * e[1]))
                q = e
        elif op == "curveTo":
            q = cur[-1]; b, c, d = a
            for t in np.linspace(0, 1, 9)[1:]:
                u = 1 - t
                cur.append(tuple(u ** 3 * q[i] + 3 * u * u * t * b[i] + 3 * u * t * t * c[i] + t ** 3 * d[i] for i in (0, 1)))
        elif op in ("closePath", "endPath"):
            if len(cur) > 2:
                polys.append(np.array(cur, float))
            cur = []
    cache[gid] = polys
    return polys


def shape(fd, word):
    import uharfbuzz as hb
    buf = hb.Buffer(); buf.add_str(word); buf.guess_segment_properties()
    buf.direction, buf.script, buf.language = "rtl", "Arab", "ar"
    hb.shape(fd[0], buf, {"kern": True, "liga": True})
    return buf.glyph_infos, buf.glyph_positions


def joins_of(word):
    """[(index of right letter, index of left letter, right family, left family, left final)]"""
    out, i = [], 0
    base = [(j, ch) for j, ch in enumerate(word) if letters.is_letter(ch)]
    pos = 0
    for part in letters.word_parts("".join(ch for _, ch in base)):
        idx = base[pos:pos + len(part)]; pos += len(part)
        n = len(idx)
        for a in range(n - 1):
            out.append((idx[a][0], idx[a + 1][0], letters.family(idx[a][1], False),
                        letters.family(idx[a + 1][1], a + 1 == n - 1), a + 1 == n - 1, a == 0))
    return out


def make_line(fd, words, rng: random.Random):
    """Returns polygons (in font units, y up) and joins with their positions."""
    upm = fd[3]
    x = 0.0
    polys, joins = [], []
    for w in words:
        js = joins_of(w)
        # sprinkle authored tatweels so long joins are represented
        if js and rng.random() < 0.55:
            j = rng.choice(js)
            if not (j[2] == "lam" and j[3] == "alef"):
                k = j[0] + 1
                while k < len(w) and not letters.is_letter(w[k]):
                    k += 1
                n = rng.choice([1, 1, 2, 3, 4, 6])
                w = w[:k] + TAT * n + w[k:]
                js = joins_of(w)
        infos, pos = shape(fd, w)
        gx, gy, xx, yy = [], [], x, 0.0
        for info, p in zip(infos, pos):
            gx.append(xx); gy.append(yy + p.y_offset)
            for poly in glyph_polys(fd, info.codepoint):
                polys.append((poly + [xx + p.x_offset, yy + p.y_offset], info.cluster))
            xx += p.x_advance
        # cluster -> horizontal extent of its base glyphs
        ext = {}
        for info, p, g0, g1 in zip(infos, pos, gx, gy):
            if p.x_advance > 0:
                e = ext.setdefault(info.cluster, [g0, g0 + p.x_advance, g1])
                e[0] = min(e[0], g0); e[1] = max(e[1], g0 + p.x_advance)
        cl = sorted(ext)
        owner = lambda i: max([c for c in cl if c <= i], default=None)
        for r, l, fr, fl, fin, ini in js:
            cr, clf = owner(r), owner(l)
            if cr is None or clf is None:
                continue
            if cr == clf:                       # ligature: no stretchable join
                joins.append(None); continue
            joins.append(dict(xl=ext[clf][1], xr=ext[cr][0], y=(ext[clf][2] + ext[cr][2]) / 2, fr=fr, fl=fl, fin=fin, ini=ini))
        # Words were laid out left to right here; order does not matter to the detector.
        # In real hands neighbouring words often touch; those contacts are not joins.
        x = xx + upm * (rng.uniform(-0.2, 0.0) if rng.random() < TOUCH else rng.uniform(0.02, 0.28))
    return polys, joins, x


def hand_warp(rng, W, H, nib):
    """Smooth displacement field, in px."""
    amp = rng.uniform(0.1, 0.55) * nib
    gw, gh = max(3, int(W / (rng.uniform(3, 7) * nib))), max(3, int(H / (rng.uniform(3, 6) * nib)))
    npr = np.random.default_rng(rng.randrange(1 << 30))
    fx = cv2.resize(npr.normal(0, 1, (gh, gw)).astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC) * amp * .7
    fy = cv2.resize(npr.normal(0, 1, (gh, gw)).astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC) * amp
    return fx, fy


def render(fd, words, seed):
    rng = random.Random(seed)
    polys, joins, width = make_line(fd, words, rng)
    upm = fd[3]
    sc = rng.uniform(0.09, 0.15) * 1000 / upm * 1.6
    nib = 12
    sx, sy = sc * rng.uniform(.88, 1.15), sc * rng.uniform(.9, 1.12)
    shear, rot = rng.uniform(-.12, .12), rng.uniform(-.02, .02)
    M = 60
    W, H = int(width * sx + 2 * M + 80), int(upm * 2.6 * sy + 2 * M)
    if W > 5000:
        return None
    y0 = H * 0.55
    fx, fy = hand_warp(rng, W, H, nib)

    def T(p):
        p = np.asarray(p, float)
        q = np.empty_like(p)
        q[:, 0] = p[:, 0] * sx + shear * p[:, 1] * sy + M
        q[:, 1] = y0 - p[:, 1] * sy + rot * p[:, 0] * sx
        ix = np.clip(q[:, 0].astype(int), 0, W - 1); iy = np.clip(q[:, 1].astype(int), 0, H - 1)
        q[:, 0] += fx[iy, ix]; q[:, 1] += fy[iy, ix]
        return q

    img = np.zeros((H, W), np.uint8)
    by = {}
    for poly, cl in polys:
        by.setdefault(cl, []).append(poly)
    # one glyph at a time so overlaps merge instead of cancelling
    i = 0
    while i < len(polys):
        j = i
        layer_pts = []
        cl = polys[i][1]
        while j < len(polys) and polys[j][1] == cl and j - i < 40:
            layer_pts.append(np.rint(T(polys[j][0]) * 16).astype(np.int32)); j += 1
        # contours of one glyph contain holes: use signed area to separate
        solid = np.zeros_like(img)
        outer = [p for p in layer_pts if cv2.contourArea(p.astype(np.float32), True) * ORIENT.get(id(fd), 1) > 0]
        inner = [p for p in layer_pts if cv2.contourArea(p.astype(np.float32), True) * ORIENT.get(id(fd), 1) <= 0]
        for p in outer:
            cv2.fillPoly(solid, [p], 255, cv2.LINE_AA, 4)
        for p in inner:
            hole = np.zeros_like(img); cv2.fillPoly(hole, [p], 255, cv2.LINE_AA, 4)
            solid = np.minimum(solid, 255 - hole)
        img = np.maximum(img, solid)
        i = j
    f = img.astype(np.float32) / 255
    # pen pressure: threshold a blurred image against a slowly varying level
    s = rng.uniform(.8, 2.2)
    f = cv2.GaussianBlur(f, (0, 0), s)
    npr = np.random.default_rng(seed)
    lev = .5 + rng.uniform(-.14, .14) + cv2.resize(npr.normal(0, .07, (4, max(4, W // 90))).astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC)
    rough = cv2.resize(npr.normal(0, rng.uniform(0, .09), (H // 3, W // 3)).astype(np.float32), (W, H))
    d = np.clip((f - lev + rough) * 3 + .5, 0, 1).astype(np.float32)
    J = []
    for j in joins:
        if j is None:
            continue
        a, b = T([[j["xl"], j["y"]], [j["xr"], j["y"]]])
        J.append({**j, "x0": min(a[0], b[0]), "x1": max(a[0], b[0]), "yy": (a[1] + b[1]) / 2})
    return d, J


ORIENT = {}


def _orient(fd):
    """TrueType and CFF use opposite winding for outer contours."""
    if id(fd) in ORIENT:
        return
    tot = 0
    for ch in "بدر":
        for info in shape(fd, ch)[0]:
            ps = glyph_polys(fd, info.codepoint)
            if ps:
                p = max(ps, key=lambda q: abs(cv2.contourArea(q.astype(np.float32))))
                tot += np.sign(cv2.contourArea((p * [1, -1]).astype(np.float32), True))
    ORIENT[id(fd)] = 1 if tot >= 0 else -1


def sample(args):
    path, fi, words, seed = args
    try:
        fd = load_font(path); _orient(fd)
        r = render(fd, words, seed)
        if r is None:
            return None
        d, J = r
        s = analyse(d, 0.5, 0.35, True, 1)
        attach_kind_lut(s)
        P, S, Y = [], [], []
        ks = find_all(s)
        for k in ks:
            if k.reject in ("loop", "no_letter_right", "no_letter_left"):
                continue
            x0, x1, x, y = (v / s.scale for v in (k.x0, k.x1, k.x, (k.top + k.bot) / 2))
            nb = s.nib / s.scale
            best, bd = None, 9e9
            for j in J:
                gap = max(0, j["x0"] - x1, x0 - j["x1"]) / nb      # distance strand <-> join
                dy = abs(y - j["yy"]) / nb
                off = max(0, j["x0"] - x, x - j["x1"]) / nb
                dd = gap * 2 + off * .5 + max(0, dy - 1.0)
                if dd < bd:
                    best, bd = j, dd
            if best is not None and bd < 0.75:
                Y.append((1, letters.FAMILIES.index(best["fr"]), letters.FAMILIES.index(best["fl"]), int(best["fin"]), fi))
            elif bd < 1.4:
                continue                                              # ambiguous: do not teach it
            else:
                Y.append((0, -1, -1, -1, fi))
            P.append(patch(s, k)); S.append(scalars(k))
        if not P:
            return None
        return np.stack(P), np.stack(S), np.array(Y, np.int16)
    except Exception as e:  # a malformed synthetic line is simply skipped
        return str(e)[:80]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fonts", required=True); ap.add_argument("--corpus", required=True)
    ap.add_argument("--out", required=True); ap.add_argument("--lines", type=int, default=3000)
    ap.add_argument("--seed", type=int, default=1); ap.add_argument("--procs", type=int, default=4)
    a = ap.parse_args()
    fonts = sorted(os.path.join(a.fonts, f) for f in os.listdir(a.fonts) if f.endswith((".ttf", ".otf")))
    words = [w for w in open(a.corpus, encoding="utf8").read().split() if 1 < len(letters.clean(w)) < 11]
    rng = random.Random(a.seed)
    jobs = []
    for i in range(a.lines):
        fi = i % len(fonts); st = rng.randrange(len(words) - 8)
        ws = words[st:st + rng.randint(3, 6)] if rng.random() < .7 else rng.sample(words, 5)
        if rng.random() < .3:
            ws = [letters.clean(w) for w in ws]
        jobs.append((fonts[fi], fi, ws, a.seed * 1000003 + i))
    P, S, Y, bad = [], [], [], {}
    with Pool(a.procs) as pool:
        for r in pool.imap_unordered(sample, jobs, chunksize=8):
            if isinstance(r, tuple):
                P.append(r[0]); S.append(r[1]); Y.append(r[2])
            else:
                bad[r] = bad.get(r, 0) + 1
    P, S, Y = np.concatenate(P), np.concatenate(S), np.concatenate(Y)
    np.savez_compressed(a.out, P=P, S=S, Y=Y, fonts=np.array([os.path.basename(f) for f in fonts]))
    print("samples", len(Y), "joins", int(Y[:, 0].sum()), "skipped", bad)


if __name__ == "__main__":
    main()
