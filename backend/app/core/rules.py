"""Naskh rule engine: letter pair -> suitability, limit and a reason with its source."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from .letters import FAM_AR, FAMILIES

PATH = Path(__file__).parent / "data" / "naskh_rules.json"


@lru_cache(maxsize=1)
def load() -> dict:
    return json.loads(PATH.read_text(encoding="utf8"))


def pair(right: str, left: str, left_final: bool) -> dict:
    """Rule for extending the join  right -> left  (reading direction)."""
    R = load()
    for o in R["overrides"]:
        if "right" in o and right not in o["right"]:
            continue
        if "left" in o and left not in o["left"]:
            continue
        if "left_final" in o and bool(o["left_final"]) != left_final:
            continue
        return dict(level=o["level"], value=R["levels"][o["level"]], source=o["source"], text=o["text"], id=o["id"])
    row = R["matrix"].get(right, {})
    for level in ("recommended", "neutral", "discouraged"):
        if left in row.get(level, []):
            return dict(level=level, value=R["levels"][level], source="B06", id="matrix",
                        text=f"{FAM_AR[right]} → {FAM_AR[left]}: {level} in the Naskh letter-pair matrix.")
    return dict(level="unlisted", value=R["levels"]["unlisted"], source="B06", id="unlisted",
                text=f"{FAM_AR[right]} → {FAM_AR[left]} is not listed as extendable in the matrix.")


@lru_cache(maxsize=1)
def _table():
    n = len(FAMILIES)
    v = np.zeros((2, n, n)); m = np.zeros((2, n, n))
    R = load()
    for f in (0, 1):
        for i, r in enumerate(FAMILIES):
            for j, l in enumerate(FAMILIES):
                p = pair(r, l, bool(f)); v[f, i, j] = p["value"]; m[f, i, j] = R["max_nuqta"][p["level"]]
    return v, m


def expected(p_right: np.ndarray, p_left: np.ndarray, p_final: float) -> tuple[float, float]:
    """Expected rule value and maximum length when the letters are only known as probabilities."""
    v, m = _table()
    w = np.outer(p_right, p_left)
    val = (1 - p_final) * (w * v[0]).sum() + p_final * (w * v[1]).sum()
    lim = (1 - p_final) * (w * m[0]).sum() + p_final * (w * m[1]).sum()
    return float(val), float(lim)
