"""Vector artwork (SVG, vector PDF).

The Bezier outlines are the artwork. A connection that is lengthened is cut out of the outline
where it leaves the right letter and where it enters the left one (de Casteljau: the curves of
the letters stay exactly what they were), the letters are moved apart, and one new bowl is
drawn between the cut points. Every other node only moves sideways.
"""
from __future__ import annotations

import ctypes
import io
from dataclasses import dataclass, field, replace

import numpy as np

from .kashida import edges
from .layout import compute


@dataclass
class Contour:
    segs: list[tuple[complex, ...]]      # (p0, p1) line or (p0, c1, c2, p3) cubic
    closed: bool


@dataclass
class Shape:
    contours: list[Contour]
    fill: tuple | None = (0, 0, 0)
    stroke: tuple | None = None
    stroke_width: float = 1.0
    evenodd: bool = False
    fill_opacity: float = 1.0
    stroke_opacity: float = 1.0
    cap: int = 0
    join: int = 0


@dataclass
class VectorDoc:
    width: float
    height: float
    shapes: list[Shape]
    background: tuple | None = None
    width_in: float | None = None
    warnings: list[str] = field(default_factory=list)


class NotVector(Exception):
    pass


# ------------------------------------------------------------------ reading

def _rect_like(s: Shape, w, h) -> bool:
    if len(s.contours) != 1 or s.stroke or not s.fill:
        return False
    if any(len(g) == 4 for g in s.contours[0].segs) or len(s.contours[0].segs) > 5:
        return False
    p = np.array([g[0] for g in s.contours[0].segs])
    return np.ptp(p.real) > 0.93 * w and np.ptp(p.imag) > 0.93 * h


def _finish(doc: VectorDoc) -> VectorDoc:
    while doc.shapes and _rect_like(doc.shapes[0], doc.width, doc.height):
        doc.background = doc.shapes.pop(0).fill
    doc.shapes = [s for s in doc.shapes if s.contours and (s.fill or s.stroke)]
    if not doc.shapes:
        raise NotVector("No vector outlines were found in this file.")
    return doc


