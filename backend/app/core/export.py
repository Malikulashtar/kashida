"""Final files at exact physical size."""
from __future__ import annotations

import io
import struct
import zlib

import cv2
import numpy as np
from PIL import Image

from . import vector
from .pdfwrite import vector_pdf

MIME = dict(svg="image/svg+xml", pdf="application/pdf", png="image/png", tiff="image/tiff")
MAX_OUT = 500_000_000


def flatten(rgba: np.ndarray, bg) -> np.ndarray:
    a = rgba[..., 3:].astype(np.float32) / 255
    return np.rint(rgba[..., :3] * a + np.asarray(bg, np.float32) * (1 - a)).astype(np.uint8)


def resample(rgba: np.ndarray, w: int, h: int) -> np.ndarray:
    """Changes pixel density only; the physical size is set by the DPI tag."""
    if (w, h) == (rgba.shape[1], rgba.shape[0]):
        return rgba
    f = rgba.astype(np.float32)
    f[..., :3] *= f[..., 3:] / 255
    r = cv2.resize(f, (w, h), interpolation=cv2.INTER_AREA if w < rgba.shape[1] else cv2.INTER_CUBIC)
    a = np.clip(r[..., 3:], 0, 255)
    out = np.zeros((h, w, 4), np.uint8)
    out[..., 3:] = np.rint(a)
    out[..., :3] = np.rint(np.clip(r[..., :3] / np.maximum(a, 1e-3) * 255, 0, 255)) * (a > 0)
    return out


def _check(w_in, h_in, dpi):
    px = w_in * dpi * h_in * dpi
    if px > MAX_OUT:
        raise ValueError(f"{w_in:g} x {h_in:g} in at {dpi:g} dpi is {px / 1e6:.0f} megapixels. "
                         f"Use at most {int((MAX_OUT / (w_in * h_in)) ** .5)} dpi, or choose PDF.")


def tiff_file(img: np.ndarray, dpi: float) -> bytes:
    """Baseline TIFF, 8 bits, RGB or RGB with transparency, deflate with predictor. Written here
    because the TIFF part of the image library stops working inside a browser."""
    h, w, n = img.shape
    rows = max(1, min(h, 2_000_000 // (w * n)))
    strips = []
    for y in range(0, h, rows):
        s = img[y:y + rows].copy()
        s[:, 1:] = img[y:y + rows, 1:] - img[y:y + rows, :-1]              # predictor 2: differences along the row
        strips.append(zlib.compress(s.tobytes(), 6))
    at = [8]
    for s in strips:
        at.append(at[-1] + len(s) + len(s) % 2)
    res = (int(round(dpi * 1000)), 1000)
    tags = [(256, 4, [w]), (257, 4, [h]), (258, 3, [8] * n), (259, 3, [8]), (262, 3, [2]), (273, 4, at[:-1]), (274, 3, [1]), (277, 3, [n]),
            (278, 4, [rows]), (279, 4, [len(s) for s in strips]), (282, 5, res), (283, 5, res), (284, 3, [1]), (296, 3, [2]), (317, 3, [2])]
    if n == 4:
        tags.append((338, 3, [2]))                                        # the fourth channel is plain transparency
    ifd = at[-1]
    more, extra = ifd + 2 + 12 * len(tags) + 4, b""
    out = struct.pack("<H", len(tags))
    for tag, kind, v in tags:
        data = struct.pack(f"<{len(v)}{'H' if kind == 3 else 'I'}", *v)
        count = 1 if kind == 5 else len(v)
        if len(data) > 4:
            out += struct.pack("<HHII", tag, kind, count, more + len(extra))
            extra += data + b"\0" * (len(data) % 2)
        else:
            out += struct.pack("<HHI", tag, kind, count) + data.ljust(4, b"\0")
    return b"".join([b"II*\0", struct.pack("<I", ifd), *(s + b"\0" * (len(s) % 2) for s in strips), out, b"\0" * 4, extra])


def raster_file(rgba: np.ndarray, fmt: str, dpi: float, background) -> bytes:
    img = flatten(rgba, background) if background else rgba
    b = io.BytesIO()
    if fmt == "png":
        Image.fromarray(img).save(b, "PNG", dpi=(dpi, dpi), compress_level=4)
    elif fmt == "jpeg":
        Image.fromarray(img if background else flatten(rgba, (255, 255, 255))).save(b, "JPEG", dpi=(dpi, dpi), quality=95, subsampling=0)
    elif fmt == "tiff":
        return tiff_file(img, dpi)
    else:
        raise ValueError("Unknown format")
    return b.getvalue()


def vector_file(doc: vector.VectorDoc, fmt: str, w_in: float, h_in: float, dpi: float, background) -> bytes:
    bg = background or doc.background
    if fmt == "svg":
        return vector.write_svg(doc, w_in, h_in, background)
    if fmt == "pdf":
        return vector_pdf(doc.shapes, doc.width, doc.height, w_in, h_in, bg)
    _check(w_in, h_in, dpi)
    rgba = vector.rasterise(doc, int(round(w_in * dpi)))
    return raster_file(rgba, fmt, dpi, bg)
