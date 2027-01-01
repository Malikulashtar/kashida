"""Neural recognition of joins: is this a connection, and which letter families does it join?

Returns probabilities, never text. Runs through OpenCV's DNN module.
"""
from __future__ import annotations

import threading
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from .letters import FAMILIES
from .patches import attach_kind_lut, patch, scalars

MODEL = Path(__file__).parent / "data" / "joins.onnx"
NF = len(FAMILIES)
_lock = threading.Lock()


@lru_cache(maxsize=1)
def _dense():
    """Older OpenCV builds cannot read the last layers; web/split_model.py stores those apart."""
    f = MODEL.with_name("joins_dense.npz")
    return dict(np.load(f)) if f.exists() else None


def _forward(net, P, S):
    w = _dense()
    net.setInput(P, "patch" if w is None else "")
    if w is None:
        net.setInput(S, "scalars")
        return net.forward().reshape(len(P), -1)
    relu = lambda v: np.maximum(v, 0)
    z = relu(net.forward().reshape(len(P), -1) @ w["a"].T + w["a0"])
    return relu(np.hstack([z, S]) @ w["b"].T + w["b0"]) @ w["c"].T + w["c0"]


@lru_cache(maxsize=1)
def _net():
    return cv2.dnn.readNetFromONNX(str(MODEL)) if MODEL.exists() else None


def available() -> bool:
    return _net() is not None


def _softmax(z):
    z = np.exp(z - z.max(1, keepdims=True))
    return z / z.sum(1, keepdims=True)


def recognise(s, cands) -> None:
    """Adds features['p_conn' | 'p_right' | 'p_left' | 'p_final'] to every candidate."""
    if s.kind_lut is None:
        attach_kind_lut(s)
    todo = [k for k in cands if k.reject != "loop" and k.right is not None]
    net = _net()
    if not todo:
        return
    if net is None:
        for k in todo:
            k.features.update(p_conn=0.5, p_right=np.full(NF, 1 / NF), p_left=np.full(NF, 1 / NF), p_final=0.5)
        return
    P = np.stack([patch(s, k) for k in todo]).astype(np.float32) / 255
    S = np.stack([scalars(k) for k in todo]).astype(np.float32)
    with _lock:
        o = _forward(net, P, S)
    sig = lambda v: 1 / (1 + np.exp(-v))
    pr, pl = _softmax(o[:, 1:1 + NF]), _softmax(o[:, 1 + NF:1 + 2 * NF])
    for i, k in enumerate(todo):
        k.features.update(p_conn=float(sig(o[i, 0])), p_right=pr[i], p_left=pl[i], p_final=float(sig(o[i, -1])))