def read_svg(data: bytes) -> VectorDoc:
    from defusedxml import ElementTree as DET
    import svgelements as se
    try:
        root = DET.fromstring(data)
    except Exception as e:
        raise ValueError(f"This SVG cannot be read ({type(e).__name__}).") from None
    warn, tags = [], {str(e.tag).split("}")[-1] for e in root.iter()}
    if tags & {"image"}:
        raise NotVector("This SVG only wraps a bitmap image. Upload the image itself.")
    if tags & {"text", "tspan"}:
        warn.append("Text objects in the SVG are ignored; convert them to outlines first.")
    if tags & {"linearGradient", "radialGradient", "pattern", "filter", "mask", "clipPath"}:
        warn.append("Gradients, masks, clips and filters are not carried over; solid colours are used.")
    svg = se.SVG.parse(io.BytesIO(data), reify=True, ppi=96)
    W, H = float(svg.width or 0), float(svg.height or 0)
    shapes = []
    col = lambda c: None if c is None or c.value is None else (c.red, c.green, c.blue)
    for e in svg.elements():
        if not isinstance(e, se.Shape):
            continue
        vals = e.values or {}
        if vals.get("display") == "none" or vals.get("visibility") == "hidden":
            continue
        p = abs(se.Path(e))
        cts, cur, start = [], [], None
        def flush(closed):
            nonlocal cur
            if cur:
                cts.append(Contour(cur, closed))
            cur = []
        for g in p:
            if isinstance(g, se.Move):
                flush(False); start = complex(g.end)
            elif isinstance(g, se.Close):
                a, b = complex(cur[-1][-1]) if cur else start, start
                if a is not None and b is not None and abs(a - b) > 1e-6:
                    cur.append((a, b))
                flush(True)
            elif isinstance(g, se.Line):
                cur.append((complex(g.start), complex(g.end)))
            elif isinstance(g, se.QuadraticBezier):
                a, q, b = complex(g.start), complex(g.control), complex(g.end)
                cur.append((a, a + (q - a) * 2 / 3, b + (q - b) * 2 / 3, b))
            elif isinstance(g, se.CubicBezier):
                cur.append(tuple(complex(z) for z in (g.start, g.control1, g.control2, g.end)))
            elif isinstance(g, se.Arc):
                cur += [tuple(complex(z) for z in (c.start, c.control1, c.control2, c.end)) for c in g.as_cubic_curves()]
        flush(False)
        fill, stroke = col(e.fill), col(e.stroke)
        op = float(vals.get("opacity", 1) or 1)
        fo = (e.fill.opacity if fill and e.fill.opacity is not None else 1) * op
        so = (e.stroke.opacity if stroke and e.stroke.opacity is not None else 1) * op
        if fill:
            for c in cts:
                if not c.closed:
                    a, b = c.segs[-1][-1], c.segs[0][0]
                    if abs(a - b) > 1e-6 and not stroke: c.segs.append((a, b))
                    if not stroke: c.closed = True
        shapes.append(Shape(cts, fill, stroke, float(e.stroke_width or 1), vals.get("fill-rule") == "evenodd", fo, so,
                            {"round": 1, "square": 2}.get(vals.get("stroke-linecap"), 0), {"round": 1, "bevel": 2}.get(vals.get("stroke-linejoin"), 0)))
    if not W or not H:
        z = np.array([p for s in shapes for c in s.contours for g in c.segs for p in g])
        if not len(z): raise NotVector("No vector outlines were found in this file.")
        W, H = float(z.real.max()), float(z.imag.max())
    unit = str(root.get("width") or "")
    phys = W / 96 if any(unit.endswith(u) for u in ("in", "cm", "mm", "pt", "pc")) else None
    return _finish(VectorDoc(W, H, shapes, None, phys, warn))


