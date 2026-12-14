import os
import tempfile
from pathlib import Path

import pytest

_tmp = Path(tempfile.mkdtemp(prefix="vd-test-"))
os.environ["VD_DB_URL"] = f"sqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ["VD_AUTO_CREATE"] = "1"
os.environ["VD_SEED_DEMO"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def demo(client):
    projects = client.get("/api/v1/projects").json()
    project = projects[0]
    planning = client.get(f"/api/v1/projects/{project['id']}/planning").json()
    return {"project": project, "planning": planning}