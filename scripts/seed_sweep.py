"""How often does each scenario reach its expected outcome across many seeds?

    python scripts/seed_sweep.py 80
"""

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from canarylens.simulator import SCENARIOS, simulate  # noqa: E402

seeds = int(sys.argv[1]) if len(sys.argv) > 1 else 80
total = hits = 0
for name, sc in SCENARIOS.items():
    got = Counter(simulate(name, seed=s)["decision"] for s in range(seeds))
    ok = got[sc.expected]
    total += seeds
    hits += ok
    print(f"{name:26} expected {sc.expected:8} {ok}/{seeds}  {dict(got)}")
print(f"overall: {hits}/{total} ({hits / total:.1%})")
