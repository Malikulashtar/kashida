"""The divided outlines of one artwork as a small block of bytes.

Everything that is needed to finish an artwork (change its width, check it, export it) without reading
the page again. Numbers are kept exactly, so the result is the same to the last digit.
"""
from __future__ import annotations

import json
import struct
import zlib

import numpy as np

from .vector import Portion, Shape, VectorDoc, VectorPieces

HEAD = b"KSH1"
MOST = 400_000_000                                       # a damaged or hostile file must not fill the memory


def pack(vec: VectorPieces) -> bytes:
    d, pts, shapes = vec.doc, [], []
    for s, cts in vec.items:
        out = []
        for closed, parts in cts:
            out.append([closed, [[p.piece, p.site, p.edge, p.leftward, p.inside, "".join("l" if len(g) == 2 else "c" for g in p.segs)] for p in parts]])
            pts += [z for p in parts for g in p.segs for z in g]
        shapes.append([s.fill, s.stroke, s.stroke_width, s.evenodd, s.fill_opacity, s.stroke_opacity, s.cap, s.join, out])
    plain = lambda v: v.item() if hasattr(v, "item") else list(v)
    head = json.dumps(dict(w=d.width, h=d.height, bg=d.background, k=vec.k, unsafe=sorted(vec.unsafe), shapes=shapes), default=plain).encode()
    z = np.array(pts, np.complex128).view(np.float64)
    planes = z.view(np.uint8).reshape(-1, 8).T.tobytes()                       # like bytes side by side: packs better
    return HEAD + zlib.compress(struct.pack("<II", len(head), len(pts)) + head + planes, 6)


def unpack(data: bytes, model: dict) -> VectorPieces:
    """The pieces again, ready for `stitched`; `model` is the analysis they belong to."""
    try:
        if data[:4] != HEAD: raise ValueError
        z = zlib.decompressobj(); raw = z.decompress(data[4:], MOST)
        if z.unconsumed_tail: raise ValueError
        n, m = struct.unpack("<II", raw[:8])
        h = json.loads(raw[8:8 + n])
        pts = np.frombuffer(raw[8 + n:], np.uint8).reshape(8, -1).T.copy().view(np.float64)[:, 0].view(np.complex128).tolist()
        if len(pts) != m or not np.isfinite(np.array(pts, np.complex128)).all(): raise ValueError
        i, items = 0, []
        known = {p["id"] for p in model["pieces"] + model["marks"]}, {s["id"] for s in model["sites"]}
        col = lambda c: None if c is None else tuple(int(v) for v in c)
        for fill, stroke, sw, eo, fo, so, cap, join, cts in h["shapes"]:
            out = []
            for closed, parts in cts:
                ps = []
                for piece, site, edge, leftward, inside, kinds in parts:
                    if piece and piece not in known[0] or site and site not in known[1] or inside and inside not in known[1]: raise ValueError
                    segs = []
                    for k in kinds:
                        q = 2 if k == "l" else 4
                        segs.append(tuple(pts[i:i + q])); i += q
                    ps.append(Portion(segs, piece, site, int(edge), bool(leftward), inside))
                out.append((bool(closed), ps))
            items.append((Shape([], col(fill), col(stroke), float(sw), bool(eo), float(fo), float(so), int(cap), int(join)), out))
        if i != m: raise ValueError
        v = VectorPieces.__new__(VectorPieces)
        v.doc, v.model, v.k, v.items = VectorDoc(float(h["w"]), float(h["h"]), [], col(h["bg"])), model, float(h["k"]), items
        v.unsafe, v.zones, v.pid, v.owners = set(h["unsafe"]), {}, None, []
        return v
    except (ValueError, KeyError, TypeError, struct.error, zlib.error, IndexError):
        raise ValueError("The saved outlines of this artwork are damaged. Read the page again.") from None
