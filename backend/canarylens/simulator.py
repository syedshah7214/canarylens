"""Deterministic progressive-delivery simulator.

It generates synthetic telemetry for a baseline and a canary deployment, shifts traffic
step by step (e.g. 5 % → 10 % → 25 % → 50 % → 100 %) and runs the judge after every
analysis window — exactly what Argo Rollouts / Flagger + Kayenta do in production.

All numbers here are SIMULATED from a seeded random generator so runs are reproducible.
Each scenario models a real failure mode, e.g. a bug that only appears under load.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from .judge import HOLD, PROMOTE, ROLLBACK, MetricSpec, Policy, judge

INTERVAL_S = 10  # one telemetry sample per 10 s
TOTAL_RPS = 1000  # traffic of the whole service

METRICS: list[MetricSpec] = [
    MetricSpec("error_rate", "%", "lower", "rate", tolerance=0.30, min_effect=0.4, critical=True, weight=3),
    MetricSpec("latency_p95", "ms", "lower", "latency", tolerance=0.12, min_effect=8, critical=True, weight=2),
    MetricSpec("latency_p50", "ms", "lower", "latency", tolerance=0.15, min_effect=5, weight=1),
    MetricSpec("cpu", "%", "lower", "resource", tolerance=0.25, min_effect=3, weight=1),
    MetricSpec("memory", "MB", "lower", "resource", tolerance=0.20, min_effect=30, weight=1),
]
BASE = {"error_rate": 0.40, "latency_p95": 310.0, "latency_p50": 118.0, "cpu": 41.0, "memory": 540.0}


@dataclass
class Scenario:
    name: str
    title: str
    story: str
    expected: str
    # multiplicative effect on the canary: f(metric, weight %, minutes since deploy) -> factor
    effects: dict = field(default_factory=dict)


def _flat(x):
    return lambda w, t: x


SCENARIOS: dict[str, Scenario] = {
    s.name: s
    for s in [
        Scenario(
            "healthy-release",
            "Healthy release",
            "A clean release with a small latency win from a caching change. Should go all the way to 100 %.",
            PROMOTE,
            {"latency_p50": _flat(0.95), "latency_p95": _flat(0.97)},
        ),
        Scenario(
            "latency-regression",
            "Latency regression",
            "A new ORM query adds an N+1 pattern: p95 latency +40 % from the first request. Must be stopped at 5 %.",
            ROLLBACK,
            {"latency_p95": _flat(1.40), "latency_p50": _flat(1.18), "cpu": _flat(1.10)},
        ),
        Scenario(
            "error-spike-under-load",
            "Bug that only shows under load",
            "Connection-pool exhaustion: fine at 5-10 % traffic, error rate explodes once the canary gets ≥ 25 %.",
            ROLLBACK,
            {
                "error_rate": lambda w, t: 1.0 if w < 25 else 9.0,
                "latency_p95": lambda w, t: 1.0 if w < 25 else 1.55,
            },
        ),
        Scenario(
            "memory-leak",
            "Slow memory leak",
            "Each request leaks a little memory. Looks fine for the first minutes, then memory climbs steadily.",
            ROLLBACK,
            {"memory": lambda w, t: 1.0 + 0.016 * t, "cpu": lambda w, t: 1.0 + 0.004 * t},
        ),
        Scenario(
            "noisy-but-fine",
            "Noisy but harmless",
            "A tiny, real +3 % latency shift inside very noisy data. Statistics keeps this from becoming a false alarm.",
            PROMOTE,
            {"latency_p50": _flat(1.03), "latency_p95": _flat(1.03), "_noise": _flat(1.8)},
        ),
    ]
}

DEFAULT_STEPS = [5, 10, 25, 50, 100]


def _sample(metric: str, rng: random.Random, weight: float, factor: float, noise: float) -> float:
    base = BASE[metric]
    if metric == "error_rate":
        # errors per interval ~ Binomial(requests, p) (normal approximation), reported as %
        n = max(1, round(TOTAL_RPS * INTERVAL_S * max(weight, 1) / 100))
        p = min(0.95, base / 100 * factor)
        errs = max(0.0, round(rng.gauss(n * p, math.sqrt(n * p * (1 - p)) * noise)))
        return round(100 * errs / n, 4)
    if metric.startswith("latency"):
        return round(base * factor * math.exp(rng.gauss(0, 0.06 * noise)), 2)
    if metric == "cpu":
        return round(max(0.5, rng.gauss(base * factor, 2.5 * noise)), 2)
    return round(max(1.0, rng.gauss(base * factor, 9 * noise)), 2)


def _is_degraded(sc: Scenario, weight: float, t: float) -> bool:
    """A request is 'degraded' if any metric of the canary is > 5 % worse than baseline at that moment."""
    return any(k != "_noise" and f(weight, t) > 1.05 for k, f in sc.effects.items())


def simulate(
    scenario: str,
    steps: list[int] | None = None,
    window_min: int = 5,
    seed: int = 42,
    policy: Policy | None = None,
) -> dict:
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario '{scenario}'")
    steps = steps or DEFAULT_STEPS
    if not steps or len(steps) > 10 or any(not 1 <= s <= 100 for s in steps) or steps != sorted(set(steps)):
        raise ValueError("steps must be 1-10 increasing, unique percentages between 1 and 100")
    if steps[-1] != 100:
        steps = [*steps, 100]
    if not 1 <= window_min <= 30:
        raise ValueError("window_min must be between 1 and 30")
    policy = policy or Policy()
    sc = SCENARIOS[scenario]
    rng = random.Random(seed)
    per_window = window_min * 60 // INTERVAL_S
    series = {m.name: [] for m in METRICS}
    timeline: list[dict] = []
    t_min = 0.0
    final = PROMOTE
    exposed = excess_errors = degraded = 0.0
    stopped_at = None

    def collect(weight: float) -> dict[str, tuple[list[float], list[float]]]:
        nonlocal t_min, exposed, excess_errors, degraded
        data = {m.name: ([], []) for m in METRICS}
        for _ in range(per_window):
            t_min += INTERVAL_S / 60
            noise = sc.effects.get("_noise", _flat(1.0))(weight, t_min)
            reqs = TOTAL_RPS * INTERVAL_S * weight / 100
            exposed += reqs
            if _is_degraded(sc, weight, t_min):
                degraded += reqs
            for m in METRICS:
                factor = sc.effects.get(m.name, _flat(1.0))(weight, t_min)
                b = _sample(m.name, rng, weight, 1.0, noise)
                c = _sample(m.name, rng, weight, factor, noise)
                data[m.name][0].append(b)
                data[m.name][1].append(c)
                if m.name == "error_rate":  # expected (not sampled) extra failures
                    excess_errors += BASE["error_rate"] / 100 * (factor - 1) * reqs
            # one chart point per 30 s keeps payloads small
            if round(t_min * 60) % 30 == 0:
                for m in METRICS:
                    b_vals, c_vals = data[m.name]
                    series[m.name].append(
                        {
                            "t": round(t_min, 2),
                            "weight": weight,
                            "baseline": round(sum(b_vals[-3:]) / len(b_vals[-3:]), 3),
                            "canary": round(sum(c_vals[-3:]) / len(c_vals[-3:]), 3),
                        }
                    )
        return data

    for i, weight in enumerate(steps):
        start = t_min
        attempts = []
        decision = None
        for _attempt in (1, 2):
            data = collect(weight)
            j = judge([(m, *data[m.name]) for m in METRICS], policy)
            attempts.append(j.to_dict())
            decision = j.decision
            if decision != HOLD:
                break
        if decision == HOLD:  # still unsure after an extended window: be conservative
            decision = ROLLBACK
            attempts[-1]["reasons"].append("still marginal after an extended window → rollback (conservative policy)")
        timeline.append(
            {
                "step": i + 1,
                "weight": weight,
                "start_min": round(start, 2),
                "end_min": round(t_min, 2),
                "extended": len(attempts) > 1,
                "decision": decision if weight < 100 or decision == ROLLBACK else PROMOTE,
                "analyses": attempts,
            }
        )
        if decision == ROLLBACK:
            final, stopped_at = ROLLBACK, weight
            break

    # What the same defect would have cost with a big-bang (100 %) deploy for the same time.
    bigbang = bigbang_degraded = 0.0
    if final == ROLLBACK:
        tt = 0.0
        for _ in range(round(t_min * 60 / INTERVAL_S)):
            tt += INTERVAL_S / 60
            f = sc.effects.get("error_rate", _flat(1.0))(100, tt)
            bigbang += BASE["error_rate"] / 100 * (f - 1) * TOTAL_RPS * INTERVAL_S
            if _is_degraded(sc, 100, tt):
                bigbang_degraded += TOTAL_RPS * INTERVAL_S
    return {
        "scenario": {"name": sc.name, "title": sc.title, "story": sc.story, "expected": sc.expected},
        "decision": final,
        "stopped_at_weight": stopped_at,
        "reached_weight": timeline[-1]["weight"] if final == PROMOTE else stopped_at,
        "duration_min": round(t_min, 2),
        "steps_planned": steps,
        "window_min": window_min,
        "seed": seed,
        "timeline": timeline,
        "series": series,
        "metrics": [m.__dict__ for m in METRICS],
        "impact": {
            "requests_on_canary": round(exposed),
            "excess_failed_requests": max(0, round(excess_errors)),
            "degraded_requests": round(degraded),
            "bigbang_excess_failed_requests": max(0, round(bigbang)) if final == ROLLBACK else None,
            "bigbang_degraded_requests": round(bigbang_degraded) if final == ROLLBACK else None,
            "model": "expected values from the scenario model, not sampled noise",
        },
        "baseline_reference": dict(BASE),
        "policy": policy.__dict__,
        "simulated": True,
    }
