"""Input representation shared by training and inference, in nib units so that it does not
depend on resolution or pen size."""
import cv2
import numpy as np

PX = 5                      # samples per nib
X_NIB, Y_UP, Y_DN = 7.0, 6.6, 4.6
PW, PH = int(2 * X_NIB * PX), int((Y_UP + Y_DN) * PX)
N_SCALAR = 14


def patch(s, k) -> np.ndarray:
    """3 x PH x PW uint8: (this word-part, dots and marks, other ink) centred on the join."""
    nib = s.nib
    cy = (k.top + k.bot) / 2
    x0, x1 = k.x - X_NIB * nib, k.x + X_NIB * nib
    y0, y1 = cy - Y_UP * nib, cy + Y_DN * nib
    ix0, iy0, ix1, iy1 = int(np.floor(x0)), int(np.floor(y0)), int(np.ceil(x1)), int(np.ceil(y1))
    H, W = s.labels.shape
    crop = np.zeros((iy1 - iy0, ix1 - ix0), np.int32)
    a, b, c, d = max(0, iy0), min(H, iy1), max(0, ix0), min(W, ix1)
    if b > a and d > c:
        crop[a - iy0:b - iy0, c - ix0:d - ix0] = s.labels[a:b, c:d]
    own = crop == k.comp
    kinds = s.kind_lut[crop]
    ch = [own, kinds == 2, (kinds == 1) & ~own]
    return np.stack([cv2.resize(z.astype(np.uint8) * 255, (PW, PH), interpolation=cv2.INTER_AREA) for z in ch])


def scalars(k) -> np.ndarray:
    L, R = k.left, k.right
    v = [k.base_offset, k.slope, k.thickness, k.thickness_var, k.curvature, k.length / 4,
         R.height / 4 if R else 0, R.depth / 3 if R else 0, R.holes if R else 0, float(R.terminal) if R else 0,
         L.height / 4 if L else 0, L.depth / 3 if L else 0, L.holes if L else 0, float(L.terminal) if L else 0]
    return np.clip(np.array(v, np.float32), -4, 4)


def attach_kind_lut(s):
    lut = np.zeros(int(s.labels.max()) + 1, np.uint8)
    for c in s.comps.values():
        lut[c.id] = {"body": 1, "mark": 2}.get(c.kind, 0)
    s.kind_lut = lut
