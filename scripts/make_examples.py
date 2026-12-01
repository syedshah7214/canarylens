"""Regenerate the example judge inputs in backend/canarylens/examples/ (synthetic, seeded)."""

import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from canarylens.simulator import METRICS, _sample  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "backend" / "canarylens" / "examples"
CASES = {
    "checkout-v2-healthy": ("Checkout v2.4.0 — clean release", {"latency_p50": 0.96}),
    "checkout-v2-regression": ("Checkout v2.5.0 — new ORM query", {"latency_p95": 1.27, "latency_p50": 1.12, "error_rate": 3.0}),
    "payments-cpu-borderline": ("Payments v7.1.0 — heavier JSON parsing", {"cpu": 1.32}),
}

for i, (name, (title, effects)) in enumerate(CASES.items()):
    rng = random.Random(100 + i)
    metrics = []
    for m in METRICS:
        f = effects.get(m.name, 1.0)
        metrics.append(
            {
                **{k: v for k, v in m.__dict__.items()},
                "baseline": [_sample(m.name, rng, 25, 1.0, 1.0) for _ in range(40)],
                "canary": [_sample(m.name, rng, 25, f, 1.0) for _ in range(40)],
            }
        )
    doc = {"name": title, "note": "Synthetic samples (seeded) — 40 x 10-second intervals per metric", "policy": {"alpha": 0.05}, "metrics": metrics}
    (OUT / f"{name}.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    print("wrote", name)
