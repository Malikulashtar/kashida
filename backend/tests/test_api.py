import io
import re

import numpy as np
import pypdfium2 as pdfium
import pytest
import tifffile
from PIL import Image

from conftest import SAMPLES, TEXT1


def start(client, name, width=40, target=44, **kw):
    data = (SAMPLES / name).read_bytes()
    r = client.post("/api/projects", files={"file": (name, data)})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    a = client.post(f"/api/projects/{pid}/analyse", json=dict(width_in=width, target_width_in=target, text=TEXT1, **kw))
    assert a.status_code == 200, a.text
    return pid, a.json(), data


def export(client, pid, a, fmt, **kw):
    r = client.post(f"/api/projects/{pid}/export", json=dict(state=a["plans"][2]["state"], target_width_in=44, format=fmt, plan="extended", **kw))
    assert r.status_code == 200, r.text
    return r.content


@pytest.mark.parametrize("name", ["naskh-manuscript-line.png", "naskh-outline.svg"])
def test_physical_size_in_every_format(client, name):
    pid, a, data = start(client, name)
    h = a["model"]["height_in"]
    dpi = dict(dpi=72)
    im = Image.open(io.BytesIO(export(client, pid, a, "png", **dpi)))
    assert im.mode == "RGBA" and im.info["dpi"][0] == pytest.approx(72, abs=.1) and im.width == 44 * 72
    with tifffile.TiffFile(io.BytesIO(export(client, pid, a, "tiff", **dpi))) as t:
        n, d = t.pages[0].tags["XResolution"].value
        assert t.pages[0].imagewidth / (n / d) == pytest.approx(44, abs=1e-6) and t.pages[0].samplesperpixel == 4
    pdf = pdfium.PdfDocument(export(client, pid, a, "pdf"))
    assert pdf[0].get_size() == pytest.approx((44 * 72, h * 72), abs=0.01)
    svg = export(client, pid, a, "svg").decode()
    assert float(re.search(r'width="([\d.]+)in"', svg)[1]) == 44
    assert "<image" not in svg and svg.count("<path") > 5             # vector whatever came in
    # the stored upload is byte-for-byte the original
    assert client.get(f"/api/projects/{pid}/original").content == data


@pytest.mark.parametrize("name", ["naskh-manuscript-line.png", "naskh-outline.svg"])
def test_never_wider_than_needed(client, name):
    """The needed width falls between two pixels. The work still comes out exactly as wide, for every version."""
    from app.core import planner
    from app.main import P
    pid, a, _ = start(client, name); w = P.get(pid); m = w.an.model; wide = m["width"] / m["ppi"]; full = 0
    for width in np.linspace(1.05, 1.3, 41) * wide:
        px = width * m["ppi"]
        for key in planner.STYLES:
            plan = planner.plan(m, px - m["width"], key)
            assert plan["added"] <= px - m["width"] + 1e-6
            full += plan["added"] > px - m["width"] - 1
    assert full > 20                                                  # and the space is used, to the last whole pixel
    for width in (1.11 * wide, 1.2034 * wide):
        plan = planner.plan(m, width * m["ppi"] - m["width"], "extended")
        assert w.vec.stitched(plan["state"], width * m["ppi"]).width * w.vec.k == pytest.approx(width * m["ppi"], abs=1e-6)


def test_vector_nodes_are_only_moved(client):
    from app.main import P
    pid, a, _ = start(client, "naskh-outline.svg")
    w = P.get(pid)
    done = w.vec.stitched(a["plans"][2]["state"], None)
    def shapes_of(doc):                       # translation-invariant signature of each Bezier segment
        return {tuple(np.round([(z - g[0]).real for z in g[1:]] + [(z - g[0]).imag for z in g[1:]], 5)) for s in doc.shapes for c in s.contours for g in c.segs}
    before, after = shapes_of(w.doc), shapes_of(done)
    kashidas = sum(v > 0 for v in a["plans"][2]["state"]["sites"].values())
    static = w.vec.stitched(dict(sites={}, gaps={}), None)
    # what is gone belongs to the opened connections and to nothing else
    opened = [k for k, v in a["plans"][2]["state"]["sites"].items() if v > 0]
    conn = {k for s, cts in w.vec.items for _, ps in cts for p in ps if p.site in opened for k in shapes_of(type(done)(1, 1, [type(s)([type(s.contours[0])(p.segs, False)])]))}
    lost = shapes_of(static) - after
    assert kashidas > 0 and lost and lost <= conn
    # merely cutting the artwork at its connections may only divide the segments that cross a cut
    assert len(before - shapes_of(static)) <= 4 * len(a["model"]["sites"]) + 20


