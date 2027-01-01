"""Minimal PDF writer: one page, exact physical size, vector shapes or one lossless image.

Written by hand to control page size precisely. Pages beyond the 200-inch limit of PDF 1.x
use UserUnit."""
from __future__ import annotations

import zlib

import numpy as np


def _doc(objs: list[bytes]) -> bytes:
    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    pos = []
    for i, o in enumerate(objs, 1):
        pos.append(len(out)); out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % p for p in pos)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)
    return bytes(out)


def _stream(d: bytes, data: bytes) -> bytes:
    z = zlib.compress(data, 6)
    return b"<< " + d + b" /Filter /FlateDecode /Length %d >>\nstream\n" % len(z) + z + b"\nendstream"


def _page(w_in, h_in, resources: bytes, content: bytes, extra: list[bytes]) -> bytes:
    unit = 1.0
    while max(w_in, h_in) * 72 / unit > 14400:
        unit += 1
    W, H = w_in * 72 / unit, h_in * 72 / unit
    uu = b" /UserUnit %d" % int(unit) if unit > 1 else b""
    page = b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.4f %.4f]%s /Resources << %s >> /Contents 4 0 R >>" % (W, H, uu, resources)
    return _doc([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>", page, _stream(b"", content)] + extra), W, H


def _size(w_in, h_in):
    unit = 1.0
    while max(w_in, h_in) * 72 / unit > 14400:
        unit += 1
    return w_in * 72 / unit, h_in * 72 / unit


def vector_pdf(shapes, vw: float, vh: float, w_in: float, h_in: float, background=None) -> bytes:
    """shapes: vector.Shape list in view units (y down)."""
    W, H = _size(w_in, h_in)
    sx, sy = W / vw, H / vh
    out = []
    if background is not None:
        out.append("%.4f %.4f %.4f rg 0 0 %.4f %.4f re f" % (*[v / 255 for v in background], W, H))
    out.append("q %.8f 0 0 %.8f 0 %.4f cm" % (sx, -sy, H))
    gs = {}
    f = lambda z: "%.5f %.5f" % (z.real, z.imag)
    for s in shapes:
        key = (round(s.fill_opacity, 4), round(s.stroke_opacity, 4))
        gs.setdefault(key, "G%d" % len(gs))
        out.append("/%s gs" % gs[key])
        ops = []
        for ct in s.contours:
            if not ct.segs:
                continue
            ops.append(f(ct.segs[0][0]) + " m")
            for g in ct.segs:
                ops.append(f(g[1]) + " l" if len(g) == 2 else "%s %s %s c" % (f(g[1]), f(g[2]), f(g[3])))
            if ct.closed:
                ops.append("h")
        if not ops:
            continue
        if s.fill:
            out.append("%.4f %.4f %.4f rg" % tuple(v / 255 for v in s.fill))
        if s.stroke:
            out.append("%.4f %.4f %.4f RG %.5f w %d J %d j" % (*[v / 255 for v in s.stroke], s.stroke_width, s.cap, s.join))
        star = "*" if s.evenodd else ""
        out += ops
        out.append(("B" + star) if s.fill and s.stroke else ("f" + star) if s.fill else "S" if s.stroke else "n")
    out.append("Q")
    ext = b"/ExtGState << " + b" ".join(b"/%s << /ca %.4f /CA %.4f >>" % (n.encode(), k[0], k[1]) for k, n in gs.items()) + b" >>"
    return _page(w_in, h_in, ext, "\n".join(out).encode(), [])[0]
