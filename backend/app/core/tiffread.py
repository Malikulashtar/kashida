"""Unpacks TIFF files before the image library sees them.

Inside a browser the image library cannot read two common ways of packing a TIFF, deflate and
JPEG. `plain` unpacks those and returns the same file without compression; any other TIFF comes
back unchanged. Nothing in the picture is altered."""
from __future__ import annotations

import io
import struct
import zlib

import numpy as np
from PIL import Image

SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}
BROKEN = ValueError("This TIFF file is damaged or incomplete.")


def _numbers(e, kind, raw):
    f = {1: "B", 3: "H", 4: "I"}.get(kind)
    return list(struct.unpack(f"{e}{len(raw) // SIZE[kind]}{f}", raw)) if f else []


def _read(data):
    e = "<" if data[:2] == b"II" else ">"
    at, out = struct.unpack_from(e + "I", data, 4)[0], []
    while at and len(out) < 2000:
        n = struct.unpack_from(e + "H", data, at)[0]
        tags = {}
        for i in range(n):
            tag, kind, count, _ = struct.unpack_from(e + "HHII", data, at + 2 + 12 * i)
            size = SIZE.get(kind, 0) * count
            if not size:
                continue
            p = at + 10 + 12 * i
            p = p if size <= 4 else struct.unpack_from(e + "I", data, p)[0]
            if p + size > len(data):
                raise BROKEN
            tags[tag] = (kind, data[p:p + size])
        out.append(tags)
        at = struct.unpack_from(e + "I", data, at + 2 + 12 * n)[0]
    return e, out


def _unpack(e, tags, data):
    get = lambda t, d: (_numbers(e, *tags[t]) or d) if t in tags else d
    how, tiled = get(259, [1])[0], 324 in tags
    where, sizes = get(324 if tiled else 273, []), get(325 if tiled else 279, [])
    if not where or len(where) != len(sizes):
        raise BROKEN
    spp, bits, planes = get(277, [1])[0], get(258, [1])[0], get(284, [1])[0]
    width = get(322, [0])[0] if tiled else get(256, [0])[0]
    if how not in (1, 7, 8, 32946):
        return tags, None, (0, 0)
    parts = []
    for p, s in zip(where, sizes):
        b = data[p:p + s]
        if how in (8, 32946):
            b = zlib.decompressobj().decompress(b)
            pred = get(317, [1])[0]
            if pred == 2:
                n = spp if planes == 1 else 1
                t = np.dtype({8: "u1", 16: "u2", 32: "u4"}.get(bits) or "V1").newbyteorder(e)
                if t.kind != "u":
                    raise ValueError("This kind of TIFF cannot be read here. Save it again as PNG, or as TIFF with LZW compression.")
                a = np.frombuffer(b, t)
                a = a[:len(a) // (width * n) * width * n].reshape(-1, width, n)
                b = np.cumsum(a, axis=1, dtype=t.newbyteorder("=")).astype(t).tobytes()
            elif pred != 1:
                raise ValueError("This kind of TIFF cannot be read here. Save it again as PNG, or as TIFF with LZW compression.")
        elif how == 7:
            if 347 in tags:
                b = tags[347][1][:-2] + b[2:]
            if get(262, [6])[0] == 2 and spp == 3:             # stored as red, green, blue: say so in the JPEG itself
                b = b[:2] + b"\xff\xee\x00\x0eAdobe\x00\x64\x00\x00\x00\x00\x00" + b[2:]
            im = Image.open(io.BytesIO(b))
            b = (im.convert("RGB") if spp == 3 else im).tobytes()
        parts.append(b)
    new = {t: v for t, v in tags.items() if t not in (330, 347, 317, 34665, 34853, 530, 531, 532)}
    if how == 7 and spp == 3:
        new[262] = (3, struct.pack(e + "H", 2))
    new[259] = (3, struct.pack(e + "H", 1))
    return new, parts, (324, 325) if tiled else (273, 279)


def plain(data: bytes) -> bytes:
    if data[:4] not in (b"II*\0", b"MM\0*"):
        return data
    try:
        e, pages = _read(data)
        kinds = {(_numbers(e, *t[259]) or [1])[0] for t in pages if 259 in t}
        if kinds <= {1, 2, 3, 4, 5, 32773}:
            return data
        if not kinds <= {1, 2, 3, 4, 5, 32773, 7, 8, 32946}:
            raise ValueError("This kind of TIFF cannot be read here. Save it again as PNG, or as TIFF with LZW compression.")
        out, last = io.BytesIO(), 4
        out.write(data[:4] + b"\0" * 4)
        for tags in pages:
            tags, parts, (a, b) = _unpack(e, tags, data)
            if parts is None:
                raise ValueError("The pages of this TIFF are packed in different ways. Save the page you need on its own.")
            at = []
            for p in parts:
                at.append(out.tell()); out.write(p + b"\0" * (len(p) % 2))
            tags[a] = (4, struct.pack(f"{e}{len(at)}I", *at))
            tags[b] = (4, struct.pack(f"{e}{len(at)}I", *map(len, parts)))
            rows = b""
            for t in sorted(tags):
                kind, raw = tags[t]
                if len(raw) > 4:
                    p = out.tell(); out.write(raw + b"\0" * (len(raw) % 2)); field = struct.pack(e + "I", p)
                else:
                    field = raw.ljust(4, b"\0")
                rows += struct.pack(e + "HHI", t, kind, len(raw) // SIZE[kind]) + field
            p = out.tell()
            out.write(struct.pack(e + "H", len(tags)) + rows + b"\0" * 4)
            out.seek(last); out.write(struct.pack(e + "I", p)); last = p + 2 + len(rows); out.seek(0, 2)
        return out.getvalue()
    except (struct.error, zlib.error, KeyError, OSError):
        raise BROKEN from None
