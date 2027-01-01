"""The engine inside a web page.

The same code as the server version runs here under Pyodide (Python compiled for the browser).
Only two things differ: PDF pages arrive already decoded by pdf.js, and outlines are turned into
pixels by the browser's own canvas. Nothing is sent anywhere; files live in this page's memory.
"""
import json
import shutil
import sys
import tempfile
import traceback
from collections import OrderedDict
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import cv2
import js
import numpy as np
from pyodide.ffi import to_js

sys.path.insert(0, "/app")
from app import service                                                     # noqa: E402
from app.core import export, loader, packed, planner, tiffread, vector       # noqa: E402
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


class Missing(Exception):
    """The page gives the engine whatever it has let go of, and asks again."""


class Page(service.Projects):
    """Files and artworks in memory. Only the last few are kept; the web page holds everything and can
    give any of it back: a file, a decoded PDF page, or the packed outlines of an artwork."""
    FILES, WORKS, LIGHT, PIXELS = 3, 2, 24, 90_000_000

    def __init__(self, root):
        super().__init__(root)
        self.given = {}                              # file -> pages of a PDF, from pdf.js
        self.decoded = OrderedDict()                 # (file, page) -> Source of a PDF page
        self.asks = {}                               # artwork -> (file, settings, outlines changed by hand)
        self.light = OrderedDict()                   # artwork -> Work made from packed outlines
        self.files = OrderedDict()                   # file -> what is known about it

    # an artwork is named "file.number"
    def dir(self, pid):
        return super().dir(pid[:16])

    def meta(self, pid):
        if pid[:16] not in self.files: raise Missing("file")
        self.files.move_to_end(pid[:16])
        return self.files[pid[:16]]

    def settings(self, pid):
        return self.asks[pid][1]

    def drop(self, pid):
        if self.files.pop(pid, None): shutil.rmtree(self.root / pid, ignore_errors=True)
        self.given.pop(pid, None)
        for d in (self.decoded, self.src, self.outlines):
            for k in [k for k in d if k[0][:16] == pid]: del d[k]
        for d in (self.work, self.light, self.asks):
            for k in [k for k in d if k[:16] == pid]: del d[k]

    def source(self, pid, page=0):
        pid = pid[:16]
        pdf = self.meta(pid)["format"] == "pdf"
        cache = self.decoded if pdf else self.src
        if (pid, page) not in cache:
            if pdf: raise Missing("page")
            self.src[pid, page] = service.load((self.dir(pid) / f"original.{self.meta(pid)['format']}").read_bytes(), self.meta(pid)["name"], page)
        cache.move_to_end((pid, page))
        self.room()
        return cache[pid, page]

    def room(self):
        """Large pictures make way for each other."""
        px = lambda s: s.rgba.shape[0] * s.rgba.shape[1] if s.kind == "raster" else 1_000_000
        for c in (self.decoded, self.src):
            while len(c) > 1 and sum(px(s) for s in c.values()) > self.PIXELS: c.popitem(last=False)

    def analyse(self, pid, settings, edited=None):
        self.asks[pid] = (pid[:16], settings, _shapes(edited) if edited is not None else None)
        try:
            self.work.pop(pid, None)
            return self.payload(pid, self.get(pid))
        except BaseException:
            self.asks.pop(pid, None)
            raise

    def get(self, pid):
        """The artwork as read from the page."""
        w = self.work.get(pid)
        if w is None:
            if pid not in self.asks: raise Missing("reading")
            w = self._compute(pid)
            self._put(self.work, pid, w, self.WORKS)
            self.asks = {k: v for k, v in self.asks.items() if k in self.work}
        return w

    def finish(self, a):
        """The artwork, or as much of it as finishing needs, at the written size."""
        w = self.work.get(a["id"]) or self.light.get(a["id"])
        if w is None: raise Missing("outlines")
        m = w.an.model
        m["ppi"] = m["width"] / a["width_in"]
        return w

    def _outlines(self, pid, cfg):
        doc, traced, paper, scan, close = super()._outlines(pid, cfg)
        edited = self.asks[pid][2]
        if edited is None:
            return doc, traced, paper, scan, close
        doc = replace(doc, shapes=edited)
        if traced:
            traced = dict(traced, outlines=len(doc.shapes), nodes=sum(len(c.segs) for s in doc.shapes for c in s.contours))
        return doc, traced, paper, scan, None


class Finishing:
    """`output` and `verify` ask for the artwork through get(); this one is content with the packed outlines."""
    def __init__(self, a): self.w = P.finish(a)
    def get(self, pid): return self.w


P = Page(Path(tempfile.mkdtemp()))
LOADED = [None]                                       # the page of a PDF that is being opened


def _pages_of(data, kind):
    return LOADED[0]["pages"] if kind == "pdf" else loader.pages(data, kind)


def _load(data, name, page=0):
    if loader.sniff(data, name) != "pdf":
        return loader.load(data, name, page)
    q = LOADED[0]["pages"][0]                         # its pages come later, one by one
    return loader.Source("vector", None, VectorDoc(q["w"], q["h"], [], None, q["width_in"]), None, q["width_in"], ())


