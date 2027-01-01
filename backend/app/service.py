"""Projects: untouched original + settings on disk; everything else is derived and cached."""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, replace
from pathlib import Path

import cv2
import numpy as np

from .core import assemble, clean, export, planner, vector
from .core.candidates import PLACE_TEXT
from .core.layout import compute
from .core.loader import Source, load, pages, sniff
from .core.preprocess import Ink, PreprocessOptions, extract_ink, ink_map
from .core.lines import find_lines
from .core.structure import stroke_width, tilt
from .core.trace import TraceOptions, _area, ornaments, trace

DATA = Path(os.environ.get("KHAT_DATA", Path(__file__).resolve().parents[1] / "data"))
ID = re.compile(r"^[a-f0-9]{16}$")


NIB = 20                                  # px per pen width while analysing


@dataclass
class Work:
    doc: vector.VectorDoc                  # the artwork as clean outlines
    an: assemble.Analysis
    vec: vector.VectorPieces
    traced: dict | None                    # how closely the outlines follow the scan
    paper: np.ndarray


def _place(cfg: dict) -> tuple:
    """Which part of the upload is worked on."""
    a = cfg.get("area")
    return int(cfg.get("page") or 0), tuple(a) if a else None, round(float(cfg.get("rotate") or 0), 3)


def _others(cfg: dict) -> tuple | None:
    """Strokes of the lines above and below, found by `lines`."""
    if cfg.get("others") is None: return None                                   # a part chosen by hand: nobody knows yet
    return tuple(tuple(float(v) for v in b[:4]) for b in cfg["others"][:400])


def _is_other(segs, others, doc) -> bool:
    if not others: return False
    z = np.array([v for g in segs for v in g]); a = np.array([z.real.min() / doc.width, z.imag.min() / doc.height, z.real.max() / doc.width, z.imag.max() / doc.height])
    b = np.array(others)
    over = np.clip(np.minimum(a[2], b[:, 2]) - np.maximum(a[0], b[:, 0]), 0, None) * np.clip(np.minimum(a[3], b[:, 3]) - np.maximum(a[1], b[:, 1]), 0, None)
    size = lambda q: (q[..., 2] - q[..., 0]) * (q[..., 3] - q[..., 1])
    return bool((over / (size(a) + size(b) - over) > 0.4).any())


def _seen_from(others, area, rotate, shape, f, at=(0, 0)) -> np.ndarray:
    """Boxes given as fractions of the page, in the pixels of the chosen part."""
    if not others: return np.zeros((0, 4))
    (h, w), b = shape[:2], np.array(others)
    x0, y0, x1, y1 = area[0] * w, area[1] * h, area[2] * w, area[3] * h
    c, half = np.stack([(b[:, 0] + b[:, 2]) / 2 * w, (b[:, 1] + b[:, 3]) / 2 * h], 1) - [(x0 + x1) / 2, (y0 + y1) / 2], np.stack([(b[:, 2] - b[:, 0]) * w, (b[:, 3] - b[:, 1]) * h], 1) / 2
    z = (c[:, 0] + 1j * c[:, 1]) * np.exp(-1j * np.radians(rotate))
    c = np.stack([z.real, z.imag], 1) + [(x1 - x0) / 2, (y1 - y0) / 2]
    return np.concatenate([c - half, c + half], 1) * f + np.tile(at, 2)


def _part_of(doc: vector.VectorDoc, area, rotate, others=()) -> vector.VectorDoc:
    if not area and abs(rotate) < 0.01:
        return doc
    x0, y0, x1, y1 = area or (0, 0, 1, 1)
    o, w, h = complex(x0 * doc.width, y0 * doc.height), (x1 - x0) * doc.width, (y1 - y0) * doc.height
    c = o + complex(w, h) / 2
    r = np.exp(-1j * np.radians(rotate))
    out = []
    for s in doc.shapes:
        cts = []
        for q in s.contours:
            g = [tuple(complex((z - c) * r + c - o) for z in v) for v in q.segs]
            m = np.mean([v[0] for v in g])
            if 0 <= m.real <= w and 0 <= m.imag <= h and not _is_other(q.segs, others, doc):
                cts.append(vector.Contour(g, q.closed))
        if cts: out.append(replace(s, contours=cts))
    if not out:
        raise ValueError("There is no writing in the chosen part.")
    return replace(doc, width=w, height=h, shapes=out, width_in=doc.width_in and doc.width_in * (x1 - x0))


