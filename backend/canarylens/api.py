"""CanaryLens HTTP API — powers the dashboard and keeps a local history of canary analyses.

Run:  uvicorn canarylens.api:app --port 8300
"""

import json
import os
import sqlite3
import time
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from . import __version__
from .argo import export as argo_export
from .judge import JudgeError, Policy, judge, spec_from_dict
from .render import judgement_markdown, simulation_markdown
from .simulator import DEFAULT_STEPS, SCENARIOS, simulate

EXAMPLES_DIR = Path(__file__).resolve().parent / "examples"
HISTORY_LIMIT = 300
MAX_BODY = 5_000_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    kind        TEXT NOT NULL CHECK (kind IN ('simulation', 'judgement')),
    name        TEXT NOT NULL,
    decision    TEXT NOT NULL CHECK (decision IN ('PROMOTE', 'HOLD', 'ROLLBACK')),
    score       REAL,
    reached     INTEGER,
    metrics     INTEGER NOT NULL,
    result      TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_runs_created ON runs(created_at);
"""


class PolicyIn(BaseModel):
    alpha: float = Field(default=0.05, gt=0, lt=0.5)
    pass_score: float = Field(default=85, ge=0, le=100)
    marginal_score: float = Field(default=60, ge=0, le=100)


class SimulateRequest(BaseModel):
    scenario: str
    seed: int = Field(default=42, ge=0, le=1_000_000)
    steps: list[int] = Field(default_factory=lambda: list(DEFAULT_STEPS), min_length=1, max_length=10)
    window_min: int = Field(default=5, ge=1, le=30)
    policy: PolicyIn = Field(default_factory=PolicyIn)
    save: bool = True


class JudgeRequest(BaseModel):
    name: str = Field(default="manual analysis", min_length=1, max_length=120)
    metrics: list[dict[str, Any]] = Field(min_length=1, max_length=30)
    policy: PolicyIn = Field(default_factory=PolicyIn)
    save: bool = True


def create_app(db_path: str | None = None, cors: list[str] | None = None) -> FastAPI:
    db_path = db_path or os.getenv("CANARYLENS_DB_PATH", "canarylens.db")
    cors = (
        cors
        if cors is not None
        else [o for o in os.getenv("CANARYLENS_CORS_ORIGINS", "http://localhost:5176").split(",") if o]
    )

    def connect() -> sqlite3.Connection:
        conn = sqlite3.connect(db_path, check_same_thread=False, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        conn = connect()
        conn.executescript(SCHEMA)
        conn.commit()
        conn.close()
        yield

    app = FastAPI(
        title="CanaryLens",
        version=__version__,
        lifespan=lifespan,
        description="Statistical canary analysis and progressive-delivery gate.",
    )
    app.add_middleware(
        CORSMiddleware, allow_origins=cors, allow_methods=["GET", "POST"], allow_headers=["Content-Type"]
    )

    @app.middleware("http")
    async def guard(request: Request, call_next):
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > MAX_BODY:
            return JSONResponse({"detail": "request is too large"}, status_code=413)
        started = time.perf_counter()
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Server-Timing"] = f"app;dur={(time.perf_counter() - started) * 1000:.1f}"
        return response

    def get_db() -> Iterator[sqlite3.Connection]:
        conn = connect()
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    Db = Annotated[sqlite3.Connection, Depends(get_db)]

    def save(conn: sqlite3.Connection, kind: str, name: str, result: dict) -> int:
        if kind == "simulation":
            last = result["timeline"][-1]["analyses"][-1]
            score, reached, metrics = last["score"], result["reached_weight"], len(result["metrics"])
        else:
            score, reached, metrics = result["score"], None, len(result["metrics"])
        cur = conn.execute(
            "INSERT INTO runs(kind, name, decision, score, reached, metrics, result, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (
                kind,
                name,
                result["decision"],
                score,
                reached,
                metrics,
                json.dumps(result),
                datetime.now(UTC).isoformat(timespec="seconds"),
            ),
        )
        run_id = cur.lastrowid
        conn.execute("DELETE FROM runs WHERE id <= ?", (run_id - HISTORY_LIMIT,))
        return run_id

    def row(conn: sqlite3.Connection, run_id: int) -> sqlite3.Row:
        r = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if r is None:
            raise HTTPException(404, "run not found")
        return r

    @app.get("/health", tags=["ops"])
    def health() -> dict:
        return {"status": "ok", "version": __version__, "scenarios": len(SCENARIOS)}

    @app.get("/api/v1/scenarios", tags=["reference"])
    def scenarios() -> list[dict]:
        return [
            {"name": s.name, "title": s.title, "story": s.story, "expected": s.expected} for s in SCENARIOS.values()
        ]

    @app.get("/api/v1/examples", tags=["reference"])
    def examples() -> list[str]:
        return sorted(p.stem for p in EXAMPLES_DIR.glob("*.json"))

    @app.get("/api/v1/examples/{name}", tags=["reference"])
    def example(name: str) -> dict:
        path = EXAMPLES_DIR / f"{name}.json"
        if not name.replace("-", "").isalnum() or not path.exists():
            raise HTTPException(404, "unknown example")
        return json.loads(path.read_text(encoding="utf-8"))

    @app.post("/api/v1/simulate", tags=["analysis"])
    def post_simulate(body: SimulateRequest, conn: Db) -> dict:
        try:
            policy = Policy(**body.policy.model_dump())
            policy.validate()
            result = simulate(body.scenario, sorted(set(body.steps)), body.window_min, body.seed, policy)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        name = f"{result['scenario']['title']} · seed {body.seed}"
        run_id = save(conn, "simulation", name, result) if body.save else None
        return {"id": run_id, "kind": "simulation", "name": name, "result": result}

    @app.post("/api/v1/judge", tags=["analysis"])
    def post_judge(body: JudgeRequest, conn: Db) -> dict:
        try:
            items = [(spec_from_dict(m), m.get("baseline"), m.get("canary")) for m in body.metrics]
            result = judge(items, Policy(**body.policy.model_dump())).to_dict()
        except JudgeError as exc:
            raise HTTPException(422, str(exc)) from exc
        run_id = save(conn, "judgement", body.name, result) if body.save else None
        return {"id": run_id, "kind": "judgement", "name": body.name, "result": result}

    @app.get("/api/v1/runs", tags=["history"])
    def runs(
        conn: Db, limit: Annotated[int, Query(ge=1, le=100)] = 20, offset: Annotated[int, Query(ge=0)] = 0
    ) -> dict:
        total = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        items = conn.execute(
            "SELECT id, kind, name, decision, score, reached, metrics, created_at FROM runs ORDER BY id DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        return {"total": total, "limit": limit, "offset": offset, "items": [dict(r) for r in items]}

    @app.get("/api/v1/runs/{run_id}", tags=["history"])
    def get_run(run_id: int, conn: Db) -> dict:
        r = row(conn, run_id)
        return {
            "id": r["id"],
            "kind": r["kind"],
            "name": r["name"],
            "created_at": r["created_at"],
            "result": json.loads(r["result"]),
        }

    @app.get("/api/v1/runs/{run_id}/markdown", tags=["history"], response_class=PlainTextResponse)
    def get_markdown(run_id: int, conn: Db) -> str:
        r = row(conn, run_id)
        res = json.loads(r["result"])
        return simulation_markdown(res) if r["kind"] == "simulation" else judgement_markdown(res, r["name"])

    @app.get("/api/v1/runs/{run_id}/argo", tags=["history"], response_class=PlainTextResponse)
    def get_argo(
        run_id: int,
        conn: Db,
        service: Annotated[str, Query(max_length=52)] = "checkout",
        prometheus: Annotated[str, Query(max_length=200)] = "http://prometheus.monitoring.svc:9090",
    ) -> str:
        r = row(conn, run_id)
        res = json.loads(r["result"])
        if r["kind"] == "simulation":
            steps, window, metrics, base = (
                res["steps_planned"],
                res["window_min"],
                res["metrics"],
                res["baseline_reference"],
            )
        else:
            steps, window = list(DEFAULT_STEPS), 5
            metrics = [
                {"name": m["name"], "tolerance": m["tolerance_pct"] / 100, "critical": m["critical"]}
                for m in res["metrics"]
            ]
            base = {m["name"]: m["baseline"] for m in res["metrics"]}
        try:
            return argo_export(service, steps, window, metrics, base, prometheus)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/v1/stats", tags=["history"])
    def stats(conn: Db) -> dict:
        r = conn.execute(
            """SELECT COUNT(*) n, SUM(decision='PROMOTE') promote, SUM(decision='HOLD') hold,
                      SUM(decision='ROLLBACK') rollback, SUM(kind='simulation') sims, SUM(kind='judgement') judged
               FROM runs"""
        ).fetchone()
        prevented = 0
        for (res,) in conn.execute("SELECT result FROM runs WHERE kind='simulation' AND decision='ROLLBACK'"):
            imp = json.loads(res)["impact"]
            prevented += max(0, (imp.get("bigbang_degraded_requests") or 0) - imp.get("degraded_requests", 0))
        return {
            "runs": r["n"],
            "promote": r["promote"] or 0,
            "hold": r["hold"] or 0,
            "rollback": r["rollback"] or 0,
            "simulations": r["sims"] or 0,
            "judgements": r["judged"] or 0,
            "degraded_requests_avoided_simulated": prevented,
        }

    return app


app = create_app()