def read_pdf(data: bytes, page: int = 0) -> VectorDoc:
    """Raises NotVector for scanned PDFs so the caller can use the raster pipeline."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as r
    pdf = pdfium.PdfDocument(data)
    pg = pdf[page]
    W, H = pg.get_size()
    l0, b0, *_ = pg.get_mediabox()
    shapes, seen = [], dict(image=0.0, text=0)
    I = np.eye(3)

    def mat(o):
        m = r.FS_MATRIX(); r.FPDFPageObj_GetMatrix(o, m)
        return np.array([[m.a, m.c, m.e], [m.b, m.d, m.f], [0, 0, 1]])

    def color(fn, o):
        v = [ctypes.c_uint() for _ in range(4)]
        return (v[0].value, v[1].value, v[2].value, v[3].value) if fn(o, *v) else (0, 0, 0, 255)

    def visit(o, M):
        t = r.FPDFPageObj_GetType(o)
        if t == r.FPDF_PAGEOBJ_FORM:
            N = M @ mat(o)
            for i in range(r.FPDFFormObj_CountObjects(o)):
                visit(r.FPDFFormObj_GetObject(o, i), N)
        elif t == r.FPDF_PAGEOBJ_IMAGE:
            N = M @ mat(o); seen["image"] += abs(np.linalg.det(N[:2, :2])) / (W * H)
        elif t == r.FPDF_PAGEOBJ_TEXT:
            seen["text"] += 1
        elif t == r.FPDF_PAGEOBJ_PATH:
            N = M @ mat(o)
            T = lambda x, y: complex(N[0, 0] * x + N[0, 1] * y + N[0, 2] - l0, H - (N[1, 0] * x + N[1, 1] * y + N[1, 2] - b0))
            fm, st = ctypes.c_int(), ctypes.c_int()
            r.FPDFPath_GetDrawMode(o, fm, st)
            if not fm.value and not st.value:
                return
            cts, cur, last, first, bez = [], [], None, None, []
            for i in range(r.FPDFPath_CountSegments(o)):
                s = r.FPDFPath_GetPathSegment(o, i)
                x, y = ctypes.c_float(), ctypes.c_float(); r.FPDFPathSegment_GetPoint(s, x, y)
                z, k = T(x.value, y.value), r.FPDFPathSegment_GetType(s)
                if k == r.FPDF_SEGMENT_MOVETO:
                    if cur: cts.append(Contour(cur, False))
                    cur, first = [], z
                elif k == r.FPDF_SEGMENT_LINETO:
                    cur.append((last, z))
                else:
                    bez.append(z)
                    if len(bez) == 3:
                        cur.append((cur[-1][-1] if cur else first, *bez)); bez = []
                last = z
                if r.FPDFPathSegment_GetClose(s) and cur:
                    if abs(cur[-1][-1] - first) > 1e-6: cur.append((cur[-1][-1], first))
                    cts.append(Contour(cur, True)); cur = []; last = first
            if cur: cts.append(Contour(cur, False))
            fc = color(r.FPDFPageObj_GetFillColor, o); sc = color(r.FPDFPageObj_GetStrokeColor, o)
            w = ctypes.c_float(); r.FPDFPageObj_GetStrokeWidth(o, w)
            if fm.value and not st.value:
                for c in cts:
                    if not c.closed:
                        if abs(c.segs[-1][-1] - c.segs[0][0]) > 1e-6: c.segs.append((c.segs[-1][-1], c.segs[0][0]))
                        c.closed = True
            shapes.append(Shape(cts, fc[:3] if fm.value else None, sc[:3] if st.value else None,
                                w.value * float(np.sqrt(abs(np.linalg.det(N[:2, :2])))), fm.value == 1, fc[3] / 255, sc[3] / 255))

    for i in range(r.FPDFPage_CountObjects(pg.raw)):
        visit(r.FPDFPage_GetObject(pg.raw, i), I)
    unit = pg.get_mediabox() and 1.0
    if seen["image"] > 0.25:
        raise NotVector("scan")
    warn = ["Live text in the PDF is ignored; convert it to outlines first."] if seen["text"] else []
    if pdf.get_metadata_dict is None: pass
    return _finish(VectorDoc(W, H, shapes, None, W * unit / 72, warn))


# ------------------------------------------------------------------ rasterising (analysis, PNG/TIFF)

def rasterise(doc: VectorDoc, width_px: int, background=None) -> np.ndarray:
    """RGBA via PDFium. Tiles keep very large exports within PDFium's bitmap limits."""
    import pypdfium2 as pdfium
    from .pdfwrite import vector_pdf
    h_px = int(round(doc.height * width_px / doc.width))
    w_in = width_px / 72.0; s = 1.0
    if max(w_in, h_px / 72.0) > 190:
        s = max(w_in, h_px / 72.0) / 190
    pdf = pdfium.PdfDocument(vector_pdf(doc.shapes, doc.width, doc.height, w_in / s, h_px / 72 / s, background))
    pg = pdf[0]
    out = np.zeros((h_px, width_px, 4), np.uint8)
    T = 4096
    W_pt, H_pt = pg.get_size()
    for y in range(0, h_px, T):
        for x in range(0, width_px, T):
            w, h = min(T, width_px - x), min(T, h_px - y)
            crop = (x / s, (h_px - y - h) / s, W_pt - (x + w) / s, y / s)
            bm = pg.render(scale=s, crop=crop, fill_color=(0, 0, 0, 0), rev_byteorder=True, may_draw_forms=False,
                           maybe_alpha=True, prefer_bgrx=False, force_bitmap_format=4)
            a = bm.to_numpy()
            out[y:y + h, x:x + w] = a[:h, :w]
    return out


# ------------------------------------------------------------------ cutting