def test_bad_uploads(client):
    assert client.post("/api/projects", files={"file": ("a.txt", b"hello")}).status_code == 422
    assert client.post("/api/projects", files={"file": ("a.png", b"\x89PNG\r\n\x1a\nbroken")}).status_code == 422
    bomb = b'<?xml version="1.0"?><!DOCTYPE s [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]><svg xmlns="http://www.w3.org/2000/svg">&b;</svg>'
    assert client.post("/api/projects", files={"file": ("a.svg", bomb)}).status_code == 422
    b = io.BytesIO(); Image.new("RGB", (400, 100), "white").save(b, "PNG")
    pid = client.post("/api/projects", files={"file": ("blank.png", b.getvalue())}).json()["id"]
    r = client.post(f"/api/projects/{pid}/analyse", json=dict(width_in=4, target_width_in=5))
    assert r.status_code == 422 and "detail" in r.json()
    assert client.get("/api/projects/..%2f..%2fetc").status_code == 404
    assert client.get("/api/projects/0123456789abcdef").status_code == 404


def test_unknown_or_absurd_edits_are_ignored(client):
    pid, a, _ = start(client, "naskh-manuscript-line.png")
    sid = a["model"]["sites"][0]["id"]
    r = client.post(f"/api/projects/{pid}/verify", json=dict(state=dict(sites={"nope": 50, sid: 1e12}), target_width_in=44))
    assert r.status_code == 200 and r.json()["percent"] == 100.0 and r.json()["width_in"] < 80


@pytest.mark.parametrize("fmt", ["JPEG", "TIFF", "PDF"])
def test_other_input_formats(client, fmt):
    im = Image.open(SAMPLES / "naskh-manuscript-line.png").convert("RGB")
    b = io.BytesIO(); im.save(b, fmt, **(dict(resolution=150) if fmt == "PDF" else dict(dpi=(150, 150), quality=95) if fmt == "JPEG" else dict(dpi=(150, 150))))
    m = client.post("/api/projects", files={"file": (f"x.{fmt.lower()}", b.getvalue())}).json()
    assert m["kind"] == "raster" and m["width_in"] == pytest.approx(im.width / 150, rel=.01)
    r = client.post(f"/api/projects/{m['id']}/analyse", json=dict(width_in=m["width_in"], target_width_in=m["width_in"] * 1.1))
    assert r.status_code == 200 and len(r.json()["model"]["sites"]) >= 8


def test_vector_pdf_round_trip(client):
    """A PDF exported from the SVG is read back as vector artwork with the same joins."""
    pid, a, _ = start(client, "naskh-outline.svg")
    pdf = client.post(f"/api/projects/{pid}/export", json=dict(state={}, target_width_in=40, format="pdf")).content
    m = client.post("/api/projects", files={"file": ("x.pdf", pdf)}).json()
    assert m["kind"] == "vector" and m["width_in"] == pytest.approx(40, abs=.01)
    b = client.post(f"/api/projects/{m['id']}/analyse", json=dict(width_in=40, target_width_in=44)).json()
    assert abs(len(b["model"]["sites"]) - len(a["model"]["sites"])) <= 3


