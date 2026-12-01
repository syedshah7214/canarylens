"""Compare a canary against its baseline, metric by metric, and decide PROMOTE / HOLD / ROLLBACK.

Per metric
  degradation = relative change in the "bad" direction (+0.20 = 20 % worse)
  FAIL      significant (p < alpha) AND degradation > tolerance AND above the absolute floor
  MARGINAL  degradation > tolerance but not significant yet (needs more data), or
            significant and degradation > tolerance / 2
  PASS      otherwise
Score
  weighted share of metrics that pass (MARGINAL counts half), 0-100.
  A FAIL on a metric marked critical forces the score to 0.
Decision
  score >= pass_score and no FAIL -> PROMOTE, score >= marginal_score -> HOLD, else ROLLBACK.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal

from .stats import bootstrap_median_diff, mann_whitney, mean, median, percentile

PROMOTE, HOLD, ROLLBACK = "PROMOTE", "HOLD", "ROLLBACK"
MAX_SAMPLES = 20_000


class JudgeError(ValueError):
    pass


@dataclass
class MetricSpec:
    name: str
    unit: str = ""
    direction: Literal["lower", "higher"] = "lower"  # which direction is better
    kind: Literal["latency", "rate", "resource", "other"] = "other"
    tolerance: float = 0.10  # relative degradation allowed (0.10 = 10 %)
    min_effect: float = 0.0  # absolute change below this is ignored (noise floor)
    critical: bool = False
    weight: float = 1.0

    def validate(self) -> None:
        if not self.name or len(self.name) > 60:
            raise JudgeError("metric name must be 1-60 characters")
        if self.direction not in ("lower", "higher"):
            raise JudgeError(f"{self.name}: direction must be 'lower' or 'higher'")
        if not 0 < self.tolerance <= 10:
            raise JudgeError(f"{self.name}: tolerance must be in (0, 10]")
        if self.min_effect < 0 or self.weight <= 0:
            raise JudgeError(f"{self.name}: min_effect must be >= 0 and weight > 0")


@dataclass
class Policy:
    alpha: float = 0.05
    pass_score: float = 85.0
    marginal_score: float = 60.0

    def validate(self) -> None:
        if not 0 < self.alpha < 0.5:
            raise JudgeError("alpha must be between 0 and 0.5")
        if not 0 <= self.marginal_score <= self.pass_score <= 100:
            raise JudgeError("need 0 <= marginal_score <= pass_score <= 100")


@dataclass
class MetricResult:
    name: str
    unit: str
    kind: str
    direction: str
    critical: bool
    verdict: str
    reason: str
    baseline: float
    canary: float
    baseline_p95: float
    canary_p95: float
    change_pct: float
    degradation_pct: float
    p_value: float
    prob_superiority: float
    ci_low: float
    ci_high: float
    n_baseline: int
    n_canary: int
    tolerance_pct: float
    improved: bool = False


@dataclass
class Judgement:
    decision: str
    score: float
    reasons: list[str]
    metrics: list[MetricResult] = field(default_factory=list)
    policy: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def _clean(xs, label: str) -> list[float]:
    if not isinstance(xs, (list, tuple)):
        raise JudgeError(f"{label} must be a list of numbers")
    if len(xs) > MAX_SAMPLES:
        raise JudgeError(f"{label}: at most {MAX_SAMPLES} samples")
    out = []
    for x in xs:
        if isinstance(x, bool) or not isinstance(x, (int, float)) or x != x or x in (float("inf"), float("-inf")):
            raise JudgeError(f"{label}: samples must be finite numbers")
        out.append(float(x))
    if len(out) < 5:
        raise JudgeError(f"{label}: need at least 5 samples")
    return out


def compare(spec: MetricSpec, baseline, canary, policy: Policy) -> MetricResult:
    spec.validate()
    a = _clean(baseline, f"{spec.name}.baseline")
    b = _clean(canary, f"{spec.name}.canary")
    center = mean if spec.kind == "rate" else median
    base, can = center(a), center(b)
    test = mann_whitney(a, b)
    lo, hi = bootstrap_median_diff(a, b) if spec.kind != "rate" else (min(b) - max(a), max(b) - min(a))
    scale = max(abs(base), 1e-9)
    change = (can - base) / scale
    sign = 1 if spec.direction == "lower" else -1
    degradation = change * sign
    abs_worse = (can - base) * sign
    significant = test["p_value"] < policy.alpha
    above_floor = abs_worse > spec.min_effect
    tol = spec.tolerance
    if significant and degradation > tol and above_floor:
        verdict = "FAIL"
        reason = f"{degradation:+.1%} worse than baseline (limit {tol:.0%}), p={test['p_value']:.3g}"
    elif degradation > tol and above_floor:
        verdict = "MARGINAL"
        reason = f"{degradation:+.1%} worse but not significant yet (p={test['p_value']:.2f}) — needs more data"
    elif significant and degradation > tol / 2 and above_floor:
        verdict = "MARGINAL"
        reason = f"{degradation:+.1%} worse, significant, within limit {tol:.0%}"
    else:
        verdict = "PASS"
        if significant and degradation < -tol / 2:
            reason = f"improved {-degradation:.1%} (p={test['p_value']:.3g})"
        elif not above_floor and degradation > tol:
            reason = "change is below the absolute noise floor"
        else:
            reason = f"no meaningful regression ({degradation:+.1%}, p={test['p_value']:.2f})"
    return MetricResult(
        name=spec.name,
        unit=spec.unit,
        kind=spec.kind,
        direction=spec.direction,
        critical=spec.critical,
        verdict=verdict,
        reason=reason,
        baseline=base,
        canary=can,
        baseline_p95=percentile(a, 95),
        canary_p95=percentile(b, 95),
        change_pct=round(change * 100, 2),
        degradation_pct=round(degradation * 100, 2),
        p_value=test["p_value"],
        prob_superiority=test["prob_superiority"],
        ci_low=lo,
        ci_high=hi,
        n_baseline=len(a),
        n_canary=len(b),
        tolerance_pct=round(tol * 100, 2),
        improved=bool(significant and degradation < -tol / 2),
    )


def judge(inputs: list[tuple[MetricSpec, list, list]], policy: Policy | None = None) -> Judgement:
    policy = policy or Policy()
    policy.validate()
    if not inputs:
        raise JudgeError("at least one metric is required")
    if len(inputs) > 30:
        raise JudgeError("at most 30 metrics")
    if len({s.name for s, _, _ in inputs}) != len(inputs):
        raise JudgeError("metric names must be unique")
    results = [compare(s, a, b, policy) for s, a, b in inputs]
    weights = {s.name: s.weight for s, _, _ in inputs}
    total = sum(weights.values())
    earned = sum(
        weights[r.name] * (1 if r.verdict == "PASS" else 0.5 if r.verdict == "MARGINAL" else 0) for r in results
    )
    score = round(100 * earned / total, 1)
    critical_fail = [r.name for r in results if r.critical and r.verdict == "FAIL"]
    if critical_fail:
        score = 0.0
    fails = [r for r in results if r.verdict == "FAIL"]
    marg = [r for r in results if r.verdict == "MARGINAL"]
    if score >= policy.pass_score and not fails:
        decision = PROMOTE
    elif score >= policy.marginal_score:
        decision = HOLD  # a failing metric never promotes, even with a high score
    else:
        decision = ROLLBACK
    reasons = []
    if critical_fail:
        reasons.append(f"critical metric failed: {', '.join(critical_fail)}")
    if fails:
        reasons.append("; ".join(f"{r.name} {r.reason}" for r in fails[:3]))
    if marg and decision != ROLLBACK:
        reasons.append(f"marginal: {', '.join(r.name for r in marg)}")
    if not reasons:
        reasons.append(f"all {len(results)} metrics within tolerance")
    reasons.insert(0, f"score {score:g}/100 (promote ≥ {policy.pass_score:g}, hold ≥ {policy.marginal_score:g})")
    return Judgement(decision=decision, score=score, reasons=reasons, metrics=results, policy=asdict(policy))


def spec_from_dict(d: dict) -> MetricSpec:
    allowed = {f for f in MetricSpec.__dataclass_fields__}
    unknown = set(d) - allowed - {"baseline", "canary"}
    if unknown:
        raise JudgeError(f"unknown metric fields: {', '.join(sorted(unknown))}")
    try:
        return MetricSpec(**{k: v for k, v in d.items() if k in allowed})
    except TypeError as exc:
        raise JudgeError(str(exc)) from exc
