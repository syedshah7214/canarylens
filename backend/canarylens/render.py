"""Markdown output for PR comments and GitHub job summaries."""

from __future__ import annotations

ICON = {"PROMOTE": "✅", "HOLD": "⏸️", "ROLLBACK": "⛔"}
VICON = {"PASS": "🟢", "MARGINAL": "🟡", "FAIL": "🔴"}


def _num(x: float) -> str:
    return f"{x:,.3g}" if abs(x) < 10 else f"{x:,.1f}"


def _metric_table(metrics: list[dict]) -> list[str]:
    rows = ["| | Metric | Baseline | Canary | Change | p-value | Verdict |", "|---|---|---:|---:|---:|---:|---|"]
    for m in metrics:
        crit = " ★" if m["critical"] else ""
        rows.append(
            f"| {VICON[m['verdict']]} | `{m['name']}`{crit} | {_num(m['baseline'])} {m['unit']} | {_num(m['canary'])} {m['unit']} | "
            f"{m['change_pct']:+.1f}% | {m['p_value']:.3g} | {m['reason']} |"
        )
    return rows


def judgement_markdown(r: dict, title: str = "canary") -> str:
    lines = [
        f"### {ICON[r['decision']]} CanaryLens · {title}: **{r['decision']}** (score {r['score']:g}/100)",
        "",
        *[f"- {x}" for x in r["reasons"]],
        "",
        *_metric_table(r["metrics"]),
        "",
        f"<sub>Mann-Whitney U, α = {r['policy']['alpha']} · ★ = critical metric</sub>",
    ]
    return "\n".join(lines)


def simulation_markdown(r: dict) -> str:
    imp = r["impact"]
    lines = [
        f"### {ICON[r['decision']]} CanaryLens simulation · {r['scenario']['title']}: **{r['decision']}**",
        "",
        f"> {r['scenario']['story']}",
        "",
        "| Step | Traffic | Decision | Score | Note |",
        "|---:|---:|---|---:|---|",
    ]
    for st in r["timeline"]:
        a = st["analyses"][-1]
        lines.append(
            f"| {st['step']} | {st['weight']}% | {ICON[st['decision']]} {st['decision']} | {a['score']:g} | "
            f"{'extended window · ' if st['extended'] else ''}{a['reasons'][-1]} |"
        )
    if r["decision"] == "ROLLBACK" and imp["bigbang_degraded_requests"]:
        lines += [
            "",
            f"**Blast radius (simulated):** {imp['degraded_requests']:,} degraded requests with the canary vs "
            f"{imp['bigbang_degraded_requests']:,} with a big-bang deploy over the same {r['duration_min']:g} min.",
        ]
    lines.append("\n<sub>Synthetic telemetry from a seeded model — not production data.</sub>")
    return "\n".join(lines)