def test_joins_to_avoid_are_never_opened_automatically(client):
    for name in ("naskh-manuscript-line.png", "naskh-manuscript-line-2.png", "naskh-outline.svg"):
        pid = client.post("/api/projects", files={"file": (name, (SAMPLES / name).read_bytes())}).json()["id"]
        a = client.post(f"/api/projects/{pid}/analyse", json=dict(width_in=40, target_width_in=60)).json()
        level = {s["id"]: s["level"] for s in a["model"]["sites"]}
        word = {g["id"]: g["kind"] == "word" for g in a["model"]["gaps"]}
        for p in a["plans"]:
            assert not [k for k, v in p["state"]["sites"].items() if v > 0 and level[k] == "forbidden"]
            assert all(word[k] for k, v in p["state"]["gaps"].items() if v > 0)     # only spaces between words


def test_pages_parts_and_straightening(client):
    """A document with several pages: choose a page, a part of it, and turn it level."""
    im = Image.open(SAMPLES / "naskh-manuscript-line.png").convert("RGB")
    W, H = im.width, im.height
    one = Image.new("RGB", (W + 200, 3 * H), "white")
    two = one.copy(); two.paste(im.rotate(-1.5, expand=False, fillcolor=im.getpixel((5, 5)), resample=Image.BICUBIC), (100, H))
    b = io.BytesIO(); one.save(b, "PDF", resolution=150, save_all=True, append_images=[two])
    m = client.post("/api/projects", files={"file": ("two.pdf", b.getvalue())}).json()
    assert len(m["pages"]) == 2
    url = f"/api/projects/{m['id']}"
    w, area = one.width / 150, (100 / one.width, 1 / 3, (100 + W) / one.width, 2 / 3)
    body = dict(width_in=w * (area[2] - area[0]), target_width_in=w * 1.2, page=1, area=area)
    assert client.post(url + "/analyse", json={**body, "page": 0}).status_code == 422                # an empty page
    pid0, level, _ = start(client, "naskh-manuscript-line.png")            # the same line before it was turned
    a = client.post(url + "/analyse", json=body).json()
    assert a["model"]["tilt"] - level["model"]["tilt"] == pytest.approx(1.5, abs=0.4)
    b2 = client.post(url + "/analyse", json={**body, "rotate": a["model"]["tilt"]}).json()
    assert abs(b2["model"]["tilt"]) < 0.6 and len(b2["model"]["sites"]) >= 8
    img = Image.open(io.BytesIO(client.get(url + "/preview.png", params=dict(page=1, area=",".join(map(str, area)), rotate=1.5)).content))
    assert img.width / img.height == pytest.approx(W / H, rel=0.02)
    assert client.get(url + "/preview.png", params=dict(area="1,2")).status_code == 422
    assert client.post(url + "/analyse", json={**body, "page": 7}).status_code == 422


def test_browser_gets_the_same_outlines_as_the_export(client):
    """The parts sent to the editor, put together again, are the exported artwork."""
    from app.main import P
    pid, a, _ = start(client, "naskh-manuscript-line.png")
    w = P.get(pid)
    n = sum(len(c["parts"]) for s in a["assets"]["shapes"] for c in s["contours"])
    zones = {p["site"] for s in a["assets"]["shapes"] for c in s["contours"] for p in c["parts"] if p.get("site")}
    assert zones == {s["id"] for s in a["model"]["sites"] if not s.get("locked")} and n > len(zones)
    static = w.vec.stitched({}, None)
    ends = {(round(z.real * w.vec.k, 1), round(z.imag * w.vec.k, 1)) for s in static.shapes for c in s.contours for g in c.segs for z in (g[0],)}
    miss = 0
    for s in a["assets"]["shapes"]:
        for c in s["contours"]:
            for p in c["parts"]:
                if (p.get("piece") or p.get("site")) and not any((round(p["x"] + i * .1, 1), round(p["y"] + j * .1, 1)) in ends for i in (-1, 0, 1) for j in (-1, 0, 1)):
                    miss += 1
    assert miss == 0


