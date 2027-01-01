"""Train the join recogniser and export it to ONNX (run by OpenCV at inference, no torch needed).

    python train.py --data synth1.npz [--real real.npz] --out ../app/core/data/joins.onnx
"""
import argparse
import json
import os
import sys

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.core.letters import FAMILIES  # noqa: E402
from app.core.patches import N_SCALAR, PH, PW  # noqa: E402

NF = len(FAMILIES)


class JoinNet(nn.Module):
    """Small CNN. Output: [connection logit, right family (17), left family (17), left-is-final logit]"""

    def __init__(self):
        super().__init__()
        def b(i, o): return nn.Sequential(nn.Conv2d(i, o, 3, padding=1), nn.BatchNorm2d(o), nn.ReLU())
        self.f = nn.Sequential(b(3, 24), b(24, 24), nn.MaxPool2d(2), b(24, 48), b(48, 48), nn.MaxPool2d(2),
                               b(48, 80), nn.MaxPool2d(2), b(80, 96))
        h, w = PH // 8, PW // 8
        self.p = nn.Linear(96 * h * w, 192)
        self.h = nn.Sequential(nn.Dropout(0.35), nn.Linear(192 + N_SCALAR, 128), nn.ReLU(), nn.Dropout(0.2),
                               nn.Linear(128, 2 + 2 * NF))

    def forward(self, x, s):
        z = self.f(x).flatten(1)
        return self.h(torch.cat([F.relu(self.p(z)), s], 1))


def augment(x):
    """Small shifts and channel erasure; the geometry itself is augmented in synth.py."""
    n = x.shape[0]
    th = torch.zeros(n, 2, 3)
    a = 1 + (torch.rand(n) - .5) * .22
    th[:, 0, 0] = a; th[:, 1, 1] = a * (1 + (torch.rand(n) - .5) * .12)
    th[:, 0, 1] = (torch.rand(n) - .5) * .2
    th[:, 0, 2] = (torch.rand(n) - .5) * .06; th[:, 1, 2] = (torch.rand(n) - .5) * .08
    x = F.grid_sample(x, F.affine_grid(th, x.shape, align_corners=False), align_corners=False)
    drop = torch.rand(n) < .12
    x[drop, 1] = 0                      # unvocalised / undotted
    return x


def loss_fn(o, y, w):
    c, r, l, f = o[:, 0], o[:, 1:1 + NF], o[:, 1 + NF:1 + 2 * NF], o[:, 1 + 2 * NF]
    m = y[:, 0] == 1
    L = (F.binary_cross_entropy_with_logits(c, y[:, 0].float(), reduction="none") * w).mean() * 1.5
    if m.any():
        L = L + (F.cross_entropy(r[m], y[m, 1].long(), label_smoothing=.05, reduction="none") * w[m]).mean() \
              + (F.cross_entropy(l[m], y[m, 2].long(), label_smoothing=.05, reduction="none") * w[m]).mean() \
              + .4 * (F.binary_cross_entropy_with_logits(f[m], y[m, 3].float(), reduction="none") * w[m]).mean()
    return L


@torch.no_grad()
def evaluate(net, P, S, Y):
    net.eval()
    o = torch.cat([net(torch.tensor(P[i:i + 512]).float() / 255, torch.tensor(S[i:i + 512])) for i in range(0, len(P), 512)])
    p = torch.sigmoid(o[:, 0]).numpy(); y = Y[:, 0] == 1
    pred = p > .5
    m = y
    r = o[:, 1:1 + NF].argmax(1).numpy(); l = o[:, 1 + NF:1 + 2 * NF].argmax(1).numpy()
    return dict(n=int(len(y)), precision=float((pred & y).sum() / max(pred.sum(), 1)), recall=float((pred & y).sum() / max(y.sum(), 1)),
                right_family=float((r[m] == Y[m, 1]).mean()), left_family=float((l[m] == Y[m, 2]).mean()))


def fit(P, S, Y, W, epochs, seed=0, val=None, init=None, lr=2e-3):
    torch.manual_seed(seed); np.random.seed(seed)
    net = JoinNet()
    if init:
        net.load_state_dict(init)
    opt = torch.optim.AdamW(net.parameters(), lr=lr, weight_decay=2e-3)
    n = len(Y); bs = 256
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, lr, total_steps=epochs * (n // bs + 1))
    for ep in range(epochs):
        net.train(); tot = 0
        for ix in np.array_split(np.random.permutation(n), n // bs + 1):
            x = augment(torch.tensor(P[ix]).float() / 255); s = torch.tensor(S[ix])
            s = s + torch.randn_like(s) * .06
            L = loss_fn(net(x, s), torch.tensor(Y[ix]), torch.tensor(W[ix]))
            opt.zero_grad(); L.backward(); opt.step(); sched.step(); tot += float(L.detach()) * len(ix)
        print(f"epoch {ep + 1}/{epochs} loss {tot / n:.3f}", evaluate(net, *val) if val and (ep == epochs - 1) else "", flush=True)
    return net


def export(net, path):
    net.eval()
    torch.onnx.export(net, (torch.zeros(1, 3, PH, PW), torch.zeros(1, N_SCALAR)), path, input_names=["patch", "scalars"],
                      output_names=["out"], opset_version=17, dynamo=False, dynamic_axes={"patch": {0: "n"}, "scalars": {0: "n"}, "out": {0: "n"}})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, nargs="+"); ap.add_argument("--real")
    ap.add_argument("--init", help="state file to continue from"); ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--max-each", type=int, default=0, help="use at most this many samples per data file"); ap.add_argument("--out")
    ap.add_argument("--epochs", type=int, default=6); ap.add_argument("--holdout-font", type=int, default=-1)
    ap.add_argument("--real-weight", type=float, default=2.0); ap.add_argument("--state"); ap.add_argument("--report")
    a = ap.parse_args()
    torch.set_num_threads(max(1, (os.cpu_count() or 4) - 1))
    ds = [np.load(f) for f in a.data]
    def part(d, k):
        n = len(d["Y"]); i = np.random.RandomState(1).permutation(n)[:a.max_each or n]
        return d[k][i]
    d = ds[0]
    P, S, Y = (np.concatenate([part(q, k) for q in ds]) for k in "PSY")
    W = np.ones(len(Y), np.float32)
    if a.holdout_font >= 0:
        te = Y[:, 4] == a.holdout_font
        val = (P[te], S[te], Y[te]); P, S, Y, W = P[~te], S[~te], Y[~te], W[~te]
        name = f"unseen font {d['fonts'][a.holdout_font]}"
    else:
        rs = np.random.RandomState(0).rand(len(Y)) < .06
        val = (P[rs], S[rs], Y[rs]); P, S, Y, W = P[~rs], S[~rs], Y[~rs], W[~rs]; name = "random 6%"
    if a.real:
        r = np.load(a.real)
        P = np.concatenate([P, r["P"]]); S = np.concatenate([S, r["S"]]); Y = np.concatenate([Y, r["Y"]])
        W = np.concatenate([W, np.full(len(r["Y"]), a.real_weight, np.float32)])
    net = fit(P, S, Y, W, a.epochs, val=val, init=torch.load(a.init) if a.init else None, lr=a.lr)
    rep = {name: evaluate(net, *val)}
    print(json.dumps(rep, indent=1))
    if a.out:
        export(net, a.out)
    if a.state:
        torch.save(net.state_dict(), a.state)
    if a.report:
        json.dump(rep, open(a.report, "w"), indent=1)


if __name__ == "__main__":
    main()
