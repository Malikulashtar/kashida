"""Training samples from real manuscripts, labelled by aligning their transcription.

    python weak_labels.py --lines DIR --prefix b6675 upenn44 --out real.npz

DIR holds line images and meta.json: {"name": {"text": "..."}}. Only lines whose text aligns
well are used. Keep the manuscript used for testing out of --prefix.
"""
import argparse
import json
import os
import sys
from multiprocessing import Pool

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.core import align  # noqa: E402
from app.core.candidates import find_all  # noqa: E402
from app.core.letters import FAMILIES  # noqa: E402
from app.core.patches import attach_kind_lut, patch, scalars  # noqa: E402
from app.core.preprocess import PreprocessOptions, extract_ink  # noqa: E402
from app.core.recogniser import recognise  # noqa: E402
from app.core.structure import analyse  # noqa: E402


def one(job):
    path, text, min_conf = job
    cv2.setNumThreads(1)
    out = []
    try:
        im = cv2.cvtColor(cv2.imread(path), cv2.COLOR_BGR2RGBA)
        for contrast in (1.0, 0.8, 1.25):                 # three ink densities of the same line
            ink = extract_ink(im, PreprocessOptions(contrast=contrast))
            s = analyse(ink.darkness, ink.threshold, .35, True, 1); attach_kind_lut(s)
            ks = [k for k in find_all(s) if k.reject != "loop"]
            recognise(s, ks)
            by = {}
            for k in sorted(ks, key=lambda k: -k.x):
                if k.reject not in ("no_letter_right", "no_letter_left"):
                    by.setdefault(k.comp, []).append(k)
            r = align.align_line(s, 0, text, by)
            if r["confidence"] < min_conf:
                continue
            for k in ks:
                q, pc = k.features.get("pair"), k.features.get("p_conn", .5)
                if q:
                    y = (1, FAMILIES.index(q[0]), FAMILIES.index(q[1]), int(q[2]), -1)
                elif k.features.get("aligned") and pc < 0.8 or k.reject and pc < 0.5:
                    y = (0, -1, -1, -1, -1)
                else:
                    continue
                out.append((patch(s, k), scalars(k), y))
    except ValueError:
        pass
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--lines", required=True); ap.add_argument("--prefix", nargs="+", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--min-conf", type=float, default=.6)
    a = ap.parse_args()
    meta = json.load(open(os.path.join(a.lines, "meta.json"), encoding="utf8"))
    jobs = [(os.path.join(a.lines, n + ".png"), v["text"], a.min_conf) for n, v in meta.items() if n.startswith(tuple(a.prefix))]
    with Pool(4) as p:
        R = [x for r in p.imap_unordered(one, jobs) for x in r]
    Y = np.array([r[2] for r in R], np.int16)
    np.savez_compressed(a.out, P=np.stack([r[0] for r in R]), S=np.stack([r[1] for r in R]), Y=Y)
    print(len(Y), "samples,", int(Y[:, 0].sum()), "joins")
