import json
import random
from pathlib import Path

import pytest
import yaml

from canarylens.argo import export
from canarylens.cli import main
from canarylens.judge import HOLD, PROMOTE, ROLLBACK, JudgeError, MetricSpec, Policy, judge, spec_from_dict
from canarylens.render import judgement_markdown, simulation_markdown
from canarylens.simulator import METRICS, SCENARIOS, simulate
from canarylens.stats import bootstrap_median_diff, mann_whitney, median, percentile

EXAMPLES = Path(__file__).resolve().parents[1] / "canarylens" / "examples"


# ------------------------------------------------------------------ statistics


def test_mann_whitney_matches_scipy_reference():
    # reference values computed with scipy.stats.mannwhitneyu(b, a, method="asymptotic")
    r = random.Random(1)
    a = [r.gauss(100, 10) for _ in range(80)]
    b = [r.gauss(104, 10) for _ in range(60)]
    res = mann_whitney(a, b)
    assert res["u"] == 2831.0
    assert res["p_value"] == pytest.approx(0.0698731648687999, rel=1e-9)
    tied_a = [0, 0, 0, 1, 1, 2, 2, 2, 3] * 5
    tied_b = [0, 1, 1, 2, 2, 3, 3, 3, 4] * 5
    assert mann_whitney(tied_a, tied_b)["p_value"] == pytest.approx(0.0006284428006497801, rel=1e-9)


def test_mann_whitney_edge_cases():
    assert mann_whitney([1] * 5, [1] * 5)["p_value"] == 1.0
    with pytest.raises(ValueError):
        mann_whitney([1, 2], [1, 2, 3])


def test_percentiles_and_bootstrap():
    assert median([3, 1, 2]) == 2
    assert percentile([1, 2, 3, 4], 50) == 2.5
    assert percentile([7], 99) == 7
    with pytest.raises(ValueError):
        percentile([], 50)
    lo, hi = bootstrap_median_diff([10.0] * 20, [12.0] * 20)
    assert lo == hi == 2.0


# ------------------------------------------------------------------ judge


def _series(center, n=40, spread=1.0, seed=0):
    r = random.Random(seed)
    return [r.gauss(center, spread) for _ in range(n)]


def test_judge_promote_hold_rollback():
    lat = MetricSpec("latency", "ms", tolerance=0.10, critical=True)
    cpu = MetricSpec("cpu", "%", tolerance=0.10, weight=0.5)
    ok = judge([(lat, _series(100, seed=1), _series(100, seed=2)), (cpu, _series(40, seed=3), _series(40, seed=4))])
    assert ok.decision == PROMOTE and ok.score == 100
    hold = judge([(lat, _series(100, seed=1), _series(100, seed=2)), (cpu, _series(40, seed=3), _series(50, seed=4))])
    assert hold.decision == HOLD  # a non-critical FAIL never promotes
    bad = judge([(lat, _series(100, seed=1), _series(130, seed=2)), (cpu, _series(40, seed=3), _series(40, seed=4))])
    assert bad.decision == ROLLBACK and bad.score == 0 and "critical" in bad.reasons[1]


def test_direction_higher_is_better_and_improvement():
    thr = MetricSpec("throughput", "rps", direction="higher", tolerance=0.1)
    worse = judge([(thr, _series(500, spread=5, seed=1), _series(400, spread=5, seed=2))])
    assert worse.metrics[0].verdict == "FAIL" and worse.metrics[0].degradation_pct > 0
    better = judge([(thr, _series(500, spread=5, seed=1), _series(600, spread=5, seed=2))])
    assert better.metrics[0].improved and better.decision == PROMOTE


def test_not_significant_is_marginal_and_floor_is_respected():
    m = MetricSpec("latency", tolerance=0.05)
    noisy = judge([(m, [100, 300, 80, 250, 90, 310, 70], [120, 320, 95, 260, 110, 330, 85])])
    assert noisy.metrics[0].verdict in ("MARGINAL", "PASS")
    floor = MetricSpec("err", kind="rate", tolerance=0.1, min_effect=1.0)
    tiny = judge([(floor, _series(0.1, spread=0.01, seed=1), _series(0.3, spread=0.01, seed=2))])
    assert tiny.metrics[0].verdict == "PASS" and "noise floor" in tiny.metrics[0].reason


@pytest.mark.parametrize(
    "bad,msg",
    [
        ({"baseline": [1, 2], "canary": [1, 2, 3, 4, 5]}, "at least 5"),
        ({"baseline": [1, 2, 3, 4, float("nan")], "canary": [1, 2, 3, 4, 5]}, "finite"),
        ({"baseline": "x", "canary": [1, 2, 3, 4, 5]}, "list"),
        ({"baseline": [True] * 5, "canary": [1, 2, 3, 4, 5]}, "finite"),
    ],
)
def test_judge_input_validation(bad, msg):
    with pytest.raises(JudgeError, match=msg):
        judge([(MetricSpec("m"), bad["baseline"], bad["canary"])])


def test_spec_and_policy_validation():
    with pytest.raises(JudgeError):
        spec_from_dict({"name": "x", "colour": "red"})
    with pytest.raises(JudgeError):
        judge([(MetricSpec("x", direction="sideways"), [1] * 5, [1] * 5)])
    with pytest.raises(JudgeError):
        judge([(MetricSpec("x"), [1] * 5, [1] * 5)], Policy(pass_score=50, marginal_score=70))
    with pytest.raises(JudgeError):
        judge([(MetricSpec("x"), [1] * 5, [1] * 5), (MetricSpec("x"), [1] * 5, [1] * 5)])
    with pytest.raises(JudgeError):
        judge([])


