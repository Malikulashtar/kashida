"""The engine inside a web page.

The same code as the server version runs here under Pyodide (Python compiled for the browser).
Only two things differ: PDF pages arrive already decoded by pdf.js, and outlines are turned into
pixels by the browser's own canvas. Nothing is sent anywhere; files live in this page's memory.
"""
import json
import sys
import tempfile
import traceback
from dataclasses import replace
from pathlib import Path

import js
import numpy as np
from pyodide.ffi import to_js

sys.path.insert(0, "/app")
from app import service                                                     # noqa: E402
from app.core import export, loader, planner, tiffread, vector              # noqa: E402
from app.core.vector import Contour, Shape, VectorDoc                       # noqa: E402

export.MAX_OUT = 160_000_000                                                # a page has less memory than a server
TILE = 2048


def _canvas(w, h):
    if hasattr(js, "OffscreenCanvas"):
        return js.OffscreenCanvas.new(w, h)
    c = js.document.createElement("canvas")
    c.width, c.height = w, h
    return c


def rasterise(doc, width_px, background=None):
    """RGBA picture of the outlines, drawn in tiles by the browser's canvas."""
    H = int(round(doc.height * width_px / doc.width))
    sx, sy = width_px / doc.width, H / doc.height
    css = lambda c: "rgb(%d,%d,%d)" % tuple(int(v) for v in c)
    paths = []
    for s in doc.shapes:
        P = np.array([(z.real, z.imag) for c in s.contours for g in c.segs for z in g])
        if not len(P): continue
        pad = s.stroke_width * 2 if s.stroke else 0
        paths.append((js.Path2D.new(" ".join(vector._d(c.segs, c.closed) for c in s.contours)), s, P.min(0) - pad, P.max(0) + pad))
    out = np.zeros((H, width_px, 4), np.uint8)
    cv = _canvas(min(TILE, width_px), min(TILE, H))
    cx = cv.getContext("2d", to_js({"willReadFrequently": True}, dict_converter=js.Object.fromEntries))
    for y in range(0, H, TILE):
        for x in range(0, width_px, TILE):
            w, h = min(TILE, width_px - x), min(TILE, H - y)
            cx.setTransform(1, 0, 0, 1, 0, 0); cx.globalAlpha = 1
            cx.clearRect(0, 0, TILE, TILE)
            if background is not None:
                cx.fillStyle = css(background); cx.fillRect(0, 0, w, h)
            cx.setTransform(sx, 0, 0, sy, -x, -y)
            for p, s, lo, hi in paths:
                if lo[0] * sx > x + w or hi[0] * sx < x or lo[1] * sy > y + h or hi[1] * sy < y: continue
                if s.fill:
                    cx.globalAlpha = s.fill_opacity; cx.fillStyle = css(s.fill)
                    cx.fill(p, "evenodd" if s.evenodd else "nonzero")
                if s.stroke:
                    cx.globalAlpha = s.stroke_opacity; cx.strokeStyle = css(s.stroke); cx.lineWidth = s.stroke_width
                    cx.lineCap = ("butt", "round", "square")[s.cap]; cx.lineJoin = ("miter", "round", "bevel")[s.join]
                    cx.stroke(p)
            d = cx.getImageData(0, 0, w, h).data
            out[y:y + h, x:x + w] = np.frombuffer(d.to_bytes(), np.uint8).reshape(h, w, 4)
    return out


vector.rasterise = rasterise


def _flatten(rgba, bg):
    """As export.flatten, a band at a time so that large exports fit in memory."""
    out = np.empty((*rgba.shape[:2], 3), np.uint8)
    for y in range(0, len(rgba), 256):
        out[y:y + 256] = _FLAT(rgba[y:y + 256], bg)
    return out


_FLAT, export.flatten = export.flatten, _flatten


def _shapes(items):
    z = lambda g: tuple(complex(g[i], g[i + 1]) for i in range(0, len(g), 2))
    col = lambda c: tuple(c) if c else None
    return [Shape([Contour([z(g) for g in c["segs"]], c["closed"]) for c in s["contours"] if c["segs"]], col(s.get("fill")), col(s.get("stroke")), s.get("stroke_width", 1),
                  s.get("evenodd", False), s.get("fill_opacity", 1), s.get("stroke_opacity", 1), s.get("cap", 0), s.get("join", 0)) for s in items]


