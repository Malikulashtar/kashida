"""Ink isolation.

Nothing here ever modifies the upload. We derive two things from it:

* ``Ink.alpha``  – how much ink covers each full-resolution pixel (0..1)
* ``Ink.rgb``    – the colour of that ink with the paper colour removed

Inside strokes  alpha*rgb + (1-alpha)*paper == original pixel, so the ink itself is exact.
Only the faintest fringe (alpha < 0.3) borrows the colour of the ink next to it, so tinted
paper does not leave a coloured halo when the ink is placed on another background.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import cv2
import numpy as np

from .structure import stroke_width


@dataclass
class PreprocessOptions:
    background_removal: bool = True   # flatten uneven paper / lighting before separating ink
    contrast: float = 1.0             # >1 makes faint ink count as solid ink
    threshold: float | None = None    # 0..1 darkness; None = automatic (Otsu)
    denoise: float = 0.35             # specks smaller than this many square nibs are ignored
    isolate_strokes: bool = True      # drop frames, ruling lines and border shadows

    @classmethod
    def from_dict(cls, d: dict | None) -> "PreprocessOptions":
        d = d or {}
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Ink:
    rgb: np.ndarray                  # HxWx3 uint8, un-premultiplied ink colour
    alpha: np.ndarray                # HxW float32
    paper: np.ndarray                # median paper colour, uint8[3]
    source_has_alpha: bool
    threshold: float
    darkness: np.ndarray = field(repr=False, default=None)  # HxW float32 used for analysis
    source: np.ndarray = field(repr=False, default=None)    # untouched RGB, for ornaments


def _otsu01(v: np.ndarray) -> float:
    q = np.clip(v * 255, 0, 255).astype(np.uint8).reshape(-1, 1)
    t, _ = cv2.threshold(q, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return float(t) / 255.0


def _paper_model(rgb: np.ndarray, rough: np.ndarray, flatten: bool) -> np.ndarray:
    """Smooth paper colour behind the ink (normalised convolution over non-ink pixels)."""
    h, w = rgb.shape[:2]
    clean = ~rough
    med = np.median(rgb[clean], axis=0) if clean.any() else np.array([255.0] * 3)
    if not flatten:
        return np.broadcast_to(med.astype(np.float32), rgb.shape)
    k = max(1, int(round(max(h, w) / 700)))
    small = cv2.resize(rgb, (max(1, w // k), max(1, h // k)), interpolation=cv2.INTER_AREA).astype(np.float32)
    m = cv2.resize(clean.astype(np.float32), (small.shape[1], small.shape[0]), interpolation=cv2.INTER_AREA)
    m = (m > 0.97).astype(np.float32)
    s = max(4.0, min(small.shape[:2]) / 14)
    num = cv2.GaussianBlur(small * m[..., None], (0, 0), s)
    den = cv2.GaussianBlur(m, (0, 0), s)[..., None]
    model = (num + 1e-3 * med.astype(np.float32)) / (den + 1e-3)
    return cv2.resize(model, (w, h), interpolation=cv2.INTER_LINEAR)


def _darkness(rgb: np.ndarray, paper: np.ndarray) -> np.ndarray:
    """0 = paper, 1 = as far from paper as possible. Uses the strongest channel so
    red or coloured ink counts as ink, and handles light ink on dark paper."""
    light = float(np.mean(paper)) >= 96
    out = np.empty(rgb.shape[:2], np.float32)
    for y in range(0, len(rgb), 256):                                           # in strips: a large page needs little memory
        f, p = rgb[y:y + 256].astype(np.float32), paper[y:y + 256]
        d = (p - f) / np.maximum(p, 1) if light else (f - p) / np.maximum(255 - p, 1)
        out[y:y + 256] = np.clip(d.max(axis=2), 0, 1)
    return out


def _levels(rgb: np.ndarray, opt: PreprocessOptions):
    """How dark every point is (1 = like the ink), from where on it counts as ink, the paper, and roughly where the ink is."""
    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    t0 = _otsu01(g)
    dark_is_ink = (g < t0).mean() <= 0.5
    rough = (g < t0) if dark_is_ink else (g > t0)
    k = max(3, int(round(max(g.shape) / 900)) * 2 + 1)
    rough = cv2.dilate(rough.astype(np.uint8), np.ones((k, k), np.uint8)) > 0
    paper = _paper_model(rgb, rough, opt.background_removal)
    d = _darkness(rgb, paper)
    core = d[d > _otsu01(d)]
    level = float(np.median(core)) if core.size else 1.0
    norm = np.clip(d / max(level, 0.05) * opt.contrast, 0, 1.4)
    t = opt.threshold if opt.threshold is not None else float(np.clip(_otsu01(np.clip(norm, 0, 1)), 0.3, 0.6))
    return norm, t, paper, rough


def ink_map(rgba: np.ndarray) -> tuple[np.ndarray, float]:
    """Only how dark every point is, and from where on it counts as ink. Much lighter than extract_ink."""
    if (rgba[..., 3] < 16).mean() > 0.05:
        return rgba[..., 3].astype(np.float32) / 255, 0.5
    norm, t, _, _ = _levels(rgba[..., :3], PreprocessOptions())
    return np.clip(norm, 0, 1).astype(np.float32), float(t)


def extract_ink(rgba: np.ndarray, opt: PreprocessOptions) -> Ink:
    """rgba: HxWx4 uint8 in RGB order (alpha 255 for opaque sources)."""
    rgb, a = rgba[..., :3], rgba[..., 3]
    if (a < 16).mean() > 0.05:
        # The artist already supplied a transparent cut-out: use it exactly as it is.
        alpha = a.astype(np.float32) / 255
        vis = alpha > 0.5
        d = alpha
        t = opt.threshold if opt.threshold is not None else 0.5
        return Ink(rgb.copy(), alpha, np.array([255, 255, 255], np.uint8), True, float(t),
                   np.clip(d * opt.contrast, 0, 1))

    norm, t, paper, rough = _levels(rgb, opt)
    # Coverage: paper noise -> 0, solid ink -> 1, linear on the anti-aliased edge.
    lo = min(0.12, t * 0.4)
    alpha = np.clip((norm - lo) / max(0.75 - lo, 0.05), 0, 1).astype(np.float32)
    # Paper grain next to a stroke is not ink: fade alpha out a fraction of a nib from the stroke.
    solid = (norm > t).astype(np.uint8)
    q = min(1.0, 2600 / max(solid.shape))
    nib = (stroke_width(solid if q == 1 else (cv2.resize(solid, None, fx=q, fy=q, interpolation=cv2.INTER_AREA) > 0).astype(np.uint8)) or 8) / q
    dist = cv2.distanceTransform(1 - solid, cv2.DIST_L2, 5)
    alpha *= np.clip(1 - (dist - 0.08 * nib - 1) / (0.12 * nib + 1), 0, 1)
    aa = np.maximum(alpha, 1e-3)[..., None]
    col = np.clip((rgb.astype(np.float32) - (1 - alpha[..., None]) * paper) / aa, 0, 255)
    core = (alpha > 0.75).astype(np.float32)
    sg = max(1.2, 0.18 * nib)
    near = cv2.GaussianBlur(rgb.astype(np.float32) * core[..., None], (0, 0), sg) / (cv2.GaussianBlur(core, (0, 0), sg)[..., None] + 1e-4)
    w = np.clip((alpha - 0.3) / 0.25, 0, 1)[..., None]
    w = np.where(cv2.GaussianBlur(core, (0, 0), sg)[..., None] > 0.01, w, 1)
    col = np.where(alpha[..., None] > 0, w * col + (1 - w) * near, rgb)
    med = np.median(rgb[~rough], axis=0) if (~rough).any() else np.array([255, 255, 255])
    return Ink(np.rint(col).astype(np.uint8), alpha, med.astype(np.uint8), False, float(t),
               np.clip(norm, 0, 1).astype(np.float32), rgb)
