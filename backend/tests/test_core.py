import io
import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from app.core import clean, letters, planner, rules, trace, vector
from app.core.kashida import depth, drop, edges
from app.core.layout import compute

SAMPLES = Path(__file__).resolve().parents[2] / "samples"


def all_open(m, nuqta=3.0):
    return dict(sites={s["id"]: nuqta * m["nib"] for s in m["sites"]},
                gaps={g["id"]: 0.5 * m["nib"] for g in m["gaps"]}, marks={}, sag={})


def cover(doc, w):
    return vector.rasterise(doc, w)[..., 3].astype(int)


# ------------------------------------------------------------------ step one: clean outlines

def test_outline_follows_the_handwriting(line):
    """The traced outline and the ink of the scan cover the same area."""
    w = line
    src = np.array(Image.open(SAMPLES / "naskh-manuscript-line.png").convert("RGBA"))
    from app.core.preprocess import PreprocessOptions, extract_ink
    ink = extract_ink(src, PreprocessOptions())
    a = ink.darkness > ink.threshold
    b = cover(w.doc, src.shape[1]) > 127
    assert (a & b).sum() / (a | b).sum() > 0.82 and b.sum() / a.sum() < 1.09      # this scan has steps 4 px high
    assert w.traced["mean"] < 0.035 and w.traced["p99"] < 0.12           # of a pen width


def test_tracing_a_clean_scan_gives_back_the_drawing():
    """Render a known outline, trace the picture, compare with the outline it came from."""
    doc = vector.read_svg((SAMPLES / "naskh-outline.svg").read_bytes())
    n = 2600
    a = cover(doc, n)
    from app.core.structure import stroke_width
    shapes, st, _ = trace.trace(np.dstack([(255 - a).astype(np.uint8)] * 3), a.astype(np.float32) / 255, 0.5, stroke_width((a > 127).astype(np.uint8)), trace.TraceOptions())
    b = cover(vector.VectorDoc(n, a.shape[0], shapes), n) > 127
    a = a > 127
    assert (a & b).sum() / (a | b).sum() > 0.95
    assert b.sum() / a.sum() == pytest.approx(1, abs=0.015)               # no fatter, no thinner
    assert st["mean"] < 0.02


def _draw(size, f):
    """A high-resolution drawing brought down to scan size: darkness 0..1."""
    k = 8
    im = np.zeros((size[1] * k, size[0] * k), np.uint8)
    f(im, k)
    return cv2.resize(im, size, interpolation=cv2.INTER_AREA).astype(np.float32) / 255


def _traced(d, nib, **kw):
    return trace.trace(np.dstack([(255 * (1 - d)).astype(np.uint8)] * 3), d, 0.5, nib, trace.TraceOptions(**kw))[:2]


def test_round_forms_stay_round_and_corners_stay_sharp():
    pts = np.array([[260, 60], [300, 40], [320, 80], [280, 100]])          # a dot, as a broad pen makes it
    d = _draw((400, 160), lambda im, k: (cv2.circle(im, (100 * k, 80 * k), 50 * k, 255, -1), cv2.fillPoly(im, [pts * k], 255)))
    shapes, st = _traced(d, 20)
    assert len(shapes) == 2 and st["p99"] < 0.06
    disc, dot = sorted(shapes, key=lambda s: s.contours[0].segs[0][0].real)
    p = np.array([vector._pt(g, t) for g in disc.contours[0].segs for t in np.linspace(0, 1, 20)])
    assert np.abs(np.abs(p - (100 + 80j)) - 50).max() < 0.6               # px (pen width 20); no flats, no shrinking
    assert len(disc.contours[0].segs) <= 12                               # and few nodes
    nodes = np.array([g[0] for g in dot.contours[0].segs])
    for x, y in pts:
        assert np.abs(nodes - complex(x, y)).min() < 1.2, (x, y)