service.pages, service.load = _pages_of, _load


def _decode(a, data):
    """A PDF page as pdf.js saw it: curves, or a picture."""
    w_in = a["width_in"]
    if a.get("shapes") is not None:
        try:
            d = vector._finish(VectorDoc(a["w"], a["h"], _shapes(a["shapes"]), None, w_in, a.get("warnings") or []))
        except vector.NotVector as e:
            raise ValueError(str(e)) from None
        return loader.Source("vector", None, d, None, w_in, tuple(d.warnings))
    px = np.frombuffer(data, np.uint8).reshape(a["px_h"], a["px_w"], 4)
    return loader.Source("raster", px, None, a["px_w"] / w_in, w_in, ("Scanned PDF: read as an image at its own resolution.",))


def open_(a, data):
    """A file under the name the web page gave it."""
    P.drop(a["id"]); LOADED[0] = a
    P.files[a["id"]] = m = P.create(tiffread.plain(data), a["name"], a["id"])
    while len(P.files) > P.FILES: P.drop(next(iter(P.files)))
    return m


def page(a, data):
    P.meta(a["id"])
    P.decoded[a["id"], a["page"]] = _decode(a, data); P.decoded.move_to_end((a["id"], a["page"])); P.room()
    return {}


def about(a, _):
    return P.meta(a["id"])


def lines(a, _):
    """The written lines of a page, and a small picture of it."""
    f = P.lines(a["id"], a["page"])
    s = P.source(a["id"], a["page"])
    rgba = vector.rasterise(s.doc, 1400, s.doc.background or (255, 255, 255)) if s.kind == "vector" else s.rgba
    k = min(1, 1400 / max(rgba.shape[:2]))
    if k < 1: rgba = cv2.resize(rgba, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    pic = cv2.cvtColor(export.flatten(rgba, (255, 255, 255)), cv2.COLOR_RGB2BGR)
    return cv2.imencode(".jpg", pic, [cv2.IMWRITE_JPEG_QUALITY, 82])[1].tobytes(), f


def analyse(a, _):
    r = P.analyse(a["id"], a["settings"], a.get("edited"))
    return packed.pack(P.work[a["id"]].vec), r


def unpack(a, data):
    """An artwork that was read before, from its packed outlines."""
    v = packed.unpack(data, a["model"])
    t = a["model"].get("traced")
    P._put(P.light, a["id"], service.Work(v.doc, SimpleNamespace(model=a["model"]), v, t, np.array(a["model"].get("paper") or [255] * 3)), P.LIGHT)
    return {}


def plans(a, _):
    m = P.finish(a).an.model
    need = max(0.0, a["target"] - a["width_in"]) * m["ppi"]
    locked = {s["id"] for s in m["sites"] if s.get("locked")}
    r = [planner.plan(m, need, k) for k in planner.STYLES]
    for p in r: p["state"]["sites"] = {k: v for k, v in p["state"]["sites"].items() if k not in locked}
    return r


def verify(a, _):
    return service.Projects.verify(Finishing(a), a["id"], a["state"], a["target_width_in"])


def preview(a, _):
    return P.preview(a["id"], a.get("page", 0), tuple(a["area"]) if a.get("area") else None, a.get("rotate", 0), a.get("max", 2600))


def save(a, _):
    bg = tuple(int(a["background"][i:i + 2], 16) for i in (1, 3, 5)) if a.get("background") else None
    return service.Projects.output(Finishing(a), a["id"], a["state"], a["target_width_in"], a.get("target_height_in"), a["format"], a.get("dpi"), bg)


def spot(a, _):
    return P.spot(a["id"], a["options"])


def close(a, _):
    P.drop(a["id"]); return {}


CALLS = dict(spot=spot, open=open_, page=page, about=about, lines=lines, analyse=analyse, unpack=unpack, plans=plans, verify=verify, preview=preview, save=save, close=close)


def call(name, args, data):
    """-> (error, json, bytes, missing). Problems a person can act on come back as plain sentences."""
    try:
        r = CALLS[name](json.loads(args), data.to_bytes() if data is not None else None)
        blob = None
        if isinstance(r, tuple): blob, r = r
        elif isinstance(r, bytes): blob, r = r, None
        return to_js([None, json.dumps(r, ensure_ascii=False), to_js(blob) if blob is not None else None, None])
    except Missing as e:
        return to_js([None, None, None, str(e)])
    except ValueError as e:
        return to_js([str(e), None, None, None])
    except MemoryError:
        return to_js(["This is too large for the memory of a web page. Choose a smaller part or a lower resolution.", None, None, None])
    except Exception:
        traceback.print_exc()
        return to_js(["Something went wrong in the engine with this file. Try another part of the page, or other settings.", None, None, None])


def warm():
    """Loads the letter model once, so that the first file does not wait for it."""
    from app.core import recogniser
    recogniser.available(); recogniser._dense()
