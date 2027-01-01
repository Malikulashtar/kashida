"""Gathers what the engine needs inside the page: this project's own code, the letter model and
two small Python libraries. Writes .parts/. Usage: python pack.py <site-packages with svgelements, defusedxml>"""
import gzip
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).parent
V, OUT, B = HERE / "vendor", HERE / ".parts", HERE.parent / "backend"
sys.path.insert(0, str(HERE / "engine"))
from split_model import split                                               # noqa: E402


def main(site: Path):
    shutil.rmtree(OUT, ignore_errors=True); OUT.mkdir()
    split(B / "app/core/data/joins.onnx", OUT / "model")
    with zipfile.ZipFile(OUT / "app.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted((B / "app").rglob("*")):
            if f.suffix in (".py", ".json") and f.name != "main.py": z.write(f, f.relative_to(B))
        for f in (OUT / "model").iterdir(): z.write(f, f"app/core/data/{f.name}")
        z.write(HERE / "engine/bridge.py", "bridge.py")
        for lib in ("svgelements", "defusedxml"):
            for f in sorted((site / lib).glob("*.py")): z.write(f, f"{lib}/{f.name}")
    lock = json.loads((V / "pyodide-lock.json").read_text())
    keep = {k: lock["packages"][k] for k in ("numpy", "opencv-python", "pillow")}
    for k, p in keep.items():                                                # tests and face-detection data are not needed
        name = p["file_name"]
        with zipfile.ZipFile(V / name) as a, zipfile.ZipFile(OUT / name, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for i in a.infolist():
                if "/data/haar" in i.filename or "/tests/" in i.filename or i.filename.endswith((".pyi", ".h", ".a")): continue
                z.writestr(i, a.read(i), zipfile.ZIP_DEFLATED, 9)
        p["sha256"] = hashlib.sha256((OUT / name).read_bytes()).hexdigest()
    lock["packages"] = keep
    (OUT / "pyodide-lock.json").write_text(json.dumps(lock))
    for n in ("pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip"): shutil.copy(V / n, OUT / n)
    for n in ("pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "pyodide-lock.json"):
        (OUT / (n + ".gz")).write_bytes(gzip.compress((OUT / n).read_bytes(), 9)); (OUT / n).unlink()
    shutil.rmtree(OUT / "model")
    print("engine parts:", round(sum(f.stat().st_size for f in OUT.iterdir()) / 1e6, 1), "MB")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
