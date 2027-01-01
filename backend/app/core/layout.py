"""Rigid layout. Every piece of original ink gets one whole-pixel horizontal shift. Nothing
else ever happens to it: no scaling, no resampling, no vertical movement."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Shifts:
    pieces: dict[str, int]           # piece id -> px moved left
    sites: dict[str, int]            # site id  -> px its right end moved left
    marks: dict[str, int]
    line_added: dict[int, int]


def compute(model: dict, state: dict) -> Shifts:
    """state = {sites: {id: length_px}, gaps: {id: extra_px}, marks: {id: dx_px}}"""
    sl = {k: max(0, int(round(v))) for k, v in (state.get("sites") or {}).items()}
    gl = {k: int(round(v)) for k, v in (state.get("gaps") or {}).items()}
    mk = {k: int(round(v)) for k, v in (state.get("marks") or {}).items()}
    P, S, M, A = {}, {}, {}, {}
    sites = {s["id"]: s for s in model["sites"]}
    for line in model["lines"]:
        cum = 0
        for body in line["bodies"]:
            g = body.get("gap")
            if g:
                cum += max(gl.get(g, 0), 0)
            total = 0
            for sid in body["sites"]:
                total += sl.get(sid, 0)
            for p in body["pieces"]:
                P[p["id"]] = cum + sum(sl.get(x, 0) for x in p["after"])
            for sid in body["sites"]:
                S[sid] = cum + sum(sl.get(x, 0) for x in sites[sid]["after"])
            cum += total
        A[line["id"]] = cum
    for m in model["marks"]:
        base = P.get(m["piece"], 0)
        if m.get("ride"):                        # sits over a join: keeps its place along it
            base = S[m["ride"]] + round(m["t"] * sl.get(m["ride"], 0))
        M[m["id"]] = base - mk.get(m["id"], 0)
    return Shifts(P, S, M, A)