def _pt(g, t):
    if len(g) == 2:
        return g[0] + (g[1] - g[0]) * t
    a, b, c, d = g; u = 1 - t
    return u ** 3 * a + 3 * u * u * t * b + 3 * u * t * t * c + t ** 3 * d


def _split(g, t):
    if len(g) == 2:
        m = _pt(g, t); return (g[0], m), (m, g[1])
    a, b, c, d = g
    ab, bc, cd = a + (b - a) * t, b + (c - b) * t, c + (d - c) * t
    e, f = ab + (bc - ab) * t, bc + (cd - bc) * t
    m = e + (f - e) * t
    return (a, ab, e, m), (m, f, cd, d)


def _cross(g, x):
    """Parameters where the segment meets the vertical line at x."""
    if len(g) == 2:
        dx = g[1].real - g[0].real
        ts = [] if abs(dx) < 1e-12 else [(x - g[0].real) / dx]
    else:
        a, b, c, d = (z.real for z in g)
        ts = [r.real for r in np.roots([-a + 3 * b - 3 * c + d, 3 * a - 6 * b + 3 * c, -3 * a + 3 * b, a - x]) if abs(r.imag) < 1e-9]
    return sorted(t for t in ts if 0 <= t < 1)


def _tangent(g, t):
    if len(g) == 2: return g[1] - g[0]
    a, b, c, d = g; u = 1 - t
    v = 3 * u * u * (b - a) + 6 * u * t * (c - b) + 3 * t * t * (d - c)
    return v if abs(v) > 1e-9 else d - a


@dataclass
class Portion:
    segs: list
    piece: str | None = None             # rigid piece it travels with
    site: str | None = None              # or: the edge of this connection
    edge: int = 0                        # -1 upper edge, +1 lower edge, 0 centre line of a stroked path
    leftward: bool = True                # direction of travel along the outline
    inside: str | None = None            # a small hole inside this connection