class Page(service.Projects):
    """One project at a time, in memory."""
    edited = None                                    # outlines changed by hand, in place of the traced ones
    decoded = None                                   # (page, Source) of a PDF, from pdf.js

    def source(self, pid, page=0):
        if self.meta(pid)["format"] != "pdf":
            return super().source(pid, page)
        if not self.decoded or self.decoded[0] != page:
            raise ValueError("This page is not ready yet.")
        return self.decoded[1]

    def _outlines(self, pid, cfg):
        doc, traced, paper, scan, close = super()._outlines(pid, cfg)
        if self.edited is None:
            return doc, traced, paper, scan, close
        doc = replace(doc, shapes=self.edited)
        if traced:
            traced = dict(traced, outlines=len(doc.shapes), nodes=sum(len(c.segs) for s in doc.shapes for c in s.contours))
        return doc, traced, paper, scan, None


P = Page(Path(tempfile.mkdtemp()))


def _pages_of(data, kind):
    return P.given if kind == "pdf" else loader.pages(data, kind)


def _load(data, name, page=0):
    return P.decoded[1] if loader.sniff(data, name) == "pdf" else loader.load(data, name, page)


service.pages, service.load = _pages_of, _load


def _decode(a, data):
    """A PDF page as pdf.js saw it: curves, or a picture."""
    w_in = a["width_in"]
    if a.get("shapes") is not None:
        try:
            d = vector._finish(VectorDoc(a["w"], a["h"], _shapes(a["shapes"]), None, w_in, a.get("warnings") or []))
        except vector.NotVector as e:
            raise ValueError(str(e)) from None
        src = loader.Source("vector", None, d, None, w_in, tuple(d.warnings))
    else:
        px = np.frombuffer(data, np.uint8).reshape(a["px_h"], a["px_w"], 4)
        src = loader.Source("raster", px, None, a["px_w"] / w_in, w_in, ("Scanned PDF: read as an image at its own resolution.",))
    P.decoded = (a["page"], src)
    P.src.clear(); P.outlines.clear(); P.work.clear()


def open_(a, data):
    P.edited = None; P.src.clear(); P.outlines.clear(); P.work.clear()
    if a.get("pages"):
        P.given = a["pages"]
    return P.create(tiffread.plain(data), a["name"])


def page(a, data):
    _decode(a, data); return {}


def analyse(a, _):
    P.edited = _shapes(a["edited"]) if a.get("edited") is not None else None
    return P.analyse(a["id"], a["settings"])


def plans(a, _):
    m = P.get(a["id"]).an.model
    need = max(0.0, a["target"] - m["width"] / m["ppi"]) * m["ppi"]
    return [planner.plan(m, need, k) for k in planner.STYLES]


def verify(a, _):
    return P.verify(a["id"], a["state"], a["target_width_in"])


def preview(a, _):
    return P.preview(a["id"], a.get("page", 0), tuple(a["area"]) if a.get("area") else None, a.get("rotate", 0), a.get("max", 2600))


def save(a, _):
    bg = tuple(int(a["background"][i:i + 2], 16) for i in (1, 3, 5)) if a.get("background") else None
    return P.output(a["id"], a["state"], a["target_width_in"], a.get("target_height_in"), a["format"], a.get("dpi"), bg)


def spot(a, _):
    return P.spot(a["id"], a["options"])


CALLS = dict(spot=spot, open=open_, page=page, analyse=analyse, plans=plans, verify=verify, preview=preview, save=save)


def call(name, args, data):
    """-> (error, json, bytes). Problems a person can act on come back as plain sentences."""
    try:
        r = CALLS[name](json.loads(args), data.to_bytes() if data is not None else None)
        blob = None
        if isinstance(r, tuple): blob, r = r
        elif isinstance(r, bytes): blob, r = r, None
        return to_js([None, json.dumps(r, ensure_ascii=False), to_js(blob) if blob is not None else None])
    except ValueError as e:
        return to_js([str(e), None, None])
    except MemoryError:
        return to_js(["This is too large for the memory of a web page. Choose a smaller part or a lower resolution.", None, None])
    except Exception:
        traceback.print_exc()
        return to_js(["Something went wrong in the engine with this file. Try another part of the page, or other settings.", None, None])


def warm():
    """Loads the letter model once, so that the first file does not wait for it."""
    from app.core import recogniser
    recogniser.available(); recogniser._dense()