def test_eyes_stay_open_and_dry_pen_streaks_are_filled():
    def f(im, k):
        cv2.circle(im, (90 * k, 80 * k), 36 * k, 255, -1); cv2.circle(im, (90 * k, 80 * k), 12 * k, 0, -1)      # the eye of a letter
        cv2.rectangle(im, (180 * k, 60 * k), (380 * k, 90 * k), 255, -1); cv2.line(im, (200 * k, 75 * k), (360 * k, 75 * k), 120, 2 * k)
    d = _draw((420, 160), f)
    for on, holes in ((True, [0, 1]), (False, [0, 1])):
        shapes, _ = _traced(d, 24, close_gaps=on)
        got = sorted(len(s.contours) - 1 for s in shapes)
        assert got[-1] >= 1 and len(shapes) == 2
        if on: assert got == holes


def test_smoothing_removes_a_tremor_but_not_the_shape():
    rng = np.random.default_rng(3)
    x = np.arange(40, 560)
    y = 90 + 26 * np.sin((x - 40) / 520 * np.pi)
    up, lo = y - 12 + cv2.GaussianBlur(rng.normal(0, 3.2, (1, len(x))), (0, 0), 2)[0], y + 12 + cv2.GaussianBlur(rng.normal(0, 3.2, (1, len(x))), (0, 0), 2)[0]
    d = _draw((600, 170), lambda im, k: cv2.fillPoly(im, [np.round(np.r_[np.c_[x, up], np.c_[x, lo][::-1]] * k).astype(int)], 255))
    n = {}
    for s in (0.0, 0.35, 1.0):
        shapes, st = _traced(d, 24, smooth=s)
        n[s] = st["nodes"]
        assert st["max"] < 0.35
    assert n[0.0] > n[0.35] > n[1.0]


def test_two_inks_keep_their_colours_and_shades_of_one_ink_become_one():
    rgb = np.full((120, 500, 3), 250, np.uint8)
    for i, c in enumerate(((22, 20, 26), (34, 33, 40), (190, 30, 35))):
        cv2.rectangle(rgb, (40 + 150 * i, 40), (130 + 150 * i, 62), c, -1)
    d = (250 - rgb.min(2)) / 250.0
    shapes, *_ = trace.trace(rgb, d.astype(np.float32), 0.4, 22, trace.TraceOptions())
    fills = [s.fill for s in sorted(shapes, key=lambda s: s.contours[0].segs[0][0].real)]
    assert fills[0] == fills[1] == (0, 0, 0) and np.abs(np.subtract(fills[2], (190, 30, 35))).max() <= 2


def test_bold_letters_at_the_border_are_not_the_edge_of_a_sheet():
    """A tight box round bold writing: strokes that touch the border divide the paper, they do not end it."""
    im = np.full((240, 1500, 3), 255, np.uint8)
    for x in range(120, 1500, 130):
        cv2.line(im, (x, 0), (x - 20, 200), (0, 0, 0), 24)
        cv2.line(im, (x - 20, 200), (x - 110, 190), (0, 0, 0), 24)
    assert clean.paper_mask(im) is None


def test_table_around_a_photographed_sheet_is_left_out():
    im = np.full((900, 1200, 3), (70, 60, 52), np.uint8)
    im[90:840, 130:1100] = (236, 234, 228)
    cv2.rectangle(im, (400, 400), (800, 425), (20, 20, 20), -1)
    m = clean.paper_mask(im)
    assert m is not None and m[450, 600] and not m[20, 20] and not m[890, 1190]
    out = clean.blank_outside(np.dstack([im, np.full(im.shape[:2], 255, np.uint8)]), m)
    assert out[20, 20, :3].min() > 210 and np.array_equal(out[412, 600, :3], im[412, 600])
    assert clean.paper_mask(im[100:830, 140:1090]) is None                 # the sheet fills the picture