class VectorPieces:
    """Outlines divided at both ends of every connection."""

    def __init__(self, doc: VectorDoc, model: dict, pid: np.ndarray, owners: list[str], scale: float):
        self.doc, self.model, self.k = doc, model, scale          # scale = model px per view unit
        self.pid, self.owners = pid, owners
        self.unsafe: set[str] = set()
        self.zones: dict[tuple[str, int], list] = {}
        sites = {s["id"]: s for s in model["sites"]}
        while True:
            self.items, bad = self._divide([s for s in model["sites"] if s["id"] not in self.unsafe])
            if not bad:
                break
            self.unsafe |= bad
        self._measure(sites)

    def _owner(self, segs):
        votes, (H, W) = {}, self.pid.shape
        for g in segs:
            for t in (0.17, 0.5, 0.83):
                z = _pt(g, t) * self.k
                x, y = int(round(z.real)), int(round(z.imag))
                if 0 <= x < W and 0 <= y < H and self.pid[y, x]:
                    v = self.pid[y, x]
                    votes[v] = votes.get(v, 0) + abs(g[-1] - g[0]) + 1e-6
        return self.owners[max(votes, key=votes.get)] if votes else None

    def _divide(self, sites):
        k, nib = self.k, self.model["nib"]
        items, bad, done = [], set(), {s["id"]: 0 for s in sites}
        near = 0.35 * nib
        for sh in self.doc.shapes:
            cts = []
            for ct in sh.contours:
                P = np.array([(min(z.real for z in g), max(z.real for z in g), min(z.imag for z in g), max(z.imag for z in g)) for g in ct.segs]) * k
                bx0, bx1, by0, by1 = P[:, 0].min(), P[:, 1].max(), P[:, 2].min(), P[:, 3].max()
                cuts, inside = [], None                              # (segment, t, site, edge, end)
                for s in sites:
                    z = s["zone"]
                    if bx1 < z["left"] or bx0 > z["right"] or by1 < min(z["top"]) - near or by0 > max(z["bot"]) + near:
                        continue
                    if bx0 > z["left"] and bx1 < z["right"]:
                        if ct.closed and by0 > min(z["top"]) - near and by1 < max(z["bot"]) + near:
                            inside = s["id"]
                        continue
                    mine = []
                    for end, i0 in (("right", 0), ("left", -1)):
                        x, tol = z[end] / k, 0.1 * nib + 1.2
                        found = []
                        for i in np.flatnonzero((P[:, 0] <= z[end]) & (P[:, 1] >= z[end])):
                            for t in _cross(ct.segs[i], x):
                                found.append((int(i), t, _pt(ct.segs[i], t).imag * k))
                        # other edges of the letters may lie close by; the stroke's own two are known
                        pick = lambda y, tol: min((f for f in found if abs(f[2] - y) <= tol), key=lambda f: abs(f[2] - y), default=None)
                        if ct.closed:
                            u, l = pick(z["top"][i0], tol), pick(z["bot"][i0], tol)
                            if u and l and u != l:
                                mine += [(*u[:2], s["id"], -1, end), (*l[:2], s["id"], 1, end)]
                            elif u or l:
                                bad.add(s["id"])
                        else:
                            c = pick((z["top"][i0] + z["bot"][i0]) / 2, 0.4 * nib)
                            if c: mine.append((*c[:2], s["id"], 0, end))
                    if len(mine) == (4 if ct.closed else 2):
                        cuts += mine
                    elif mine:
                        bad.add(s["id"])
                if not cuts:
                    cts.append((ct.closed, [Portion(ct.segs, self._owner(ct.segs), inside=inside)])); continue
                cuts.sort(key=lambda c: (c[0], c[1]))
                pieces, cur, ci = [], [], 0
                for i, g in enumerate(ct.segs):
                    rest, at = g, 0.0
                    while ci < len(cuts) and cuts[ci][0] == i:
                        t = cuts[ci][1]
                        a, rest = _split(rest, (t - at) / (1 - at)); at = t
                        cur.append(a); pieces.append(cur); cur = []; ci += 1
                    cur.append(rest)
                n = len(cuts)
                if ct.closed:                                        # piece i runs from cut i-1 to cut i
                    pieces[0] = cur + pieces[0]
                    ends = [(cuts[i - 1], cuts[i]) for i in range(n)]
                else:
                    pieces.append(cur)
                    ends = [(cuts[i - 1] if i else None, cuts[i] if i < n else None) for i in range(n + 1)]
                parts = []
                for segs, (a, b) in zip(pieces, ends):
                    if a and b and a[2] == b[2] and a[3] == b[3] and a[4] != b[4]:
                        z = next(s for s in sites if s["id"] == a[2])["zone"]
                        x = np.array([_pt(g, t).real for g in segs for t in (0.0, 0.5, 1.0)]) * k
                        if x.min() >= z["left"] - 0.05 * nib and x.max() <= z["right"] + 0.05 * nib:
                            parts.append(Portion(segs, None, a[2], a[3], a[4] == "right")); done[a[2]] += 1
                            continue
                    parts.append(Portion(segs, self._owner(segs)))
                cts.append((ct.closed, parts))
            items.append((sh, cts))
        for s in sites:
            n = done[s["id"]]
            if s["id"] not in bad and not (n and n % 2 == 0 or n == 1 and any(p.site == s["id"] and p.edge == 0 for _, c in items for _, ps in c for p in ps)):
                bad.add(s["id"])
        return items, bad

    def _measure(self, sites):
        """The exact outline, not the picture of it, is what new strokes are measured from."""
        for _, cts in self.items:
            for _, parts in cts:
                for p in parts:
                    if not p.site or not p.edge:
                        continue
                    z = sites[p.site]["zone"]
                    q = np.array([_pt(g, t) for g in p.segs for t in np.linspace(0, 1, 13)]) * self.k
                    if not p.leftward: q = q[::-1]
                    u = np.maximum.accumulate(np.clip(z["right"] - q.real, 0, z["len"]))
                    v = np.interp(np.linspace(0, z["len"], len(z["top"])), u, q.imag)
                    v[0], v[-1] = q[0].imag, q[-1].imag
                    z["top" if p.edge < 0 else "bot"] = [round(float(a), 3) for a in v]

    # -- the new stroke ----------------------------------------------------------------------------
    def new_edge(self, site: dict, L: float, edge: int, curve: float) -> np.ndarray:
        """Points of one edge of an opened connection, right to left: distance from its right end, height (px)."""
        z, nib = site["zone"], self.model["nib"]
        S = z["len"] + L
        n = int(np.ceil(S / (0.04 * nib)))
        u = np.linspace(0, S, n + 1)
        t, b = edges(z, L, u, nib, self.model["hand"]["curve"], curve)
        return np.stack([u, t if edge < 0 else b if edge > 0 else (t + b) / 2], 1)

    # -- editor preview ----------------------------------------------------------------------------
    def parts(self) -> list[dict]:
        """The divided outlines in model px. Each part starts at (x, y) and goes on in relative
        steps, so the browser can set every letter anywhere without rounding it again."""
        out = []
        for sh, cts in self.items:
            cs = []
            for closed, parts in cts:
                ps = []
                for p in parts:
                    a = p.segs[0][0] * self.k
                    d = dict(x=round(a.real, 3), y=round(a.imag, 3), d=_rel(p.segs, self.k))
                    if p.site: d.update(site=p.site, edge=p.edge, left=p.leftward)
                    else: d.update(piece=p.piece)
                    if p.inside: d.update(inside=p.inside)
                    ps.append(d)
                cs.append(dict(closed=closed, parts=ps))
            out.append(dict(contours=cs, fill=_hex(sh.fill), stroke=_hex(sh.stroke), stroke_width=sh.stroke_width * self.k, evenodd=sh.evenodd,
                            fill_opacity=sh.fill_opacity, stroke_opacity=sh.stroke_opacity))
        return out

    # -- final artwork -----------------------------------------------------------------------------
    def stitched(self, state: dict, target_w_px: float | None) -> VectorDoc:
        from .trace import fit                                       # few, clean nodes for the new edges
        m = self.model
        nib = m["nib"]
        state = {**state, "sites": {i: v for i, v in (state.get("sites") or {}).items() if i not in self.unsafe}}
        sh = compute(m, state)
        most = max(sh.line_added.values(), default=0)
        W = max(target_w_px or 0, m["width"] + most)
        extra = W - m["width"]
        off = {l["id"]: extra - (extra - sh.line_added[l["id"]]) / 2 for l in m["lines"]}
        line_of = {p["id"]: p["line"] for p in m["pieces"] + m["marks"]}
        shift = {**sh.pieces, **sh.marks}
        sites = {s["id"]: s for s in m["sites"]}
        lens, sags = state.get("sites") or {}, state.get("sag") or {}
        length = lambda i: int(round(lens.get(i, 0)))
        move_site = lambda i: off[sites[i]["line"]] - sh.sites[i]
        cache = {}

        def bowl(sid, edge):
            if (sid, edge) not in cache:
                q = self.new_edge(sites[sid], length(sid), edge, float(sags.get(sid, 1.0)))
                p = np.stack([-q[:, 0], q[:, 1]], 1)
                unit = lambda v: v / max(np.hypot(*v), 1e-9)
                cache[sid, edge] = fit(p, unit(p[1] - p[0]), unit(p[-2] - p[-1]), 0.006 * nib, 0.04 * nib, nib)
            return cache[sid, edge]

        shapes = []
        for s, cts in self.items:
            res = []
            for closed, parts in cts:
                known = [p.piece for p in parts if p.piece]
                segs, made = [], []
                for p in parts:
                    if p.inside and length(p.inside) > 0:
                        continue
                    if p.site and length(p.site) > 0:
                        x0 = sites[p.site]["zone"]["right"] + move_site(p.site)
                        new = [tuple(complex(x0 + v[0], v[1]) / self.k for v in g) for g in bowl(p.site, p.edge)]
                        if not p.leftward:
                            new = [g[::-1] for g in new[::-1]]
                        segs += new; made += [True] * len(new)
                        continue
                    if p.site: d = move_site(p.site)
                    elif p.piece or known: d = off[line_of[p.piece or known[0]]] - shift[p.piece or known[0]]
                    else: continue
                    segs += [tuple(z + d / self.k for z in g) for g in p.segs]; made += [False] * len(p.segs)
                if segs: res.append(Contour(_weld(segs, made, closed), closed))
            if res: shapes.append(replace(s, contours=res))
        return VectorDoc(W / self.k, self.doc.height, shapes, self.doc.background)