class Projects:
    def __init__(self, root: Path = DATA):
        self.root = root / "projects"
        self.root.mkdir(parents=True, exist_ok=True)
        self.src: OrderedDict[tuple, Source] = OrderedDict()
        self.outlines: OrderedDict[tuple, tuple] = OrderedDict()
        self.work: OrderedDict[str, Work] = OrderedDict()
        self.locks: dict[str, threading.Lock] = {}
        self._l = threading.Lock()

    def lock(self, key):
        with self._l:
            return self.locks.setdefault(key, threading.Lock())

    def dir(self, pid: str) -> Path:
        if not ID.match(pid) or not (self.root / pid).is_dir():
            raise KeyError(pid)
        return self.root / pid

    # ---------------------------------------------------------------- upload
    def create(self, data: bytes, name: str, pid: str | None = None) -> dict:
        kind = sniff(data, name)
        src = load(data, name)
        pp = pages(data, kind)
        pid = pid or secrets.token_hex(8)
        d = self.root / pid; d.mkdir()
        f = d / f"original.{kind}"
        f.write_bytes(data); f.chmod(0o444)
        w, h = (src.rgba.shape[1], src.rgba.shape[0]) if src.kind == "raster" else (src.doc.width, src.doc.height)
        meta = dict(id=pid, name=Path(name).name[:120], format=kind, kind=src.kind, width=w, height=h, dpi=src.dpi,
                    width_in=src.width_in, sha256=hashlib.sha256(data).hexdigest(), notes=list(src.notes), created=time.time(),
                    pages=pp if len(pp) > 1 else [dict(w=w, h=h, width_in=src.width_in)])
        (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False))
        self._put(self.src, (pid, 0), src, 2)
        return meta

    def meta(self, pid) -> dict:
        return json.loads((self.dir(pid) / "meta.json").read_text())

    def original(self, pid) -> tuple[bytes, dict]:
        m = self.meta(pid)
        return (self.dir(pid) / f"original.{m['format']}").read_bytes(), m

    def _put(self, cache, k, v, n):
        cache[k] = v; cache.move_to_end(k)
        while len(cache) > n: cache.popitem(last=False)

    def source(self, pid, page: int = 0) -> Source:
        s = self.src.get((pid, page))
        if s is None:
            data, m = self.original(pid)
            if not 0 <= page < len(m.get("pages") or [0]):
                raise ValueError("The file has no such page.")
            if hashlib.sha256(data).hexdigest() != m["sha256"]:
                raise ValueError("The stored original no longer matches its checksum.")
            s = load(data, m["name"], page)
            self._put(self.src, (pid, page), s, 2)
        return s

    # ---------------------------------------------------------------- settings and analysis
    def settings(self, pid) -> dict:
        f = self.dir(pid) / "settings.json"
        return json.loads(f.read_text()) if f.exists() else {}

    def analyse(self, pid, settings: dict) -> dict:
        (self.dir(pid) / "settings.json").write_text(json.dumps(settings, ensure_ascii=False))
        self.work.pop(pid, None)
        w = self.get(pid)
        return self.payload(pid, w)

    def get(self, pid) -> Work:
        with self.lock(pid):
            w = self.work.get(pid)
            if w is None:
                w = self._compute(pid)
                self._put(self.work, pid, w, 2)
            return w

    def _outlines(self, pid, cfg):
        """Step one: the chosen part of the upload as clean vector outlines."""
        pre, opt = PreprocessOptions.from_dict(cfg.get("preprocess")), TraceOptions.from_dict(cfg.get("trace"))
        (page, area, rotate), others = _place(cfg), _others(cfg)
        key = (pid, page, area, rotate, others, repr(pre), repr(opt))
        if key in self.outlines:
            return self.outlines[key]
        src = self.source(pid, page)
        white = np.array([255] * 3, np.uint8)
        if src.kind == "vector":
            r = _part_of(src.doc, area, rotate, others), None, white, None, None
        else:
            full = clean.region(src.rgba, area, rotate)
            f = _shrink(full)                                # a broad pen scanned finely: more pixels than the outlines need
            size = lambda a: a if f == 1 else cv2.resize(a, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
            rgba = size(full)
            sheet = None
            if pre.background_removal and (rgba[..., 3] > 250).all():
                # looked for on the whole page: in a tight box, bold letters at the border look like the edge of a sheet
                sheet = clean.paper_mask(src.rgba[..., :3])
                if sheet is not None:
                    sheet = size(clean.region(sheet.astype(np.uint8) * 255, area, rotate)) > 127
                    sheet = sheet if 0.05 < sheet.mean() < 0.985 else None
            if sheet is not None:
                rgba = clean.blank_outside(rgba, sheet)
            ink = extract_ink(rgba, pre)
            nib = stroke_width((ink.darkness > ink.threshold).astype(np.uint8))
            if nib <= 0:
                raise ValueError("No handwriting was found here. Try a lower ink threshold, or choose another part of the page.")
            dark, extra, cut = ink.darkness, [], 0
            if area:
                wide, ox, oy = clean.region(src.rgba, area, rotate, 0.6)
                if wide.shape[:2] != full.shape[:2]:
                    around = extract_ink(size(wide), pre)
                    at = int(round(ox * f)), int(round(oy * f))
                    other, cut = clean.neighbours(around.darkness > around.threshold, *at, rgba.shape[1], rgba.shape[0], nib, None if others is None else _seen_from(others, area, rotate, src.rgba.shape, f, at))
                    if (np.where(other, 0, dark) > ink.threshold).sum() > 0.2 * (dark > ink.threshold).sum():      # else the box cuts everything: keep it
                        dark = np.where(other, 0, dark).astype(dark.dtype)
                        ink = replace(ink, darkness=dark)
            if not ink.source_has_alpha:
                m, extra = ornaments(rgba[..., :3], ink.paper, nib)
                if extra: dark = np.where(m, 0, dark)
            shapes, stats, close = trace(rgba[..., :3], dark, ink.threshold, nib, opt, ink.paper)
            big = [abs(sum(_area(c.segs) for c in k.contours)) >= max(3.0, pre.denoise * nib * nib) for k in close]      # specks go, as in the analysis
            shapes, close = [k for k, b in zip(shapes, big) if b], [k for k, b in zip(close, big) if b]
            if not shapes:
                raise ValueError("No handwriting was found here. Try a lower ink threshold, or choose another part of the page.")
            stats.update(outlines=len(shapes), nodes=sum(len(c.segs) for k in shapes for c in k.contours), nib=float(nib))
            h, w = dark.shape
            w_in = src.width_in * full.shape[1] / src.rgba.shape[1] if src.width_in else None
            r = vector.VectorDoc(w, h, extra + shapes, None, w_in), dict(stats, threshold=ink.threshold, sheet=sheet is not None, ornaments=len(extra), cut=cut), ink.paper, ink, extra + close
        self._put(self.outlines, key, r, 3)
        return r

    def _compute(self, pid) -> Work:
        cfg = self.settings(pid)
        doc, traced, paper, scan, close = self._outlines(pid, cfg)
        study = replace(doc, background=None, shapes=close or doc.shapes)
        # noise, contrast and lighting were dealt with when tracing; from here on the outlines are the ink
        pre = PreprocessOptions.from_dict(cfg.get("preprocess"))
        st = assemble.Settings(PreprocessOptions(background_removal=False, denoise=pre.denoise, isolate_strokes=pre.isolate_strokes), int(cfg.get("lines") or 0),
                               cfg.get("text") or "", cfg.get("manual") or [], cfg.get("gap_kinds") or {})

        def shot(w):
            r = vector.rasterise(study, w)
            cover = r[..., 3].astype(np.float32) / 255
            if len({(s.fill, s.stroke) for s in doc.shapes}) == 1 or not _colourful(doc):       # coverage is the ink
                return Ink(np.zeros_like(r[..., :3]), cover, np.array([255] * 3, np.uint8), True, 0.5, cover)
            flat = np.dstack([export.flatten(r, doc.background or (255, 255, 255)), np.full(r.shape[:2], 255, np.uint8)])
            return extract_ink(flat, st.preprocess)

        w0 = int(min(3000, 3000 * max(1, doc.width / doc.height / 4)))
        ink = shot(w0)
        nib = stroke_width((ink.darkness > ink.threshold).astype(np.uint8))
        if nib <= 0:
            raise ValueError("No strokes were found in this file.")
        most = min(14000, int((40e6 * doc.width / doc.height) ** 0.5))
        w1 = int(np.clip(w0 * NIB / nib, 800, most))
        ink = shot(w1)
        if scan is not None:
            ink = _read_from_scan(ink, scan, nib * w1 / w0)
        width_in = float(cfg.get("width_in") or doc.width_in or doc.width / 300)
        an = assemble.build(ink, st, w1 / width_in)
        an.model["kind"] = "traced" if traced else "vector"
        vec = vector.VectorPieces(doc, an.model, an.pid, an.owners, w1 / doc.width)
        for s in an.model["sites"]:                             # cannot be cut cleanly: leave closed
            if s["id"] in vec.unsafe:
                s["forbidden"] = True; s["locked"] = True; s["score"] = 0.0
                s["reasons"].append(dict(ok=False, text="The outline cannot be divided cleanly here (overlapping or open shapes).", source="outline"))
        for p in an.model["placed"]:
            if p["site"] in vec.unsafe:
                p.update(site=None, text=PLACE_TEXT["outline"])
        q = an.structure
        seen = [tilt((np.isin(q.labels, l.bodies)).astype(np.uint8), float(l.base(q.labels.shape[1] / 2)), q.nib) for l in q.lines]
        seen = [np.degrees(np.arctan(v)) for v in seen if v is not None]
        an.model["tilt"] = float(round(np.median(seen), 2)) if seen else 0.0
        if traced and traced.get("cut"):
            n = traced["cut"]
            an.model["warnings"].append(f"The box cuts through {n} {'stroke' if n == 1 else 'strokes'} of your writing. Choose a slightly larger part.")
        return Work(doc, an, vec, traced, paper)

    def payload(self, pid, w: Work) -> dict:
        m = dict(w.an.model)
        m["paper"] = [int(v) for v in w.paper]
        m["traced"] = w.traced
        cfg = self.settings(pid)
        m["width_in"], m["height_in"] = m["width"] / m["ppi"], m["height"] / m["ppi"]
        target = float(cfg.get("target_width_in") or m["width_in"] * 1.25)
        need = max(0.0, target - m["width_in"]) * m["ppi"]
        plans = [planner.plan(m, need, k) for k in planner.STYLES]
        locked = {s["id"] for s in m["sites"] if s.get("locked")}
        for p in plans:
            p["state"]["sites"] = {k: v for k, v in p["state"]["sites"].items() if k not in locked}
        (self.dir(pid) / "model.json").write_text(json.dumps(m, ensure_ascii=False))
        return dict(model=m, plans=plans, target_width_in=target, assets=dict(shapes=w.vec.parts()))

    def spot(self, pid, options: list[dict]) -> dict | None:
        """Where on the original a click landed. options: for every letter group near the click, the place
        on the original it would mean. Returns the one that holds ink, and the join there if it is known."""
        an = self.get(pid).an
        m, nib = an.model, an.model["nib"]
        best, least = None, 0.45 * nib
        for o in options:
            x, y, r = o["x"], o["y"], int(0.5 * nib) + 1
            a, b = max(0, int(x) - r), max(0, int(y) - r)
            win = an.pid[b:int(y) + r + 1, a:int(x) + r + 1]
            on = an.ink.alpha[b:int(y) + r + 1, a:int(x) + r + 1] > 0.5
            ys, xs = np.nonzero(on & ((win == an.owners.index(o["piece"])) if o.get("piece") in an.owners else win > 0))
            if len(ys):
                d = np.hypot(xs + a + 0.5 - x, ys + b + 0.5 - y)
                i = int(d.argmin())
                if d[i] < least:
                    best, least = dict(x=float(xs[i] + a + 0.5), y=float(ys[i] + b + 0.5)), float(d[i])
        if best is None:
            return None
        near = None
        for s in m["sites"]:
            z = s["zone"]
            if s.get("locked") or not z["left"] - 0.15 * nib <= best["x"] <= z["right"] + 0.15 * nib:
                continue
            i = int(np.clip(round((z["right"] - best["x"]) / z["len"] * (len(z["top"]) - 1)), 0, len(z["top"]) - 1))
            d = max(z["top"][i] - best["y"], best["y"] - z["bot"][i], 0)
            if d < 0.3 * nib and (near is None or d < near[0]):
                near = (d, s["id"])
        return dict(best, site=near and near[1])

    def lines(self, pid, page=0) -> list[dict]:
        """The written lines of a page, from top to bottom: see find_lines.
        Quick: the page is looked at in a small size and nothing is traced."""
        src = self.source(pid, page)
        if src.kind == "vector":
            rgba = vector.rasterise(src.doc, 2000, src.doc.background or (255, 255, 255))
        else:
            f = min(1, 2200 / max(src.rgba.shape[:2]))
            rgba = src.rgba if f == 1 else cv2.resize(src.rgba, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
            sheet = clean.paper_mask(rgba[..., :3]) if (rgba[..., 3] > 250).all() else None
            if sheet is not None and 0.05 < sheet.mean() < 0.985:
                rgba = clean.blank_outside(rgba, sheet)
        return find_lines(*ink_map(rgba))

    # ---------------------------------------------------------------- the original, as uploaded
    def preview(self, pid, page=0, area=None, rotate=0.0, max_w=3600) -> bytes:
        s = self.source(pid, page)
        if s.kind == "vector":
            d = _part_of(s.doc, area, rotate)
            rgba = vector.rasterise(d, min(max_w, 3000), d.background)
        else:
            rgba = clean.region(s.rgba, area, rotate)
            if rgba.shape[1] > max_w:
                rgba = export.resample(rgba, max_w, round(rgba.shape[0] * max_w / rgba.shape[1]))
        return cv2.imencode(".png", cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA))[1].tobytes()

    # ---------------------------------------------------------------- output
    def output(self, pid, state: dict, target_w_in: float, target_h_in: float | None, fmt: str, dpi: float | None, background):
        w = self.get(pid)
        m = w.an.model
        doc = w.vec.stitched(clean_state(m, state), target_w_in * m["ppi"])
        h_in = max(target_h_in or 0, m["height"] / m["ppi"])
        w_in = doc.width * w.vec.k / m["ppi"]
        dv = h_in * m["ppi"] / w.vec.k - doc.height
        if dv > 1e-6:
            doc = replace(doc, height=doc.height + dv, shapes=[replace(s, contours=[vector.Contour([tuple(z + 1j * dv / 2 for z in g) for g in c.segs], c.closed) for c in s.contours]) for s in doc.shapes])
        return export.vector_file(doc, fmt, w_in, h_in, dpi or 300, background), dict(width_in=w_in, height_in=h_in, dpi=dpi or 300)

    def verify(self, pid, state, target_w_in) -> dict:
        """Looks for every node of every letter in the finished artwork, at its new place."""
        w = self.get(pid)
        m, k = w.an.model, w.vec.k
        state = clean_state(m, state)
        done = w.vec.stitched(state, target_w_in * m["ppi"])
        have = np.array([(z.real, z.imag) for s in done.shapes for c in s.contours for g in c.segs for z in g])
        cell = 0.01 * m["nib"] / k
        grid = {tuple(v) for v in np.floor(have / cell).astype(np.int64)}
        sh = compute(m, state)
        extra = done.width * k - m["width"]
        line_of = {p["id"]: p["line"] for p in m["pieces"] + m["marks"]}
        shift = {**sh.pieces, **sh.marks}
        total = kept = 0
        for _, cts in w.vec.items:
            for _, parts in cts:
                for p in parts:
                    if not p.piece or p.inside and state["sites"].get(p.inside, 0) > 0: continue     # a gap inside an opened connection
                    dx = (extra - (extra - sh.line_added[line_of[p.piece]]) / 2 - shift[p.piece]) / k
                    q = np.array([(z.real + dx, z.imag) for g in p.segs for z in g])
                    c = np.floor(q / cell).astype(np.int64)
                    near = np.zeros(len(q), bool)
                    for ox in (-1, 0, 1):
                        for oy in (-1, 0, 1):
                            near |= np.fromiter(((a + ox, b + oy) in grid for a, b in c), bool, len(c))
                    total += len(q); kept += int(near.sum())
        return dict(points=total, unchanged=kept, percent=round(100 * kept / max(total, 1), 3), width_in=done.width * k / m["ppi"], traced=w.traced)

    def feedback(self, pid, state: dict, plan_key: str) -> None:
        """What the calligrapher finally accepted, for retraining (ml/harvest.py)."""
        w = self.get(pid)
        used = {k for k, v in (state.get("sites") or {}).items() if v > 0}
        rec = dict(time=time.time(), project=pid, plan=plan_key, sites=[
            dict(x=s["x"], y=(s["top"] + s["bot"]) / 2, used=s["id"] in used, score=s["score"], right=s["right"]["family"], left=s["left"]["family"],
                 manual=s["manual"]) for s in w.an.model["sites"]])
        with open(self.dir(pid) / "feedback.jsonl", "a", encoding="utf8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def _shrink(rgba: np.ndarray, most: float = 48.0, to: float = 40.0) -> float:
    """Factor that brings a very finely scanned pen down to about 40 px; outlines are drawn at 30."""
    k = min(1.0, 1400 / max(rgba.shape[:2]))
    g = cv2.resize(cv2.cvtColor(rgba[..., :3], cv2.COLOR_RGB2GRAY), None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    if (rgba[..., 3] < 250).any():
        return 1.0
    nib = stroke_width((g < cv2.threshold(g, 0, 255, cv2.THRESH_OTSU)[0]).astype(np.uint8)) / k
    return to / nib if nib > most else 1.0


def _read_from_scan(ink: Ink, scan: Ink, nib: float) -> Ink:
    """Letters are recognised in the handwriting itself, where the recogniser has its practice; only
    streaks of a dry pen are filled. Everything that is measured and cut comes from the outlines."""
    h, w = ink.alpha.shape
    d = np.clip(cv2.resize(scan.darkness, (w, h), interpolation=cv2.INTER_AREA if w < scan.darkness.shape[1] else cv2.INTER_LINEAR), 0, 1)
    solid = (ink.alpha > 0.5).astype(np.uint8)
    inner = cv2.distanceTransform(solid, cv2.DIST_L2, 5) > 0.22 * nib
    near = cv2.dilate(solid, np.ones((3, 3), np.uint8), iterations=max(1, int(0.12 * nib))) > 0
    d = np.where(inner, 1.0, np.where(near, d, 0.0)).astype(np.float32)
    return replace(ink, darkness=d, threshold=scan.threshold)


def _colourful(doc) -> bool:
    """Whether the artwork holds anything lighter than ink (gold, coloured fillings)."""
    lum = lambda c: 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]
    return any(c is not None and lum(c) > 150 for s in doc.shapes for c in (s.fill, s.stroke))


def clean_state(model: dict, state: dict) -> dict:
    """Client input: keep only known ids and finite, sane numbers."""
    ok_s = {s["id"] for s in model["sites"] if not s.get("locked")}
    ok_g = {g["id"] for g in model["gaps"]}
    ok_m = {x["id"] for x in model["marks"]}
    lim = 60 * model["nib"]
    def pick(d, ok, lo, hi):
        out = {}
        for k, v in (d or {}).items():
            if k in ok and isinstance(v, (int, float)) and np.isfinite(v):
                out[k] = float(np.clip(v, lo, hi))
        return out
    return dict(sites=pick(state.get("sites"), ok_s, 0, lim), gaps=pick(state.get("gaps"), ok_g, 0, lim),
                marks=pick(state.get("marks"), ok_m, -lim, lim), sag=pick(state.get("sag"), ok_s, 0, 2.5))