@pytest.mark.parametrize(
    "name,decision",
    [("checkout-v2-healthy", PROMOTE), ("checkout-v2-regression", ROLLBACK), ("payments-cpu-borderline", HOLD)],
)
def test_examples(name, decision):
    doc = json.loads((EXAMPLES / f"{name}.json").read_text())
    items = [(spec_from_dict(m), m["baseline"], m["canary"]) for m in doc["metrics"]]
    assert judge(items).decision == decision


# ------------------------------------------------------------------ simulator


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_scenarios_reach_expected_outcome(name):
    r = simulate(name)
    assert r["decision"] == SCENARIOS[name].expected
    assert r["simulated"] is True
    assert all(len(v) > 0 for v in r["series"].values())


def test_rollback_points_and_blast_radius():
    lat = simulate("latency-regression")
    assert lat["stopped_at_weight"] == 5 and len(lat["timeline"]) == 1
    spike = simulate("error-spike-under-load")
    assert spike["stopped_at_weight"] == 25
    imp = spike["impact"]
    assert imp["bigbang_degraded_requests"] > 10 * imp["degraded_requests"] > 0
    leak = simulate("memory-leak")
    assert leak["timeline"][-1]["extended"] and leak["decision"] == ROLLBACK


def test_simulation_is_deterministic_and_mostly_right_across_seeds():
    assert simulate("healthy-release", seed=7) == simulate("healthy-release", seed=7)
    hits = sum(simulate(s, seed=k)["decision"] == SCENARIOS[s].expected for s in SCENARIOS for k in range(20))
    assert hits / (20 * len(SCENARIOS)) >= 0.97


def test_simulation_validation():
    for kwargs in (
        {"scenario": "nope"},
        {"scenario": "healthy-release", "steps": [50, 10]},
        {"scenario": "healthy-release", "steps": [0, 100]},
        {"scenario": "healthy-release", "window_min": 0},
    ):
        with pytest.raises(ValueError):
            simulate(**kwargs)
    assert simulate("healthy-release", steps=[20, 60])["steps_planned"] == [20, 60, 100]


# ------------------------------------------------------------------ argo + render + cli


def test_argo_export_is_valid_yaml_with_baseline_thresholds():
    metrics = [m.__dict__ for m in METRICS]
    base = {"error_rate": 0.4, "latency_p95": 300.0, "latency_p50": 100.0, "cpu": 40, "memory": 500}
    docs = list(yaml.safe_load_all(export("checkout", [5, 25, 100], 5, metrics, base)))
    rollout, tmpl = docs
    assert rollout["kind"] == "Rollout"
    assert rollout["spec"]["strategy"]["canary"]["steps"] == [
        {"setWeight": 5},
        {"pause": {"duration": "5m"}},
        {"setWeight": 25},
        {"pause": {"duration": "5m"}},
    ]
    ms = {m["name"]: m for m in tmpl["spec"]["metrics"]}
    assert set(ms) == {"error-rate", "latency-p95", "latency-p50"}
    assert ms["latency-p95"]["successCondition"] == "result[0] <= 0.336"
    assert ms["error-rate"]["successCondition"] == "result[0] <= 0.008"
    assert "{{args.service-name}}" in ms["error-rate"]["provider"]["prometheus"]["query"]
    with pytest.raises(ValueError):
        export("Bad_Name", [5], 5, metrics, base)
    with pytest.raises(ValueError):
        export("ok", [5], 5, metrics, base, prometheus="javascript:alert(1)")


def test_markdown():
    assert "ROLLBACK" in simulation_markdown(simulate("error-spike-under-load"))
    assert "Blast radius" in simulation_markdown(simulate("error-spike-under-load"))
    doc = json.loads((EXAMPLES / "checkout-v2-regression.json").read_text())
    j = judge([(spec_from_dict(m), m["baseline"], m["canary"]) for m in doc["metrics"]]).to_dict()
    assert judgement_markdown(j, "x").startswith("### ⛔ CanaryLens · x: **ROLLBACK**")


def test_cli(tmp_path, capsys, monkeypatch):
    assert main(["judge", str(EXAMPLES / "checkout-v2-healthy.json")]) == 0
    assert main(["judge", str(EXAMPLES / "checkout-v2-regression.json"), "--format", "json"]) == 1
    capsys.readouterr()
    assert main(["judge", str(EXAMPLES / "payments-cpu-borderline.json"), "--format", "markdown"]) == 3
    assert "HOLD" in capsys.readouterr().out
    summary = tmp_path / "s.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    assert main(["simulate", "latency-regression", "--summary"]) == 1
    assert "Latency regression" in summary.read_text()
    assert main(["simulate", "healthy-release", "--format", "json"]) == 0
    assert main(["scenarios"]) == 0
    bad = tmp_path / "bad.json"
    bad.write_text("{nope")
    assert main(["judge", str(bad)]) == 2
    bad.write_text('{"metrics": "x"}')
    assert main(["judge", str(bad)]) == 2
    assert main(["judge", str(tmp_path / "missing.json")]) == 2
    assert main(["simulate", "healthy-release", "--steps", "50,10"]) == 2