def _weld(segs, made, closed):
    """Neighbouring parts end on the same point to within a rounding error; make it the same point.
    The new stroke gives way, never the letter."""
    out = list(segs)
    for i in range(0 if closed else 1, len(out)):
        a, b = out[i - 1], out[i]
        if a[-1] == b[0] or i == 0 and abs(a[-1] - b[0]) > 0.02 * abs(b[-1] - b[0]) + 1e-2:
            continue
        if made[i - 1] and not made[i]:
            out[i - 1] = (*a[:-1], b[0])
        else:
            out[i] = (a[-1], *b[1:])
    return out


def _rel(segs, k, nd=3):
    """Relative path commands, scaled by k, with rounding carried forward so that it never adds up."""
    num = lambda v: f"{v:.{nd}f}".rstrip("0").rstrip(".") or "0"
    out, at = [], segs[0][0] * k
    at = complex(round(at.real, nd), round(at.imag, nd))
    for g in segs:
        q = [complex(round((z * k - at).real, nd), round((z * k - at).imag, nd)) for z in g[1:]]
        out.append(("l" if len(q) == 1 else "c") + " ".join(f"{num(z.real)} {num(z.imag)}" for z in q))
        at += q[-1]
    return "".join(out)


def _d(segs, closed, nd=3):
    f = lambda z: f"{z.real:.{nd}f} {z.imag:.{nd}f}"
    s = ["M" + f(segs[0][0])]
    for g in segs:
        s.append("L" + f(g[1]) if len(g) == 2 else f"C{f(g[1])} {f(g[2])} {f(g[3])}")
    return "".join(s) + ("Z" if closed else "")


