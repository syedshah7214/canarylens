"""CanaryLens command line.

    python -m canarylens judge metrics.json            # judge your own baseline vs canary samples
    python -m canarylens simulate error-spike-under-load
    python -m canarylens scenarios

Exit codes: 0 = PROMOTE, 1 = ROLLBACK, 3 = HOLD, 2 = invalid input.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .judge import HOLD, PROMOTE, JudgeError, Policy, judge, spec_from_dict
from .render import judgement_markdown, simulation_markdown
from .simulator import SCENARIOS, simulate

EXIT = {PROMOTE: 0, "ROLLBACK": 1, HOLD: 3}


def load_judge_input(path: str) -> tuple[list, Policy]:
    raw = Path(path).read_text(encoding="utf-8")
    if len(raw) > 5_000_000:
        raise JudgeError("input file is larger than 5 MB")
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise JudgeError(f"invalid JSON: {exc.msg} (line {exc.lineno})") from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("metrics"), list):
        raise JudgeError('expected {"metrics": [{"name", "baseline": [...], "canary": [...]}, ...]}')
    pol = doc.get("policy") or {}
    try:
        policy = Policy(**pol)
    except TypeError as exc:
        raise JudgeError(f"invalid policy: {exc}") from exc
    items = []
    for m in doc["metrics"]:
        if not isinstance(m, dict):
            raise JudgeError("each metric must be an object")
        items.append((spec_from_dict(m), m.get("baseline"), m.get("canary")))
    return items, policy


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="canarylens", description="Statistical canary analysis for progressive delivery")
    sub = p.add_subparsers(dest="cmd", required=True)
    j = sub.add_parser("judge", help="judge baseline vs canary samples from a JSON file")
    j.add_argument("file")
    j.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    s = sub.add_parser("simulate", help="run a simulated progressive rollout")
    s.add_argument("scenario", choices=sorted(SCENARIOS))
    s.add_argument("--seed", type=int, default=42)
    s.add_argument("--steps", default="5,10,25,50,100")
    s.add_argument("--window", type=int, default=5, help="analysis window per step, minutes")
    s.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    sub.add_parser("scenarios", help="list simulation scenarios")
    for sp in (j, s):
        sp.add_argument("--summary", action="store_true", help="append Markdown to $GITHUB_STEP_SUMMARY")
    args = p.parse_args(argv)

    if args.cmd == "scenarios":
        for sc in SCENARIOS.values():
            print(f"{sc.name:26} expected {sc.expected:8} {sc.story}")
        return 0
    try:
        if args.cmd == "judge":
            items, policy = load_judge_input(args.file)
            result = judge(items, policy).to_dict()
            md = judgement_markdown(result, Path(args.file).name)
            decision = result["decision"]
            if args.format == "json":
                print(json.dumps(result, indent=2))
            elif args.format == "markdown":
                print(md)
            else:
                print(f"CanaryLens: {decision} (score {result['score']:g}/100)")
                for r in result["reasons"]:
                    print(f"  - {r}")
                for m in result["metrics"]:
                    print(f"  [{m['verdict']:8}] {m['name']:<16} {m['reason']}")
        else:
            steps = [int(x) for x in args.steps.split(",") if x.strip()]
            result = simulate(args.scenario, steps, args.window, args.seed)
            md = simulation_markdown(result)
            decision = result["decision"]
            if args.format == "json":
                print(json.dumps(result, indent=2))
            elif args.format == "markdown":
                print(md)
            else:
                print(f"CanaryLens simulation '{args.scenario}': {decision}")
                for st in result["timeline"]:
                    a = st["analyses"][-1]
                    ext = " (extended)" if st["extended"] else ""
                    print(f"  {st['weight']:>3}%  {st['decision']:8} score {a['score']:>5g}{ext}  {a['reasons'][-1]}")
    except (OSError, ValueError) as exc:
        print(f"canarylens: {exc}", file=sys.stderr)
        return 2
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if args.summary and summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(md + "\n\n")
    return EXIT[decision]


if __name__ == "__main__":
    sys.exit(main())
