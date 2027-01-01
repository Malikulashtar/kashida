"""HTTP API."""
from __future__ import annotations

import os
from typing import Literal
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from .core import planner, rules
from .core.export import MIME
from .core.recogniser import available
from .service import Projects

MAX_UPLOAD = int(os.environ.get("KHAT_MAX_UPLOAD_MB", 300)) * 1024 * 1024
app = FastAPI(title="Khat al-Naskh expansion", version="1.0")
app.add_middleware(GZipMiddleware, minimum_size=2000)
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("KHAT_ORIGINS", "http://localhost:3000").split(","),
                   allow_methods=["*"], allow_headers=["*"], expose_headers=["Content-Disposition"])
P = Projects()


@app.exception_handler(ValueError)
async def _value(_: Request, e: ValueError):
    return JSONResponse({"detail": str(e)}, 422)


@app.exception_handler(KeyError)
async def _key(_: Request, e: KeyError):
    return JSONResponse({"detail": "This project was not found."}, 404)


class Pre(BaseModel):
    background_removal: bool = True
    contrast: float = Field(1.0, ge=0.3, le=3)
    threshold: float | None = Field(None, ge=0.05, le=0.95)
    denoise: float = Field(0.35, ge=0, le=3)
    isolate_strokes: bool = True


class Tracing(BaseModel):
    smooth: float = Field(0.35, ge=0, le=1)
    close_gaps: bool = True
    pure_black: bool = True
    extrema: bool = True


class Spot(BaseModel):
    x: float
    y: float


class Place(Spot):
    piece: str | None = Field(None, max_length=60)


class Click(BaseModel):
    options: list[Place] = Field(max_length=300)


class Settings(BaseModel):
    width_in: float = Field(gt=0, le=2000)
    target_width_in: float = Field(gt=0, le=2000)
    page: int = Field(0, ge=0, le=5000)
    area: tuple[float, float, float, float] | None = None       # x0, y0, x1, y1 as fractions of the page
    rotate: float = Field(0, ge=-45, le=45)
    preprocess: Pre = Pre()
    trace: Tracing = Tracing()
    lines: int = Field(0, ge=0, le=60)
    text: str = Field("", max_length=20000)
    manual: list[Spot] = Field([], max_length=500)
    gap_kinds: dict[str, Literal["word", "inner"]] = {}


class State(BaseModel):
    sites: dict[str, float] = {}
    gaps: dict[str, float] = {}
    marks: dict[str, float] = {}
    sag: dict[str, float] = {}


class Out(BaseModel):
    state: State
    target_width_in: float = Field(gt=0, le=2000)
    target_height_in: float | None = Field(None, gt=0, le=2000)
    format: Literal["svg", "pdf", "png", "tiff"] = "png"
    dpi: float | None = Field(None, ge=36, le=2400)
    background: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    plan: str = ""


@app.get("/api/health")
def health():
    return dict(ok=True, recogniser=available(), styles={k: dict(label=s.label, note=s.note) for k, s in planner.STYLES.items()})


@app.get("/api/rules")
def get_rules():
    return rules.load()


@app.post("/api/projects")
async def upload(file: UploadFile):
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, f"The file is larger than {MAX_UPLOAD >> 20} MB.")
    if not data:
        raise HTTPException(422, "The file is empty.")
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(P.create, data, file.filename or "artwork")


@app.get("/api/projects/{pid}")
def project(pid: str):
    return dict(meta=P.meta(pid), settings=P.settings(pid))


@app.get("/api/projects/{pid}/original")
def original(pid: str):
    data, m = P.original(pid)
    return Response(data, media_type="application/octet-stream",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(m['name'])}"})


@app.get("/api/projects/{pid}/preview.png")
def preview(pid: str, page: int = 0, area: str = "", rotate: float = 0):
    try:
        a = tuple(float(v) for v in area.split(",")) if area else None
        if a and len(a) != 4: raise ValueError
    except ValueError:
        raise HTTPException(422, "area must be four numbers.") from None
    return Response(P.preview(pid, page, a, rotate), media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@app.post("/api/projects/{pid}/analyse")
def analyse(pid: str, s: Settings):
    P.dir(pid)
    return P.analyse(pid, s.model_dump())


@app.post("/api/projects/{pid}/plan")
def plan(pid: str, target_width_in: float):
    m = P.get(pid).an.model
    need = max(0.0, target_width_in - m["width"] / m["ppi"]) * m["ppi"]
    return [planner.plan(m, need, k) for k in planner.STYLES]


@app.post("/api/projects/{pid}/spot")
def spot(pid: str, c: Click):
    return P.spot(pid, [o.model_dump() for o in c.options])


@app.post("/api/projects/{pid}/verify")
def verify(pid: str, o: Out):
    return P.verify(pid, o.state.model_dump(), o.target_width_in)


@app.post("/api/projects/{pid}/export")
def export(pid: str, o: Out):
    bg = tuple(int(o.background[i:i + 2], 16) for i in (1, 3, 5)) if o.background else None
    st = o.state.model_dump()
    data, info = P.output(pid, st, o.target_width_in, o.target_height_in, o.format, o.dpi, bg)
    P.feedback(pid, st, o.plan)
    stem = P.meta(pid)["name"].rsplit(".", 1)[0]
    name = f"{stem} {info['width_in']:.4g}x{info['height_in']:.4g}in.{'tif' if o.format == 'tiff' else o.format}"
    return Response(data, media_type=MIME[o.format], headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})