def _hex(c):
    return None if c is None else "#%02x%02x%02x" % tuple(int(v) for v in c)


def write_svg(doc: VectorDoc, w_in: float, h_in: float, background=None) -> bytes:
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w_in:.6g}in" height="{h_in:.6g}in" '
           f'viewBox="0 0 {doc.width:.4f} {doc.height:.4f}">']
    bg = background if background is not None else doc.background
    if bg is not None:
        out.append(f'<rect width="100%" height="100%" fill="{_hex(bg)}"/>')
    for s in doc.shapes:
        a = f'fill="{_hex(s.fill) or "none"}"'
        if s.evenodd: a += ' fill-rule="evenodd"'
        if s.fill_opacity < 1: a += f' fill-opacity="{s.fill_opacity:.4g}"'
        if s.stroke:
            a += (f' stroke="{_hex(s.stroke)}" stroke-width="{s.stroke_width:.5g}" stroke-linecap="{["butt", "round", "square"][s.cap]}"'
                  f' stroke-linejoin="{["miter", "round", "bevel"][s.join]}"')
            if s.stroke_opacity < 1: a += f' stroke-opacity="{s.stroke_opacity:.4g}"'
        out.append(f'<path {a} d="{" ".join(_d(c.segs, c.closed, 4) for c in s.contours)}"/>')
    out.append("</svg>")
    return "\n".join(out).encode()
