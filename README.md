<div align="center">

# 🐤🔍 CanaryLens

**Statistical canary analysis for progressive delivery.**
Ship a new version to 5 % of traffic, compare it with the current version using a real statistical test,
and let the data decide: **PROMOTE**, **HOLD** or **ROLL BACK** — then export the same policy to **Argo Rollouts**.

`Mann-Whitney U` · `progressive traffic steps` · `rollout simulator` · `blast-radius model` · `Argo Rollouts export` · `CLI + GitHub Action + dashboard`

![Rollout run](docs/screenshots/run.png)

</div>

## Why

"Deploy and watch the dashboard" does not scale. Latency is noisy and skewed, error rates are tiny numbers, and a
human staring at graphs will either miss a regression or panic over noise. Netflix and Google solved this with
automated canary analysis (Kayenta): send a small share of traffic to the new version, collect the same metrics from
a baseline, and run a **statistical test** before shifting more traffic.

CanaryLens is a compact, readable implementation of that idea:

- **Judge real data** — paste baseline vs canary samples (from Prometheus, Datadog, a k6 load test …) and get a decision with p-values.
- **Simulate a rollout** — five seeded scenarios that model real failure modes, replayed step by step in the dashboard.
- **Run it anywhere** — CLI with CI exit codes, a composite GitHub Action, and an export to Argo Rollouts manifests.

## How a decision is made

| Level | Rule |
|---|---|
| **Test** | Two-sided **Mann-Whitney U** with tie correction (normal approximation). Non-parametric, so it works on skewed latency. Matches SciPy to 9 decimal places (see tests). |
| **Metric FAIL** | significant (p < α) **and** degradation > tolerance **and** above the absolute noise floor |
| **Metric MARGINAL** | degradation > tolerance but not significant yet (needs more data), or significant and > half the tolerance |
| **Score** | weighted share of passing metrics (marginal = half). A FAIL on a **critical** metric forces 0. |
| **Step decision** | **PROMOTE** if score ≥ 85 and nothing failed · **HOLD** if ≥ 60 (one extended window, then roll back if still unsure) · else **ROLLBACK** |

## Rollout simulator

Synthetic, seeded telemetry (10-second intervals) for a baseline and a canary while traffic moves 5 → 10 → 25 → 50 → 100 %.

| Scenario | What it models | Expected | Seeds that matched (80 each) |
|---|---|---|---|
| `healthy-release` | caching change, small latency win | PROMOTE | 80/80 |
| `latency-regression` | N+1 query, p95 +40 % | ROLLBACK at 5 % | 80/80 |
| `error-spike-under-load` | connection-pool exhaustion once canary ≥ 25 % | ROLLBACK at 25 % | 80/80 |
| `memory-leak` | memory climbs a little every minute | ROLLBACK after an extended window | 80/80 |
| `noisy-but-fine` | real +3 % shift hidden in very noisy data | PROMOTE | 77/80 (3 false alarms) |

Reproduce: `python scripts/seed_sweep.py 80`.

**Blast radius (simulated):** for the load bug, a big-bang deploy degrades ~900,000 requests in the same 15 minutes;
the canary limits it to ~75,000 (92 % fewer). These numbers come from the scenario model, not from production.

## Quick start

Python 3.12+, Node 22+. No Docker, no cluster, low RAM.

```bash
# API (port 8300)
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn canarylens.api:app --port 8300

# Dashboard (port 5176) — second terminal
cd frontend
npm ci
npm run dev        # http://localhost:5176
```

### CLI

```bash
cd backend
python -m canarylens judge canarylens/examples/checkout-v2-regression.json      # ROLLBACK, exit 1
python -m canarylens judge my-metrics.json --format markdown                    # PR comment
python -m canarylens simulate error-spike-under-load --steps 5,10,25,50,100
python -m canarylens scenarios
```

Exit codes: `0` PROMOTE · `1` ROLLBACK · `3` HOLD · `2` invalid input.

Input format (`metrics.json`):

```json
{
  "policy": { "alpha": 0.05, "pass_score": 85, "marginal_score": 60 },
  "metrics": [
    { "name": "latency_p95", "unit": "ms", "direction": "lower", "kind": "latency",
      "tolerance": 0.10, "min_effect": 5, "critical": true, "weight": 2,
      "baseline": [301, 297, 310, 305, 299], "canary": [356, 349, 361, 352, 358] }
  ]
}
```

### GitHub Action

```yaml
- uses: syedshah7214/canarylens@main
  id: canary
  with:
    metrics-file: metrics.json     # e.g. written by a k6 load test against baseline and canary
    fail-on-hold: "false"
- run: echo "decision=${{ steps.canary.outputs.decision }} score=${{ steps.canary.outputs.score }}"
```

### Argo Rollouts export

Every run can be exported as a `Rollout` (`setWeight` / `pause` steps) plus an `AnalysisTemplate` with Prometheus queries
for error rate and p50/p95 latency. Thresholds are the measured baseline × (1 + tolerance). Review before applying.

## API

| Method | Path | |
|---|---|---|
| GET | `/health` | status |
| GET | `/api/v1/scenarios` · `/api/v1/examples/{name}` | reference data |
| POST | `/api/v1/simulate` | `{scenario, seed, steps, window_min, policy}` |
| POST | `/api/v1/judge` | `{name, metrics, policy}` |
| GET | `/api/v1/runs`, `/runs/{id}`, `/runs/{id}/markdown`, `/runs/{id}/argo?service=` | history & exports (SQLite, last 300) |
| GET | `/api/v1/stats` | totals for the dashboard |

## Architecture

```
            ┌──────────── stats.py ────────────┐
            │ Mann-Whitney U · percentiles ·   │
            │ bootstrap CI (pure Python)       │
            └───────────────┬──────────────────┘
                            ▼
 metrics.json ──► judge.py (per-metric verdict, score, PROMOTE/HOLD/ROLLBACK)
                            ▲
 simulator.py ──────────────┘ seeded telemetry · traffic steps · blast radius
        │
        ├─► render.py  (Markdown for PRs / job summary)
        ├─► argo.py    (Rollout + AnalysisTemplate YAML)
        ├─► cli.py     (exit codes) ──► action.yml (composite GitHub Action)
        └─► api.py     (FastAPI + SQLite) ──► React dashboard (Vite, TypeScript)
```

## Quality

- 28 pytest tests, 97 % coverage (CI gate 90 %), ruff lint + format.
- The Mann-Whitney implementation is checked against SciPy reference values; every scenario, the Argo YAML and the CLI exit codes are tested.
- CI runs the composite action on itself: the healthy example must PROMOTE and the regressed example must ROLLBACK.
- Dependabot for actions, pip and npm; `pip-audit` and `npm audit` in CI.

## Honest limits

- The simulator is a model with synthetic data. It shows how the decision logic behaves; it is not a benchmark of any real system.
- Mann-Whitney assumes independent samples; consecutive time-series intervals are autocorrelated, so p-values are approximate — the tolerance and noise floor exist to keep that from causing false alarms.
- CanaryLens decides; it does not move traffic itself. In a cluster that is done by Argo Rollouts / Flagger using the exported manifests.

## Author

**Masum Ali** — Cloud & DevOps · [github.com/syedshah7214](https://github.com/syedshah7214) · MIT License
