"""Small, dependency-free statistics for canary analysis.

Mann-Whitney U is the test Netflix/Google's Kayenta uses for canary judgement: it is
non-parametric, so it works for skewed latency distributions without assuming normality.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence


def percentile(values: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile, q in [0, 100]."""
    if not values:
        raise ValueError("percentile of empty sequence")
    xs = sorted(values)
    if len(xs) == 1:
        return float(xs[0])
    pos = (len(xs) - 1) * q / 100
    lo, hi = math.floor(pos), math.ceil(pos)
    return float(xs[lo] + (xs[hi] - xs[lo]) * (pos - lo))


def median(values: Sequence[float]) -> float:
    return percentile(values, 50)


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def _norm_sf(z: float) -> float:
    """Survival function of the standard normal distribution."""
    return 0.5 * math.erfc(z / math.sqrt(2))


def mann_whitney(a: Sequence[float], b: Sequence[float]) -> dict:
    """Two-sided Mann-Whitney U test with tie correction (normal approximation).

    Returns U for sample `b`, z, the two-sided p-value and the probability of
    superiority P(b > a) + 0.5 P(b == a) (a common effect size, 0.5 = no difference).
    """
    n1, n2 = len(a), len(b)
    if n1 < 3 or n2 < 3:
        raise ValueError("need at least 3 samples per group")
    combined = sorted([(x, 0) for x in a] + [(x, 1) for x in b])
    ranks = [0.0] * len(combined)
    ties = 0.0
    i = 0
    while i < len(combined):
        j = i
        while j + 1 < len(combined) and combined[j + 1][0] == combined[i][0]:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[k] = avg
        t = j - i + 1
        ties += t**3 - t
        i = j + 1
    r2 = sum(r for r, (_, g) in zip(ranks, combined, strict=True) if g == 1)
    u2 = r2 - n2 * (n2 + 1) / 2
    mu = n1 * n2 / 2
    n = n1 + n2
    sigma = math.sqrt(n1 * n2 / 12 * ((n + 1) - ties / (n * (n - 1))))
    if sigma == 0:
        return {"u": u2, "z": 0.0, "p_value": 1.0, "prob_superiority": 0.5}
    z = (u2 - mu - math.copysign(0.5, u2 - mu)) / sigma if u2 != mu else 0.0
    p = min(1.0, 2 * _norm_sf(abs(z)))
    return {"u": u2, "z": z, "p_value": p, "prob_superiority": u2 / (n1 * n2)}


def bootstrap_median_diff(
    a: Sequence[float], b: Sequence[float], iters: int = 400, seed: int = 7
) -> tuple[float, float]:
    """95% bootstrap confidence interval of median(b) - median(a). Deterministic for a seed."""
    rng = random.Random(seed)
    diffs = []
    for _ in range(iters):
        sa = [a[rng.randrange(len(a))] for _ in a]
        sb = [b[rng.randrange(len(b))] for _ in b]
        diffs.append(median(sb) - median(sa))
    return percentile(diffs, 2.5), percentile(diffs, 97.5)
