import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("KHAT_DATA", tempfile.mkdtemp(prefix="khat-test-"))
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import pytest  # noqa: E402

TEXT1 = "على نبيه محمد الذى استنقذنا به"
SAMPLES = ROOT / "samples"


@pytest.fixture(scope="session")
def service(tmp_path_factory):
    """(projects, id, work) of a real manuscript line, traced and analysed with its text."""
    from app.service import Projects
    P = Projects(tmp_path_factory.mktemp("p"))
    pid = P.create((SAMPLES / "naskh-manuscript-line.png").read_bytes(), "line.png")["id"]
    P.analyse(pid, dict(width_in=40, target_width_in=50, text=TEXT1))
    return P, pid, P.get(pid)


@pytest.fixture(scope="session")
def line(service):
    return service[2]


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)