def test_box_leaves_out_the_next_line(client):
    """Tightly packed lines: tips of the neighbouring line inside the box are not taken along."""
    im = Image.open(SAMPLES / "naskh-manuscript-line.png").convert("RGB")
    W, H = im.size
    bg = im.getpixel((5, 5))
    page = Image.new("RGB", (W, int(H * 1.75)), bg)
    page.paste(im, (0, 0)); page.paste(im.crop((0, int(.2 * H), W, H)), (0, int(H * .95)))
    b = io.BytesIO(); page.save(b, "PNG")
    pid = client.post("/api/projects", files={"file": ("two.png", b.getvalue())}).json()["id"]
    url, h = f"/api/projects/{pid}/analyse", page.height
    alone = client.post(url, json=dict(width_in=20, target_width_in=25, area=(0, 0, 1, .93 * H / h))).json()
    more = client.post(url, json=dict(width_in=20, target_width_in=25, area=(0, 0, 1, 1.06 * H / h))).json()
    assert len(more["model"]["lines"]) == 1
    A, M = alone["model"], more["model"]
    assert abs(M["ink"]["y1"] / M["ppi"] - A["ink"]["y1"] / A["ppi"]) < 0.05          # nothing below the line itself
    assert len(M["marks"]) == pytest.approx(len(A["marks"]), abs=1) and abs(len(M["sites"]) - len(A["sites"])) <= 2
    assert not any("cuts through" in w for w in more["model"]["warnings"])
    cut = client.post(url, json=dict(width_in=20, target_width_in=25, area=(0, .3 * H / h, 1, .9 * H / h))).json()
    assert any("cuts through" in w for w in cut["model"]["warnings"])


def _ink(model, assets_client, pid):
    """Points on the writing itself, well inside the strokes, in model pixels."""
    rgba = np.asarray(Image.open(io.BytesIO(assets_client.get(f"/api/projects/{pid}/preview.png").content)).convert("L")).astype(float)
    ys, xs = np.nonzero(rgba < 90)
    return (xs + .5) * model["width"] / rgba.shape[1], (ys + .5) * model["height"] / rgba.shape[0]


def test_a_kashida_can_be_added_at_any_place(client):
    """Clicks all over the writing: nearly all open right there, the rest say why, and the letters stay as they were."""
    pid, a, _ = start(client, "naskh-manuscript-line.png", width=7, target=7)
    m, body = a["model"], dict(width_in=7, target_width_in=7, text=TEXT1)
    known, nib = {s["id"] for s in m["sites"]}, m["nib"]
    xs, ys = _ink(m, client, pid)
    opened, refused, now = 0, set(), known
    for i in np.random.default_rng(2).permutation(len(xs))[:24]:
        spot = client.post(f"/api/projects/{pid}/spot", json=dict(options=[dict(x=xs[i], y=ys[i])])).json()
        if spot is None:                                                      # paper texture, not ink
            continue
        if spot["site"]:
            assert spot["site"] in now; opened += 1; continue
        r = client.post(f"/api/projects/{pid}/analyse", json=dict(body, manual=[dict(x=spot["x"], y=spot["y"])])).json()
        p = r["model"]["placed"][0]
        new = {s["id"]: s for s in r["model"]["sites"]}
        now = set(new)
        assert known <= now                                              # what was found before is still there
        assert not [k for q in r["plans"] for k in q["state"]["sites"] if new[k]["extra"]]      # never used unasked
        if p["site"] is None:
            assert len(p["text"]) > 20; refused.add(p["text"]); continue
        opened += 1
        s = new[p["site"]]
        assert s["zone"]["left"] - 1.7 * nib < spot["x"] < s["zone"]["right"] + 1.7 * nib
        v = client.post(f"/api/projects/{pid}/verify", json=dict(state=dict(sites={s["id"]: 4 * nib}), target_width_in=7)).json()
        assert v["percent"] == 100
    assert opened >= 12 and refused


def test_a_click_beside_the_writing_means_nothing(client):
    pid, a, _ = start(client, "naskh-manuscript-line.png", width=7, target=7)
    assert client.post(f"/api/projects/{pid}/spot", json=dict(options=[dict(x=3, y=3)])).json() is None

