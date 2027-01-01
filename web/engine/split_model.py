"""joins.onnx -> joins_conv.onnx (read by any OpenCV) + joins_dense.npz (the last three layers,
done in NumPy by recogniser.py). Same numbers, no retraining.  python split_model.py in.onnx outdir"""
import sys
from pathlib import Path

import numpy as np


def varint(b, i):
    r = s = 0
    while True:
        c = b[i]; i += 1; r |= (c & 127) << s; s += 7
        if c < 128: return r, i


def parse(b):
    i, out = 0, []
    while i < len(b):
        k, i = varint(b, i)
        if k & 7 == 0: v, i = varint(b, i)
        elif k & 7 == 2:
            n, i = varint(b, i); v = b[i:i + n]; i += n
        else:
            n = {5: 4, 1: 8}[k & 7]; v = b[i:i + n]; i += n
        out.append((k >> 3, k & 7, v))
    return out


def enc(n):
    o = b""
    while True:
        c = n & 127; n >>= 7; o += bytes([c | (128 if n else 0)])
        if not n: return o


def dump(fields):
    return b"".join(enc(f << 3 | w) + (enc(v) if w == 0 else enc(len(v)) + v if w == 2 else v) for f, w, v in fields)


def split(src: Path, out: Path):
    model = parse(src.read_bytes())
    g = parse(next(v for f, _, v in model if f == 7))
    get = lambda m, n: [v for f, _, v in parse(m) if f == n]
    nodes = [v for f, _, v in g if f == 1]
    cut = next(i for i, n in enumerate(nodes) if get(n, 4)[0] == b"Gemm")
    last = get(nodes[cut - 1], 2)[0]
    dense, used = {}, {i for n in nodes[:cut] for i in get(n, 1)}
    init = {get(v, 8)[0]: v for f, _, v in g if f == 5}
    for name, n in zip("abc", [n for n in nodes if get(n, 4)[0] == b"Gemm"]):
        for key, t in zip((name, name + "0"), get(n, 1)[1:]):
            dense[key] = np.frombuffer(get(init[t], 9)[0], np.float32).reshape(get(init[t], 1))
    new = []
    k = 0
    for f, w, v in g:
        if f == 1:
            k += 1
            if k > cut: continue
        if f == 5 and get(v, 8)[0] not in used: continue
        if f == 11 and get(v, 1)[0] not in used: continue
        if f == 12:                                                    # the output is now the flattened picture layers
            shape = dump([(1, 2, dump([(2, 2, b"n")])), (1, 2, dump([(1, 0, dense["a"].shape[1])]))])
            v = dump([(1, 2, last), (2, 2, dump([(1, 2, dump([(1, 0, 1), (2, 2, shape)]))]))])
        new.append((f, w, v))
    out.mkdir(parents=True, exist_ok=True)
    (out / "joins.onnx").write_bytes(dump([(f, w, dump(new) if f == 7 else v) for f, w, v in model]))
    np.savez(out / "joins_dense.npz", **dense)


if __name__ == "__main__":
    split(Path(sys.argv[1]), Path(sys.argv[2]))