def test_part_of_a_page_can_be_chosen_and_straightened():
    im = np.zeros((400, 1000, 4), np.uint8); im[..., 3] = 255; im[190:210, 100:900, :3] = 255
    assert clean.region(im, (0.25, 0.4, 0.75, 0.6)).shape[:2] == (80, 500)
    r = clean.region(im, None, 5.0)[..., 0]
    a, b = r[:, 200].argmax(), r[:, 800].argmax()
    assert a - b == pytest.approx(600 * np.tan(np.radians(5)), abs=2)       # counter-clockwise: the right end rises


# ------------------------------------------------------------------ the letters are never altered

@pytest.mark.parametrize("nuqta", [0, 1.0, 3.0, 8.0])
def test_every_point_of_every_letter_survives(service, nuqta):
    P, pid, w = service
    r = P.verify(pid, all_open(w.an.model, nuqta), 0)
    assert r["unchanged"] == r["points"] > 800


def test_nothing_changes_until_something_is_opened(line):
    w = line
    a, b = cover(w.doc, 3000), cover(w.vec.stitched({}, None), 3000)
    d = np.abs(a - b)                                                      # the renderer flattens a divided curve a little differently
    assert d.max() < 90 and (d > 24).sum() < 0.002 * (a > 127).sum()


def test_letters_look_the_same_after_moving(line):
    """Independent of the outlines: compare pictures of each letter before and after."""
    w = line; m = w.an.model
    st = all_open(m, 4)
    sh = compute(m, st)
    a, b = cover(w.vec.stitched({}, None), m["width"]), cover(w.vec.stitched(st, m["width"] + max(sh.line_added.values())), m["width"] + max(sh.line_added.values()))
    extra = b.shape[1] - a.shape[1]
    zones = [(s["zone"]["left"], s["zone"]["right"]) for s in m["sites"]]
    seen = 0
    for p in m["pieces"]:
        if not p["w"]: continue
        off = extra - (extra - sh.line_added[p["line"]]) / 2 - sh.pieces[p["id"]]
        assert off == int(off)
        own = w.an.pid[p["y"]:p["y"] + p["h"], p["x"]:p["x"] + p["w"]] == p["i"]
        own = cv2.erode(own.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        xs = np.arange(p["x"], p["x"] + p["w"])
        own &= ~np.any([(xs > l - 2) & (xs < r + 2) for l, r in zones], axis=0)[None]
        if not own.any(): continue
        A = a[p["y"]:p["y"] + p["h"], p["x"]:p["x"] + p["w"]][own]
        B = b[p["y"]:p["y"] + p["h"], p["x"] + int(off):p["x"] + int(off) + p["w"]][own]
        assert (np.abs(A - B) > 24).mean() < 0.002, p["id"]
        seen += own.sum()
    assert seen > 50_000


def test_editing_one_kashida_leaves_everything_to_its_right_in_place(line):
    m = line.an.model
    s = sorted(m["sites"], key=lambda q: -q["x"])[len(m["sites"]) // 2]
    a, b = compute(m, dict(sites={})), compute(m, dict(sites={s["id"]: 200}))
    right = [p for p in m["pieces"] if p["x"] > s["x"] + 3 * m["nib"] and p["w"]]
    assert right and all(a.pieces[p["id"]] == b.pieces[p["id"]] == 0 for p in right)


# ------------------------------------------------------------------ shape of the stroke

NIB = 20.0


def join(span=3.0, own=None, right=True, left=True, slope=0.0):
    """A connection as measured from artwork: right end, bowl, left end (corner or smooth)."""
    s = np.linspace(0, 1, 41)
    bot = 100 + 4 * (depth(span) if own is None else own) * s * (1 - s) * NIB + slope * span * NIB * s
    return dict(right=1000.0, left=1000 - span * NIB, len=span * NIB, top=(bot - 1.05 * NIB).tolist(), bot=bot.tolist(), mid=0.5 * span * NIB,
                corner_right=right, corner_left=left, weight=1.05 * NIB)


def shape(z, nuqta, **kw):
    u = np.linspace(0, z["len"] + nuqta * NIB, 400)
    return (u, *edges(z, nuqta * NIB, u, NIB, **kw))


@pytest.mark.parametrize("z", [join(), join(1.6), join(6), join(right=False), join(left=False, own=0.1), join(right=False, left=False, own=0.0), join(slope=-0.2)])
@pytest.mark.parametrize("nuqta", [0.5, 2, 5, 12])
def test_both_ends_stay_exactly_where_they_are(z, nuqta):
    u, t, b = shape(z, nuqta)
    assert t[0] == pytest.approx(z["top"][0], abs=1e-6) and b[0] == pytest.approx(z["bot"][0], abs=1e-6)
    assert t[-1] == pytest.approx(z["top"][-1], abs=1e-6) and b[-1] == pytest.approx(z["bot"][-1], abs=1e-6)
    assert np.abs(np.diff(t)).max() < 1.0 * (u[1] - u[0]) + 0.05 and np.abs(np.diff(b)).max() < 1.0 * (u[1] - u[0]) + 0.05


@pytest.mark.parametrize("z", [join(), join(5), join(own=0.0), join(own=0.0, right=False, left=False), join(own=0.05, left=False)])
@pytest.mark.parametrize("nuqta", [3, 5, 8, 12])
def test_kashida_is_a_bowl_and_never_a_straight_bar(z, nuqta):
    """Even where the original stroke is dead level, the longer one hangs."""
    u, t, b = shape(z, nuqta)
    hang = lambda e: (e - (e[0] + (e[-1] - e[0]) * u / u[-1])).max() / NIB
    want = depth(z["len"] / NIB + nuqta)
    assert 0.75 * want < hang(b) < 1.3 * want
    assert 0.7 * want < hang(t) < 1.35 * want
    # one bowl: down, then up
    d = np.diff(b); turn = np.flatnonzero(np.diff(np.sign(d[np.abs(d) > 1e-4])))
    assert len(turn) == 1


def test_bowls_follow_the_measured_hand():
    """951 joins of the reference: medians of depth against span, both in nuqta."""
    for span, got in ((2.0, .36), (3.0, .59), (4.4, .71), (5.3, .84), (6.2, 1.04), (7.1, .95)):
        assert depth(span) == pytest.approx(got, abs=0.13)
    # and the shape is their parabola, not a flat bottom with turned-up ends
    u, _, b = shape(join(3), 5)
    p = (b - b[0]) / (b - b[0]).max()
    q = np.interp(np.linspace(0, 1, 11), u / u[-1], p)
    assert np.abs(q - 4 * np.linspace(0, 1, 11) * (1 - np.linspace(0, 1, 11))).max() < 0.05


def test_a_smooth_end_has_no_kink():
    for z in (join(right=False, left=False, own=0.0), join(right=False, own=0.4)):
        u, t, b = shape(z, 6)
        a = np.degrees(np.arctan(np.gradient(b, u)))
        assert np.abs(np.diff(a)).max() < 3.5                               # degrees from one sample (0.02 nib) to the next


def test_weight_of_the_stroke_is_kept():
    for z in (join(), join(right=False, left=False, own=0.1)):
        for nuqta in (2, 6, 12):
            u, t, b = shape(z, nuqta)
            assert (b - t).min() > 0.88 * NIB and (b - t).max() < 1.2 * NIB


def test_short_extension_grows_out_of_the_original():
    z = join(own=0.9)
    b0 = np.array(z["bot"])
    u, _, b = shape(z, 0.05)
    assert np.abs(np.interp(np.linspace(0, 1, 41), u / u[-1], b) - b0).max() < 0.06 * NIB
    last = 0
    for n in (1, 2, 4, 8, 12):
        d = drop(z, n * NIB, NIB)
        assert d >= last - 0.02 * NIB; last = d


def test_curve_control():
    z = join()
    h = [drop(z, 6 * NIB, NIB) + max(z["bot"]) - z["bot"][0]]
    for c in (0.0, 0.5, 2.0):
        u, _, b = shape(z, 6, curve=c)
        h.append(b.max() - b[0])
    assert h[1] < 0.05 * NIB and h[2] == pytest.approx(0.5 * h[0], rel=.15) and h[3] > 1.7 * h[0]


def test_parity_fixture_for_the_browser_port():
    cases = []
    for z, n, hand, curve in ((join(), 5, 1, 1), (join(2, right=False), 1.2, 1.2, 1), (join(5, left=False, own=.2), 9, .9, 1.6), (join(own=0, right=False, left=False, slope=.1), 4, 1, .5), (join(), 0, 1, 1)):
        u = np.linspace(0, z["len"] + n * NIB, 23)
        t, b = edges(z, n * NIB, u, NIB, hand, curve)
        cases.append(dict(zone=z, L=n * NIB, nib=NIB, hand=hand, curve=curve, u=u.tolist(), top=t.tolist(), bot=b.tolist()))
    f = Path(__file__).resolve().parents[2] / "web" / "tests" / "kashida.fixture.json"
    if f.exists():
        old = json.loads(f.read_text())
        assert len(old) == len(cases)
        for a, b in zip(old, cases):
            assert np.allclose(a["top"], b["top"]) and np.allclose(a["bot"], b["bot"])
    else:
        f.write_text(json.dumps(cases))


def test_opened_joins_are_bowls_in_real_artwork(line):
    w = line; m = w.an.model
    for key in planner.STYLES:
        for i, L in planner.plan(m, 0.25 * m["width"], key)["state"]["sites"].items():
            if L < 2 * m["nib"]: continue
            s = next(s for s in m["sites"] if s["id"] == i)
            q = w.vec.new_edge(s, L, 1, 1.0)
            line_ = np.interp(q[:, 0], q[[0, -1], 0], q[[0, -1], 1])
            assert (q[:, 1] - line_).max() / m["nib"] > 0.4, i


def test_cut_outlines_are_closed_and_complete(line):
    w = line; m = w.an.model
    for st in ({}, all_open(m, 2.5)):
        for s in w.vec.stitched(st, None).shapes:
            for c in s.contours:
                assert abs(c.segs[-1][-1] - c.segs[0][0]) * w.vec.k < 0.05 * m["nib"]
                for a, b in zip(c.segs, c.segs[1:]):
                    assert a[-1] == b[0]


# ------------------------------------------------------------------ Naskh rules

@pytest.mark.parametrize("right,left,final,level", [
    ("lam", "heh", True, "forbidden"), ("kaf", "alef", True, "forbidden"), ("beh", "waw", True, "forbidden"), ("beh", "ain", False, "forbidden"),
    ("beh", "sad", False, "forbidden"), ("seen", "hah", False, "forbidden"), ("beh", "yeh", True, "forbidden"), ("beh", "heh", True, "recommended"),
    ("beh", "tah", False, "recommended"), ("sad", "lam", False, "neutral"), ("hah", "meem", False, "discouraged"), ("lam", "alef", True, "forbidden")])
def test_letter_pairs(right, left, final, level):
    assert rules.pair(right, left, final)["level"] == level


def test_uncertain_letters_give_an_average_not_a_guess():
    n = len(letters.FAMILIES)
    r = np.zeros(n); r[letters.FAMILIES.index("beh")] = .5; r[letters.FAMILIES.index("lam")] = .5
    l = np.zeros(n); l[letters.FAMILIES.index("heh")] = 1
    assert rules.expected(r, l, 1.0)[0] == pytest.approx(.5)


def test_word_parts():
    assert letters.word_parts("استنقذنا") == ["ا", "ستنقذ", "نا"]
    assert letters.word_parts("محمد") == ["محمد"]
    assert letters.word_parts("جزاء") == ["جز", "ا", "ء"]


# ------------------------------------------------------------------ distribution

def test_space_is_not_shared_equally_and_limits_hold(line):
    m = line.an.model
    p = planner.plan(m, 0.12 * m["width"], "extended")
    L = [v for v in p["state"]["sites"].values() if v]
    assert len(L) >= 2 and max(L) > 1.15 * min(L)
    by = {s["id"]: s for s in m["sites"]}
    for k, v in p["state"]["sites"].items():
        assert not by[k]["forbidden"] and by[k]["is_join"] >= 0.6
        assert v <= by[k]["limit"] * planner.STYLES["extended"].limit * m["nib"] + len(L) + len(m["gaps"]) + 2


def test_impossible_width_is_reported_not_forced(line):
    m = line.an.model
    p = planner.plan(m, 2.0 * m["width"], "extended")
    assert not p["feasible"] and p["added"] < p["need"]
    assert p["added"] <= p["max_added"] + 1 + len(p["state"]["sites"]) + len(p["state"]["gaps"])   # whole-pixel rounding


def test_reachable_width_is_met_to_the_pixel(line):
    m = line.an.model
    need = 0.8 * planner.plan(m, 9 * m["width"], "extended")["added"]
    p = planner.plan(m, need, "extended")
    assert p["feasible"] and abs(p["added"] - need) <= 1


def test_styles_are_ordered(line):
    m = line.an.model
    a = [planner.plan(m, 3 * m["width"], k)["added"] for k in ("conservative", "balanced", "extended")]
    assert a[0] < a[1] < a[2]


def test_never_two_consecutive_joins_of_one_word(line):
    m = line.an.model
    by = {s["id"]: s for s in m["sites"]}
    used = [by[k] for k, v in planner.plan(m, 3 * m["width"], "extended")["state"]["sites"].items() if v]
    for a in used:
        assert not any(b is not a and a["body"] == b["body"] and abs(a["order"] - b["order"]) < 2 for b in used)


def test_versions_use_different_strategies(line):
    m = line.an.model
    n = {k: sum(v > 0 for v in planner.plan(m, 0.2 * m["width"], k)["state"]["sites"].values()) for k in planner.STYLES}
    assert n["conservative"] < n["extended"] and n["balanced"] <= n["extended"]


# --- ornaments ---------------------------------------------------------------------------------
def test_gold_rosette_is_kept_whole_in_its_colours_and_never_opened(tmp_path):
    """A gold filling is as light as paper; the rosette must still be traced and move as one piece."""
    import io
    from app.service import Projects
    src = np.array(Image.open(SAMPLES / "naskh-manuscript-line.png").convert("RGB"))
    paper = np.median(src.reshape(-1, 3), 0).astype(np.uint8)
    h = src.shape[0]
    im = np.concatenate([np.broadcast_to(paper, (h, 520, 3)), src], 1).copy()
    r, cx, cy = int(0.19 * h), 260, int(0.55 * h)
    gold = tuple(int(v) for v in np.clip(paper.astype(int) + [-4, -22, -95], 0, 255))
    cv2.circle(im, (cx, cy), r, gold, -1, cv2.LINE_AA)
    for k in range(6):
        t = np.pi * k / 3
        cv2.line(im, (cx, cy), (int(cx + .8 * r * np.cos(t)), int(cy + .8 * r * np.sin(t))), (60, 45, 40), 3, cv2.LINE_AA)
    b = io.BytesIO(); Image.fromarray(im).save(b, "PNG")
    P = Projects(tmp_path); pid = P.create(b.getvalue(), "g.png")["id"]
    P.analyse(pid, dict(width_in=10, target_width_in=12))
    w = P.get(pid); m = w.an.model
    k = w.vec.k
    assert w.traced["ornaments"] >= 2
    assert not [s for s in m["sites"] if s["x"] < (cx + r) * k]
    out = vector.rasterise(w.vec.stitched({}, None), im.shape[1])
    yy, xx = np.mgrid[:h, :im.shape[1]]
    disc = np.hypot(yy - cy, xx - cx) < 0.9 * r
    assert (out[..., 3][disc] > 250).mean() > 0.995
    assert np.abs(np.median(out[disc][:, :3].astype(int), 0) - gold).max() <= 6
    q = w.an.pid[int((cy - .5 * r) * k):int((cy + .5 * r) * k), int((cx - .5 * r) * k):int((cx + .5 * r) * k)]
    assert len(np.unique(q)) == 1


def test_plain_ink_is_not_mistaken_for_an_ornament(line):
    assert line.traced["ornaments"] == 0
    assert not [c for c in line.an.structure.comps.values() if c.kind == "ornament"]


def test_bowl_dips_near_an_upright_letter_and_is_even_between_teeth():
    """Measured in long joins of real Naskh: before an alif or dal the lowest point lies near the
    upright and the stroke turns up in a round foot; between two teeth it hangs evenly."""
    u = np.linspace(0, 1, 201)
    z = join(4, right=True, left=False)
    v = np.linspace(0, z["len"], len(z["bot"]))
    turn = 0.55 * NIB * np.clip(1 - (z["len"] - v) / (1.5 * NIB), 0, 1) ** 2       # the letter's own foot
    z = dict(z, top=[a - 1.25 * b for a, b in zip(z["top"], turn)], bot=[a - b for a, b in zip(z["bot"], turn)])
    S1 = z["len"] + 4 * NIB
    b = edges(z, 4 * NIB, u * S1, NIB)[1]
    chord = b - (b[0] + (b[-1] - b[0]) * u)
    assert u[chord.argmax()] > 0.52
    e = join(4)
    b = edges(e, 4 * NIB, u * (e["len"] + 4 * NIB), NIB)[1]
    chord = b - (b[0] + (b[-1] - b[0]) * u)
    assert u[chord.argmax()] == pytest.approx(0.5, abs=0.03)


def test_no_notch_beside_a_tooth(line):
    m = line.an.model
    seen = 0
    for s in m["sites"]:
        z = s["zone"]
        for corner, d in ((z["corner_right"], 1), (z["corner_left"], -1)):
            if not corner: continue
            L = 5 * m["nib"]; S1 = z["len"] + L
            g = np.linspace(0, 0.55 * m["nib"], 30)
            t = edges(z, L, g if d > 0 else S1 - g, m["nib"])[0]
            k = int(np.argmax(t >= t[0] - 1e-6))
            assert np.all(np.diff(t[k:]) >= -0.02 * m["nib"]); seen += 1
    assert seen


def test_anchors_sit_on_the_extrema():
    """A ring drawn as two ellipses: four anchors each, with level or upright handles."""
    a = np.zeros((500, 700), np.uint8)
    cv2.ellipse(a, (350 * 16, 250 * 16), (240 * 16, 160 * 16), 17, 0, 360, 255, -1, cv2.LINE_AA, 4)
    cv2.ellipse(a, (350 * 16, 250 * 16), (205 * 16, 125 * 16), 17, 0, 360, 0, -1, cv2.LINE_AA, 4)
    d = a.astype(np.float32) / 255
    rgb = np.dstack([255 - a] * 3)
    shapes, st, _ = trace.trace(rgb, d, 0.5, 35, trace.TraceOptions())
    for c in shapes[0].contours:
        z = np.array([p for g in c.segs for p in g])
        ends = np.array([g[0] for g in c.segs])
        for v, e in ((z.real, ends.real), (z.imag, ends.imag)):
            assert abs(v.min() - e.min()) < 0.05 and abs(v.max() - e.max()) < 0.05     # no curve bulges past its anchors
        level = sum(min(abs((g[1] - g[0]).real), abs((g[1] - g[0]).imag)) < 1e-6 for g in c.segs)
        assert level == 4 and len(c.segs) <= 8
    assert st["p99"] < 0.04


def test_tidy_anchors_never_change_the_area():
    """Small closed marks (a hamza, a comma, dots) begin anywhere; the outline must go round once."""
    rng = np.random.default_rng(4)
    for k in range(40):
        a = np.zeros((120, 120), np.uint8)
        t = np.linspace(0, 2 * np.pi, 60, endpoint=False) + rng.uniform(0, 6)
        r = 30 + 9 * np.sin(2 * t + rng.uniform(0, 6)) + 5 * np.sin(3 * t + rng.uniform(0, 6))
        pts = np.stack([60 + r * np.cos(t), 60 + r * np.sin(t)], 1)
        cv2.fillPoly(a, [np.int32(pts * 16)], 255, cv2.LINE_AA, 4)
        d = a.astype(np.float32) / 255
        new, _, plain = trace.trace(np.dstack([255 - a] * 3), d, 0.5, 18, trace.TraceOptions())
        for x, y in zip(new, plain):
            A, B = (abs(sum(trace._area([g if len(g) == 4 else (g[0], *g, g[1]) for g in c.segs]) for c in s.contours)) for s in (x, y))
            assert abs(A - B) < 0.03 * B and abs(A - d.sum()) < 0.05 * B


@pytest.mark.parametrize("shape", [(1, 7, 3), (301, 503, 4), (1999, 2501, 3)])
def test_written_tiff_reads_back_the_same(shape):
    import tifffile
    from app.core.export import tiff_file
    img = np.random.default_rng(3).integers(0, 255, shape, np.uint8)
    b = tiff_file(img, 300.5)
    with tifffile.TiffFile(io.BytesIO(b)) as t:
        assert (t.asarray() == img).all() and t.pages[0].tags[282].value == (300500, 1000) and t.pages[0].tags[296].value == 2
    im = Image.open(io.BytesIO(b))
    assert (np.asarray(im) == img).all() and im.mode == ("RGBA" if shape[2] == 4 else "RGB") and abs(im.info["dpi"][0] - 300.5) < 0.01


@pytest.mark.parametrize("kw", [dict(), dict(predictor=True), dict(tile=(64, 48), predictor=True), dict(byteorder=">", predictor=True), dict(planarconfig="separate", predictor=True)])
@pytest.mark.parametrize("kind", ["u1", "u2"])
def test_deflate_tiff_is_unpacked_without_change(kw, kind):
    import tifffile
    from app.core.tiffread import plain
    a = np.random.default_rng(5).integers(0, np.iinfo(kind).max, (3, 131, 170) if "planarconfig" in kw else (131, 170, 3), kind)
    b = io.BytesIO(); tifffile.imwrite(b, a, photometric="rgb", compression="adobe_deflate", resolution=(300, 300), resolutionunit="INCH", **kw)
    with tifffile.TiffFile(io.BytesIO(plain(b.getvalue()))) as t:
        assert t.pages[0].compression == 1 and (t.asarray() == a).all() and t.pages[0].tags[282].value == (300, 1)


@pytest.mark.parametrize("mode", ["RGB", "L"])
def test_jpeg_tiff_is_unpacked_and_other_kinds_are_left_alone(mode):
    from app.core.tiffread import plain
    y, x = np.mgrid[0:330, 0:410]
    im = Image.fromarray(np.dstack([x % 256, y % 256, (x + y) // 3 % 256]).astype(np.uint8)).convert(mode)
    for how in ("jpeg", "tiff_adobe_deflate", "tiff_lzw", "raw"):
        b = io.BytesIO(); im.save(b, "TIFF", compression=how, dpi=(200, 200), save_all=True, append_images=[im])
        new = plain(b.getvalue()); assert (new == b.getvalue()) == (how in ("tiff_lzw", "raw"))
        one, two = Image.open(io.BytesIO(b.getvalue())), Image.open(io.BytesIO(new))
        for i in range(2):
            one.seek(i); two.seek(i)
            assert two.info["dpi"][0] == 200 and np.abs(np.asarray(one.convert("RGB")).astype(int) - np.asarray(two.convert("RGB"))).max() <= 2
    with pytest.raises(ValueError):
        plain(b"II*\0" + b"\x10\0\0\0" + b"\xff" * 30)
