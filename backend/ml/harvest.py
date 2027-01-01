"""Turn the calligrapher's own decisions into training data.

Every export records which joins were accepted. This re-analyses those projects and writes
the accepted joins as positives and removed strong suggestions as negatives, to be passed to
train.py as --real. Joins that were merely left unused are not treated as mistakes.

    python harvest.py --data ../data --out real.npz
"""
import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    from app.core.candidates import find_in_component
    from app.core.letters import FAMILIES
    from app.core.patches import attach_kind_lut, patch, scalars
    from app.service import Projects
    P, S, Y = [], [], []
    pr = Projects(Path(a.data))
    for d in sorted(pr.root.iterdir()):
        f = d / "feedback.jsonl"
        if not f.exists():
            continue
        rec = json.loads(f.read_text(encoding="utf8").splitlines()[-1])      # the final decision counts
        s = pr.get(d.name).an.structure
        attach_kind_lut(s)
        ks = [k for l in s.lines for c in l.bodies for k in find_in_component(s, s.comps[c]) if k.right is not None and k.reject != "loop"]
        model = {(round(q["x"]), round((q["top"] + q["bot"]) / 2)): q for q in pr.get(d.name).an.model["sites"]}
        for r in rec["sites"]:
            k = min(ks, key=lambda k: abs(k.x / s.scale - r["x"]) + abs((k.top + k.bot) / 2 / s.scale - r["y"]), default=None)
            if k is None or abs(k.x / s.scale - r["x"]) > s.nib / s.scale:
                continue
            q = model.get((round(r["x"]), round(r["y"])))
            known = bool(q and q["letters_known"])
            if r["used"]:
                Y.append((1, FAMILIES.index(r["right"]) if known else -100, FAMILIES.index(r["left"]) if known else -100, int(bool(q and q["left"].get("final"))), -1))
            elif not known and r["score"] > 0.4:
                Y.append((0, -1, -1, -1, -1))
            else:
                continue
            P.append(patch(s, k)); S.append(scalars(k))
    if not Y:
        sys.exit("No feedback yet. Export some finished compositions first.")
    np.savez_compressed(a.out, P=np.stack(P), S=np.stack(S), Y=np.array(Y, np.int16))
    print(len(Y), "decisions,", sum(y[0] for y in Y), "accepted")


if __name__ == "__main__":
    main()
