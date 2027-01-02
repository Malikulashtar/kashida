"""Distributes the extra width.

Each join and each word space has a *marginal comfort* that falls as it is extended:

        comfort(l) = score * (1 - l / limit)

Space is poured in until comfort is equal everywhere (water-filling). Good joins therefore
receive long extensions, weak ones short or none, and nothing is shared out uniformly.
Limits are hard: if they are reached first, the shortfall is reported, never forced.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Style:
    key: str
    label: str
    note: str
    min_score: float
    limit: float             # share of the permissible length that may be used
    per_word: int
    gap_growth: float        # extra word space, nuqtas
    gap_weight: float
    min_len: float           # nuqtas; shorter insertions look like a mistake
    neighbour_penalty: float
    spread: float            # <1 shares space among more joins, >1 concentrates it on the best
    density: float           # Kashidas per word, at most


STYLES = {
    "conservative": Style("conservative", "Conservative", "Few, short extensions on the best joins only.",
                          0.42, 0.6, 1, 0.45, 0.62, 1.2, 0.45, 1.3, 0.4),
    "balanced": Style("balanced", "Balanced", "Natural distribution with moderate word spacing.",
                      0.27, 0.85, 1, 0.9, 0.55, 1.0, 0.25, 1.0, 0.8),
    "extended": Style("extended", "Extended", "Uses every permissible join to reach the target.",
                      0.13, 1.25, 2, 1.5, 0.5, 0.9, 0.08, 0.35, 2.0),
}


def whole(px: float) -> int:
    """Whole pixels that fit into the needed space. Rounded up, the work would come out wider than it was asked for."""
    return int(np.floor(px + 1e-6))


def _fill(score, cap, need):
    """l_i = cap_i * (1 - lam / score_i)+ with sum = need (or everything at cap)."""
    score, cap = np.asarray(score, float), np.asarray(cap, float)
    if len(score) == 0:
        return np.zeros(0)
    if cap.sum() <= need:
        return cap.copy()
    lo, hi = 0.0, float(score.max())
    for _ in range(60):
        lam = (lo + hi) / 2
        if (cap * np.clip(1 - lam / score, 0, None)).sum() > need:
            lo = lam
        else:
            hi = lam
    return cap * np.clip(1 - hi / score, 0, None)


def _choose(sites, st: Style, nuqta: float, words: int):
    """At most `per_word` joins per word, best first, avoiding crowding."""
    # a stroke that is probably not a join is only ever opened by hand
    ok = [s for s in sites if not s.get("extra") and s["score"] >= st.min_score and s["is_join"] >= 0.6 and s["limit"] * st.limit >= st.min_len and not s["forbidden"] and s["level"] != "forbidden"]
    ok.sort(key=lambda s: -s["score"])
    taken, used = [], {}
    most = max(1, int(np.ceil(st.density * words)))
    for s in ok:
        if len(taken) >= most:
            break
        n = used.get(s["word"], 0)
        if n >= st.per_word:
            continue
        if n and any(t["body"] == s["body"] and t["word"] == s["word"] and abs(t["order"] - s["order"]) < 2 for t in taken):
            continue                              # never two consecutive joins of one word
        taken.append(s); used[s["word"]] = n + 1
    eff = []
    for s in taken:
        crowd = sum(np.exp(-(abs(s["x"] - t["x"]) / (7 * nuqta)) ** 2) * (t["score"] > s["score"]) for t in taken if t is not s)
        eff.append((s["score"] * max(0.25, 1 - st.neighbour_penalty * crowd)) ** st.spread)
    return taken, eff


def plan_line(line: dict, sites: list[dict], gaps: list[dict], need_px: float, nuqta: float, st: Style,
              avoid_x: list[tuple[float, float]] = ()) -> dict:
    taken, eff = _choose(sites, st, nuqta, _words(line))
    for i, s in enumerate(taken):                 # do not stack long Kashidas over those of the previous line
        eff[i] *= 1 - 0.35 * max((w * np.exp(-((s["x"] - x) / (5 * nuqta)) ** 2) for x, w in avoid_x), default=0)
    gs = [g for g in gaps if g["kind"] == "word"]
    need = need_px / nuqta
    while True:
        sc = eff + [st.gap_weight] * len(gs)
        cap = [s["limit"] * st.limit for s in taken] + [st.gap_growth] * len(gs)
        l = _fill(sc, cap, need)
        short = [i for i in range(len(taken)) if l[i] < st.min_len]
        if not short:
            break
        # drop the weakest join that would only get a stub, then pour again
        i = min(short, key=lambda i: (eff[i], l[i]))
        taken.pop(i); eff.pop(i)
    out_s = {s["id"]: int(round(l[i] * nuqta)) for i, s in enumerate(taken)}
    out_g = {g["id"]: int(round(l[len(taken) + i] * nuqta)) for i, g in enumerate(gs)}
    got = sum(out_s.values()) + sum(out_g.values())
    # rounding: give the last pixels to the longest extension with room
    diff = whole(need_px) - got
    if out_s and 0 < abs(diff) <= len(out_s) + len(out_g) + 1:
        k = max(out_s, key=out_s.get); out_s[k] += diff; got += diff
    return dict(sites=out_s, gaps=out_g, added=got, need=whole(need_px))


def _words(line: dict) -> int:
    return line.get("words") or len({b.get("word", 0) for b in line["bodies"]})


def capacity(line, sites, gaps, nuqta, st: Style) -> float:
    taken, _ = _choose(sites, st, nuqta, _words(line))
    return (sum(s["limit"] * st.limit for s in taken) + st.gap_growth * sum(g["kind"] == "word" for g in gaps)) * nuqta


def plan(model: dict, need_px: float, key: str) -> dict:
    """Plan for the whole composition. Each line receives the same extra width so margins survive."""
    st = STYLES[key]
    nuqta = model["nib"]
    S, G, lines, prev = {}, {}, [], []
    for line in model["lines"]:
        sites = [s for s in model["sites"] if s["line"] == line["id"]]
        gaps = [g for g in model["gaps"] if g["line"] == line["id"]]
        r = plan_line(line, sites, gaps, need_px, nuqta, st, prev)
        S.update(r["sites"]); G.update(r["gaps"])
        by = {s["id"]: s for s in sites}
        prev = [(by[i]["x"], min(1.0, v / nuqta / 5)) for i, v in r["sites"].items()]
        lines.append(dict(line=line["id"], added=r["added"], need=r["need"], capacity=int(capacity(line, sites, gaps, nuqta, st)),
                          kashidas=len(r["sites"])))
    added = min((l["added"] for l in lines), default=0)
    return dict(key=key, label=st.label, note=st.note, state=dict(sites=S, gaps=G, marks={}, sag={}), lines=lines,
                added=added, need=whole(need_px), feasible=all(l["added"] >= l["need"] - 1 for l in lines),
                max_added=int(min((l["capacity"] for l in lines), default=0)))
