import json
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from canarylens.api import create_app

EXAMPLES = Path(__file__).resolve().parents[1] / "canarylens" / "examples"


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(str(tmp_path / "t.db"), cors=[])) as c:
        yield c


def test_reference(client):
    assert client.get("/health").json()["scenarios"] == 5
    assert len(client.get("/api/v1/scenarios").json()) == 5
    names = client.get("/api/v1/examples").json()
    assert "checkout-v2-regression" in names
    assert client.get("/api/v1/examples/checkout-v2-regression").json()["metrics"]
    assert client.get("/api/v1/examples/..%2Fapi").status_code == 404
    assert client.get("/api/v1/examples/nope").status_code == 404


def test_simulate_history_exports(client):
    r = client.post("/api/v1/simulate", json={"scenario": "error-spike-under-load"})
    assert r.status_code == 200 and r.headers["x-frame-options"] == "DENY"
    body = r.json()
    assert body["result"]["decision"] == "ROLLBACK" and body["id"] == 1
    doc = json.loads((EXAMPLES / "checkout-v2-healthy.json").read_text())
    j = client.post("/api/v1/judge", json={"name": "checkout", "metrics": doc["metrics"]})
    assert j.json()["result"]["decision"] == "PROMOTE" and j.json()["id"] == 2
    client.post("/api/v1/simulate", json={"scenario": "healthy-release", "save": False})
    page = client.get("/api/v1/runs?limit=1").json()
    assert page["total"] == 2 and page["items"][0]["kind"] == "judgement"
    assert client.get("/api/v1/runs/1").json()["result"]["stopped_at_weight"] == 25
    assert "Blast radius" in client.get("/api/v1/runs/1/markdown").text
    assert "CanaryLens · checkout" in client.get("/api/v1/runs/2/markdown").text
    for rid in (1, 2):
        docs = list(yaml.safe_load_all(client.get(f"/api/v1/runs/{rid}/argo?service=checkout").text))
        assert docs[0]["kind"] == "Rollout" and docs[1]["kind"] == "AnalysisTemplate"
    assert client.get("/api/v1/runs/1/argo?service=BAD_name").status_code == 422
    assert client.get("/api/v1/runs/99").status_code == 404
    st = client.get("/api/v1/stats").json()
    assert st["runs"] == 2 and st["rollback"] == 1 and st["promote"] == 1
    assert st["degraded_requests_avoided_simulated"] > 0


def test_validation(client):
    assert client.post("/api/v1/simulate", json={"scenario": "nope"}).status_code == 422
    assert client.post("/api/v1/simulate", json={"scenario": "healthy-release", "steps": [60, 10]}).status_code == 200
    assert client.post("/api/v1/simulate", json={"scenario": "healthy-release", "window_min": 99}).status_code == 422
    bad = client.post("/api/v1/judge", json={"metrics": [{"name": "x", "baseline": [1, 2], "canary": [1, 2]}]})
    assert bad.status_code == 422 and "at least 5" in bad.json()["detail"]
    assert client.post("/api/v1/judge", json={"metrics": []}).status_code == 422
    big = client.post("/api/v1/judge", content=b"x" * 6_000_000, headers={"content-type": "application/json"})
    assert big.status_code == 413
