"""The picture on the start screen: part of the sample line, before and after, made by this engine.
Usage: python home_art.py sample.png out.json x0 x1 target(share)"""
import json
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.core import vector                                                 # noqa: E402
from app.core.kashida import edges                                          # noqa: E402
from app.service import Projects                                            # noqa: E402

src, out, x0, x1, grow = Path(sys.argv[1]), Path(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5])
P = Projects(Path(tempfile.mkdtemp()))
i = P.create(src.read_bytes(), src.name)["id"]
r = P.analyse(i, dict(width_in=20, target_width_in=20 * grow, area=[x0, 0, x1, 1]))
m, w = r["model"], P.get(i)
st = r["plans"][int(sys.argv[6]) if len(sys.argv) > 6 else 1]["state"]
print([(s["right"]["ar"] + "-" + s["left"]["ar"], round(st["sites"].get(s["id"], 0) / m["nib"], 1), s["level"]) for s in m["sites"]])
after = w.vec.stitched(st, 20 * grow * m["ppi"])
f = 1000 / after.width
d = lambda doc: " ".join(vector._d([tuple(z * f for z in g) for g in c.segs], True, 1) for s in doc.shapes for c in s.contours)
from app.core.layout import compute                                         # noqa: E402
sh, W = compute(m, {**st, "marks": {}}), after.width * w.vec.k
gold = []
for s in m["sites"]:
    L = st["sites"].get(s["id"], 0)
    if L <= 0: continue
    extra = W - m["width"]; off = extra - (extra - sh.line_added[s["line"]]) / 2
    u = np.linspace(0, s["zone"]["len"] + round(L), 60)
    t, b = edges(s["zone"], round(L), u, m["nib"], m["hand"]["curve"], 1.0)
    X = s["zone"]["right"] + off - sh.sites[s["id"]] - u
    q = np.r_[np.c_[X, t], np.c_[X, b][::-1]] * f / w.vec.k
    gold.append("M" + "L".join(f"{a:.1f} {c:.1f}" for a, c in q) + "Z")
h = w.doc.height * f
json.dump(dict(w=1000, h=round(2 * h + 30), down=round(h + 30), shift=round(1000 - w.doc.width * f, 1), before=d(w.doc), after=d(after), gold=" ".join(gold)), open(out, "w"))
print("art", out.stat().st_size, "bytes", round(h))
