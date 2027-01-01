"""Opening uploads. The original bytes are stored untouched; this only decodes them."""
from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageOps

from . import vector

Image.MAX_IMAGE_PIXELS = 700_000_000
MAX_PIXELS = 400_000_000


@dataclass
class Source:
    kind: str                               # raster | vector
    rgba: np.ndarray | None = None
    doc: vector.VectorDoc | None = None
    dpi: float | None = None
    width_in: float | None = None
    notes: tuple[str, ...] = ()
    page: int = 0


def pages(data: bytes, kind: str) -> list[dict]:
    """Size of every page: proportions, and the physical width when the file states one."""
    if kind == "pdf":
        import pypdfium2 as pdfium
        try:
            pdf = pdfium.PdfDocument(data)
        except pdfium.PdfiumError:
            raise ValueError("This PDF cannot be opened (damaged or password protected).") from None
        return [dict(w=float(w), h=float(h), width_in=float(w) / 72) for w, h in (pdf.get_page_size(i) for i in range(len(pdf)))]
    if kind == "tiff":
        im, out = Image.open(io.BytesIO(data)), []
        for i in range(getattr(im, "n_frames", 1)):
            im.seek(i)
            d = im.info.get("dpi"); d = float(d[0]) if d and 30 < float(d[0]) < 5000 else None
            w, h = im.size
            if im.getexif().get(274, 1) in (5, 6, 7, 8): w, h = h, w
            out.append(dict(w=w, h=h, width_in=w / d if d else None))
        return out
    return []


def sniff(data: bytes, name: str) -> str:
    h = data[:16]
    if h.startswith(b"\x89PNG"): return "png"
    if h.startswith(b"\xff\xd8"): return "jpg"
    if h[:4] in (b"II*\0", b"MM\0*", b"II+\0", b"MM\0+"): return "tiff"
    if b"%PDF" in data[:1024]: return "pdf"
    if b"<svg" in data[:4096].lower() or name.lower().endswith(".svg") and b"<" in data[:200]: return "svg"
    raise ValueError("Unsupported file. Please upload PNG, JPG, TIFF, PDF or SVG.")


def _raster(data: bytes, page: int = 0) -> Source:
    im = Image.open(io.BytesIO(data))
    if page:
        im.seek(page)
    if im.width * im.height > MAX_PIXELS:
        raise ValueError(f"The image has {im.width * im.height / 1e6:.0f} megapixels; the limit is {MAX_PIXELS // 10**6}.")
    dpi = im.info.get("dpi")
    dpi = float(dpi[0]) if dpi and 30 < float(dpi[0]) < 5000 else None
    notes = []
    im = ImageOps.exif_transpose(im)
    if im.mode in ("I;16", "I;16B", "I;16L", "I", "F"):
        a = np.asarray(im).astype(np.float64)
        a = a / (65535 if a.max() > 255 else 255) * 255
        im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
        notes.append("16-bit image: read at 8 bits per channel.")
    if im.mode == "CMYK":
        notes.append("CMYK image converted to RGB.")
    return Source("raster", np.array(im.convert("RGBA")), None, dpi, im.width / dpi if dpi else None, tuple(notes))


def _pdf(data: bytes, page: int = 0) -> Source:
    import pypdfium2 as pdfium
    try:
        d = vector.read_pdf(data, page)
        return Source("vector", None, d, None, d.width_in, tuple(d.warnings))
    except vector.NotVector:
        pass
    except pdfium.PdfiumError:
        raise ValueError("This PDF cannot be opened (damaged or password protected).") from None
    pdf = pdfium.PdfDocument(data); pg = pdf[page]
    w_pt, h_pt = pg.get_size()
    # A scan: use the resolution of its largest image; more would only enlarge the pixels
    dpi, big = 300.0, 0.0
    for o in pg.get_objects():
        if o.type == 3:
            try:
                l, b, r, t = o.get_bounds() if hasattr(o, "get_bounds") else o.get_pos()
                if (r - l) * (t - b) > big:
                    big = (r - l) * (t - b)
                    dpi = float(np.clip(o.get_px_size()[0] / max((r - l) / 72, 0.1), 60, 1200))
            except Exception:
                pass
    dpi = min(dpi, (MAX_PIXELS / (w_pt / 72 * h_pt / 72)) ** 0.5)
    a = pg.render(scale=dpi / 72, rev_byteorder=True, prefer_bgrx=False).to_numpy()
    rgba = np.dstack([a[..., :3], np.full(a.shape[:2], 255, np.uint8)])
    return Source("raster", rgba, None, dpi, w_pt / 72, ("Scanned PDF: read as an image at its own resolution.",))


def load(data: bytes, name: str, page: int = 0) -> Source:
    k = sniff(data, name)
    if k == "pdf":
        return _pdf(data, page)
    if k == "svg":
        try:
            d = vector.read_svg(data)
        except vector.NotVector as e:
            raise ValueError(str(e)) from None
        return Source("vector", None, d, None, d.width_in, tuple(d.warnings))
    try:
        return _raster(data, page)
    except (OSError, SyntaxError, EOFError):
        raise ValueError("The image file is damaged or incomplete.") from None
