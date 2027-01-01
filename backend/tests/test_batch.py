"""Pages with many lines, and artworks that are finished from their packed outlines."""
import json

import cv2
import numpy as np
import pytest

from app.core import packed, vector
from app.core.lines import find_lines
from app.service import clean_state
from conftest import SAMPLES


@pytest.fixture(scope="module")
def projects(service):
    return service[0]


def line_png():
    im = cv2.imread(str(SAMPLES / "naskh-manuscript-line.png"))
    return im


def sheet(turn=0.0, border=False, gap=0.55):
    """The sample line four times on one page, every second one further left."""
    a = line_png(); h, w = a.shape[:2]; step = int(h * (1 + gap))
    page = np.full((step * 4 + h, int(w * 1.35), 3), np.median(a.reshape(-1, 3), 0).astype(np.uint8), np.uint8)
    at = []
    for i in range(4):
        y, x = int(h * .4) + i * step, int(w * (.28 if i % 2 == 0 else .05))
        page[y:y + h, x:x + w] = np.minimum(page[y:y + h, x:x + w], a); at.append((x, y, x + w, y + h))
    if turn:
        M = cv2.getRotationMatrix2D((page.shape[1] / 2, page.shape[0] / 2), turn, 1)
        page = cv2.warpAffine(page, M, page.shape[1::-1], borderValue=[int(v) for v in page[2, 2]])
    if border:
        page[:, :int(w * .03)] = 20; page[-int(h * .2):] = 25
    return page, at


def png(im):
    return cv2.imencode(".png", im)[1].tobytes()


@pytest.mark.parametrize("turn,border", [(0, False), (1.5, False), (-2, True)])
def test_every_line_of_a_page_is_found_once_and_whole(projects, turn, border):
    page, at = sheet(turn, border)
    m = projects.create(png(page), "page.png"); got = projects.lines(m["id"])
    assert len(got) == 4
    H, W = page.shape[:2]
    for g, (x0, y0, x1, y1) in zip(got, at):
        a = g["area"]
        assert all(0 <= v <= 1 for v in a) and a[0] < a[2] and a[1] < a[3]
        assert abs(a[0] * W - x0) < .06 * W and abs(a[2] * W - x1) < .06 * W                     # from its first letter to its last
        assert y0 - .2 * (y1 - y0) < (a[1] + a[3]) / 2 * H < y1 + .2 * (y1 - y0)


def test_an_empty_page_has_no_lines():
    assert find_lines(np.zeros((600, 800), np.float32), .5) == []


def test_strokes_of_other_lines_are_left_out_and_nothing_else(projects):
    page, _ = sheet()
    m = projects.create(png(page), "marks.png"); a = projects.lines(m["id"])[1]["area"]
    read = lambda others: projects.analyse(m["id"], dict(page=0, area=a, others=others, width_in=10, target_width_in=12))["model"]
    def ink():
        model = projects.get(m["id"]).an.model
        rgba = vector.rasterise(projects.get(m["id"]).vec.stitched(clean_state(model, {}), model["width"]), model["width"], (255, 255, 255))
        return rgba[..., 0] < 128
    before = read([]); ink0 = ink()
    k = max(before["marks"], key=lambda k: k["w"] * k["h"])                       # one mark, as if it belonged to the next line
    fx, fy = (a[2] - a[0]) / before["width"], (a[3] - a[1]) / before["height"]
    box = [a[0] + k["x"] * fx, a[1] + k["y"] * fy, a[0] + (k["x"] + k["w"]) * fx, a[1] + (k["y"] + k["h"]) * fy]
    after = read([box])
    ink1 = ink(); size = ink0.shape[::-1]                                         # the frame follows the ink, by a point or two
    shift = lambda d: cv2.warpAffine(ink1.astype(np.uint8), np.float32([[1, 0, d], [0, 1, 0]]), size) > 0
    ink1 = min((shift(d) for d in range(-4, 5)), key=lambda q: (q != ink0).sum())
    gone = cv2.erode((ink0 & ~ink1).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    come = cv2.erode((ink1 & ~ink0).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    x, y, w, h = (int(k[q]) for q in "xywh")
    assert gone[y:y + h, x:x + w].sum() > 200 and not come.any()
    gone[max(0, y - 3):y + h + 3, max(0, x - 3):x + w + 3] = False
    assert len(after["marks"]) == len(before["marks"]) - 1 and not gone.any()     # the rest of the ink is where it was
    off = [box[0] + .2 * (box[2] - box[0]), box[1] - 2 * (box[3] - box[1]), box[2], box[1] - (box[3] - box[1])]
    assert len(read([off])["marks"]) == len(before["marks"])                      # a box that fits no stroke takes nothing


@pytest.fixture(scope="module")
def read(projects):
    m = projects.create((SAMPLES / "naskh-manuscript-line.png").read_bytes(), "line.png")
    a = projects.analyse(m["id"], dict(width_in=40, target_width_in=50))
    return projects.get(m["id"]), json.loads(json.dumps(a["model"])), a["plans"][1]["state"]


def test_packed_outlines_give_the_same_file_to_the_last_digit(read):
    w, model, state = read
    data = packed.pack(w.vec); v = packed.unpack(data, model)
    st, px = clean_state(model, state), 50 * model["ppi"]
    assert vector.write_svg(w.vec.stitched(st, px), 50, 5) == vector.write_svg(v.stitched(st, px), 50, 5)
    assert len(data) < 200_000 and v.parts() == w.vec.parts()


def test_damaged_outlines_are_refused(read):
    w, model, _ = read
    data = packed.pack(w.vec)
    for bad in (b"", b"KSH1", data[:-20], data[:200] + bytes([data[200] ^ 255]) + data[201:], b"PK" + data):
        with pytest.raises(ValueError, match="damaged"):
            packed.unpack(bad, model)
    with pytest.raises(ValueError, match="damaged"):
        packed.unpack(data, {**model, "sites": []})
