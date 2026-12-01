import { Copy, Download, FastForward, FileCode2, Gauge, RotateCcw, ShieldAlert, Sigma, Timer } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { LineChart } from "../components/charts";
import { useToast } from "../components/Toasts";
import { Card, CardHead, DECISION_TEXT, DecisionPill, EmptyState, ErrorState, Expandable, JsonBlock, PageHeader, Skeleton, VerdictTag } from "../components/ui";
import { api } from "../lib/api";
import { ago, downloadText } from "../lib/format";
import { useAsync } from "../lib/hooks";
import { useRoute } from "../lib/router";
import type { Judgement, MetricResult, Simulation } from "../lib/types";

const LABEL: Record<string, string> = { error_rate: "Error rate", latency_p95: "Latency p95", latency_p50: "Latency p50", cpu: "CPU", memory: "Memory" };
const fmt = (v: number) => (Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 10 ? v.toFixed(1) : v.toFixed(2));
const n = (v: number) => v.toLocaleString("en-US");
const reduced = () => document.documentElement.dataset.motion === "reduced";

function MetricTable({ metrics }: { metrics: MetricResult[] }) {
  return (
    <div className="table-wrap"><table className="table">
      <thead><tr><th>Metric</th><th>Baseline</th><th>Canary</th><th>Change</th><th>Limit</th><th>p-value</th><th>Verdict</th><th>Why</th></tr></thead>
      <tbody>{metrics.map((m) => (
        <tr key={m.name}>
          <td className="mono small">{LABEL[m.name] ?? m.name}{m.critical && <span className="crit" title="critical metric"> ★</span>}</td>
          <td className="mono">{fmt(m.baseline)} <span className="muted small">{m.unit}</span></td>
          <td className="mono">{fmt(m.canary)} <span className="muted small">{m.unit}</span></td>
          <td className={`mono ${m.verdict === "FAIL" ? "bad" : m.improved ? "good" : ""}`}>{m.change_pct > 0 ? "+" : ""}{m.change_pct.toFixed(1)}%</td>
          <td className="mono muted">±{m.tolerance_pct}%</td>
          <td className="mono">{m.p_value < 0.001 ? m.p_value.toExponential(1) : m.p_value.toFixed(3)}</td>
          <td><VerdictTag v={m.verdict} /></td>
          <td className="small wrap">{m.reason}</td>
        </tr>))}
      </tbody>
    </table></div>
  );
}

function DegradationBars({ metrics }: { metrics: MetricResult[] }) {
  return (
    <div className="dbars">
      {metrics.map((m) => {
        const max = Math.max(m.tolerance_pct * 2.5, 10);
        const val = Math.max(-max, Math.min(max, m.degradation_pct));
        const left = 50 + (Math.min(val, 0) / max) * 50;
        const width = (Math.abs(val) / max) * 50;
        return (
          <div key={m.name} className="dbar">
            <span className="dbar__name mono small">{LABEL[m.name] ?? m.name}</span>
            <div className="dbar__track">
              <span className="dbar__zero" />
              <span className="dbar__limit" style={{ left: `${50 + (m.tolerance_pct / max) * 50}%` }} title={`limit +${m.tolerance_pct}%`} />
              <span className={`dbar__fill dbar__fill--${m.verdict.toLowerCase()}`} style={{ left: `${left}%`, width: `${width}%` }} />
            </div>
            <span className={`mono small ${m.verdict === "FAIL" ? "bad" : ""}`}>{m.degradation_pct > 0 ? "+" : ""}{m.degradation_pct.toFixed(1)}%</span>
          </div>
        );
      })}
      <p className="muted small">Bar = how much worse the canary is (right) or better (left). Dashed line = allowed tolerance.</p>
    </div>
  );
}

function RolloutTrack({ sim, cursorMin }: { sim: Simulation; cursorMin: number }) {
  const steps = sim.steps_planned;
  const byWeight = new Map(sim.timeline.map((s) => [s.weight, s]));
  const live = [...sim.timeline].reverse().find((s) => s.start_min <= cursorMin) ?? sim.timeline[0];
  const doneSteps = sim.timeline.filter((s) => s.end_min <= cursorMin + 1e-6);
  const finished = cursorMin >= sim.duration_min - 1e-6;
  const weight = finished && sim.decision === "ROLLBACK" ? 0 : live.weight;
  return (
    <div className="track" aria-label="Rollout progress">
      <div className="track__bar">
        <span className={`track__fill ${finished && sim.decision === "ROLLBACK" ? "track__fill--rb" : ""}`} style={{ width: `${weight}%` }} />
        {steps.map((w, idx) => {
          const st = byWeight.get(w);
          const done = st && doneSteps.includes(st);
          const cls = !st ? "skipped" : done ? st.decision.toLowerCase() : st === live ? "live" : "todo";
          return <span key={w} className={`track__node track__node--${cls} ${idx % 2 ? "track__node--alt" : ""}`} style={{ left: `${w}%` }} title={`${w}%${st && done ? ` · ${st.decision}` : ""}`}><b>{w}%</b></span>;
        })}
      </div>
      <div className="track__meta">
        <span><Timer size={13} /> t = {cursorMin.toFixed(1)} / {sim.duration_min} min</span>
        <span>canary traffic <b className="mono">{weight}%</b></span>
        <span>{finished ? <DecisionPill d={sim.decision} /> : <span className="live-dot">analysing step {live.step}…</span>}</span>
      </div>
    </div>
  );
}

function SimulationView({ id, sim }: { id: number; sim: Simulation }) {
  const toast = useToast();
  const total = sim.series.error_rate.length;
  const [cursor, setCursor] = useState(reduced() ? total : 0);
  const [playKey, setPlayKey] = useState(0);
  const [service, setService] = useState("checkout");
  const [argo, setArgo] = useState<string | null>(null);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => {
    if (reduced()) return;
    let i = 0;
    timer.current = window.setInterval(() => {
      i += 1;
      setCursor(i);
      if (i >= total) window.clearInterval(timer.current);
    }, Math.max(40, Math.min(110, 5200 / total)));
    return () => window.clearInterval(timer.current);
  }, [playKey, total]);
  const skip = () => { window.clearInterval(timer.current); setCursor(total); };

  const cursorMin = cursor >= total ? sim.duration_min : sim.series.error_rate[Math.max(0, cursor - 1)]?.t ?? 0;
  const finished = cursor >= total;
  const labels = useMemo(() => sim.series.error_rate.map((p) => `${p.t.toFixed(1)}m`), [sim]);
  const imp = sim.impact;
  const last = sim.timeline[sim.timeline.length - 1].analyses.slice(-1)[0];

  const exportArgo = async () => {
    try {
      setArgo(await api.argo(id, service));
    } catch (e) {
      toast.push({ tone: "error", title: "Export failed", body: (e as Error).message });
    }
  };
  const copyMd = async () => {
    try {
      await navigator.clipboard.writeText(await api.markdown(id));
      toast.push({ tone: "success", title: "Markdown copied", body: "Paste into a PR, issue or Slack." });
    } catch (e) {
      toast.push({ tone: "error", title: "Could not copy", body: (e as Error).message });
    }
  };

  return (
    <div className="stack-lg">
      <section className={`card verdictcard verdictcard--${sim.decision.toLowerCase()}`}>
        <div className="verdictcard__main">
          <p className="eyebrow">Simulated rollout · seed {sim.seed} · {sim.window_min}-min analysis windows</p>
          <h2 className="runtitle">{sim.scenario.title}</h2>
          <p className="muted">{sim.scenario.story}</p>
          <RolloutTrack sim={sim} cursorMin={cursorMin} />
          <div className="chips">
            <button className="btn" onClick={() => { setCursor(0); setPlayKey((k) => k + 1); }}><RotateCcw size={14} /> Replay</button>
            {!finished && <button className="btn" onClick={skip}><FastForward size={14} /> Skip to result</button>}
            <button className="btn" onClick={copyMd}><Copy size={14} /> Markdown</button>
            <button className="btn" onClick={() => downloadText(`canarylens-run-${id}.json`, JSON.stringify(sim, null, 2))}><Download size={14} /> JSON</button>
          </div>
        </div>
        <div className={`resultbox ${finished ? "resultbox--on" : ""}`}>
          {finished ? <>
            <DecisionPill d={sim.decision} size="lg" />
            <p className="resultbox__text">{DECISION_TEXT[sim.decision]}</p>
            <p className="muted small">{sim.decision === "ROLLBACK" ? `stopped at ${sim.stopped_at_weight}% traffic after ${sim.duration_min} min` : `reached 100% after ${sim.duration_min} min`}</p>
            <p className="muted small">final score {last.score}/100</p>
          </> : <><Skeleton h={36} w={150} /><p className="muted small">judging every analysis window…</p></>}
        </div>
      </section>

      <section className="grid grid--metrics">
        {sim.metrics.map((m) => {
          const pts = sim.series[m.name];
          const base = sim.baseline_reference[m.name];
          const lo = m.kind === "rate" ? 0 : Math.min(...pts.map((p) => Math.min(p.baseline, p.canary))) * 0.85;
          return (
            <Card key={m.name}>
              <CardHead title={<>{LABEL[m.name]}{m.critical && <span className="crit" title="critical metric"> ★</span>}</>} sub={`${m.unit} · tolerance ${Math.round(m.tolerance * 100)}% · ${m.direction} is better`} />
              <LineChart ariaLabel={`${m.name} baseline vs canary`} height={170} labels={labels}
                yFormat={(v) => fmt(v)} yMin={lo}
                thresholds={[{ value: base * (1 + m.tolerance), label: "limit", color: "var(--red)" }]}
                series={[
                  { name: "baseline", color: "#2dd4bf", values: pts.map((p, i) => (i < cursor ? p.baseline : null)) },
                  { name: "canary", color: "#ffd60a", values: pts.map((p, i) => (i < cursor ? p.canary : null)), area: true },
                ]} />
            </Card>
          );
        })}
        <Card className="impactcard">
          <CardHead icon={<ShieldAlert size={17} />} title="Blast radius" sub="Simulated · expected values from the scenario model" />
          {sim.decision === "ROLLBACK" && imp.bigbang_degraded_requests ? (
            <div className="impact">
              <div className="impact__row"><span>With CanaryLens</span><div className="impact__bar"><i style={{ width: `${Math.max(1.5, (imp.degraded_requests / imp.bigbang_degraded_requests) * 100)}%` }} /></div><b className="mono">{n(imp.degraded_requests)}</b></div>
              <div className="impact__row"><span>Big-bang deploy</span><div className="impact__bar impact__bar--bad"><i style={{ width: "100%" }} /></div><b className="mono">{n(imp.bigbang_degraded_requests)}</b></div>
              <p className="muted small">degraded requests over the same {sim.duration_min} min · <b className="good">{Math.round((1 - imp.degraded_requests / imp.bigbang_degraded_requests) * 100)}% fewer users hurt</b>
                {imp.bigbang_excess_failed_requests ? <> · extra failed requests {n(imp.excess_failed_requests)} vs {n(imp.bigbang_excess_failed_requests)}</> : null}</p>
            </div>
          ) : (
            <p className="muted small">No regression in this scenario — {n(imp.requests_on_canary)} requests were served by the canary while it was being verified.</p>
          )}
        </Card>
      </section>

      <Card>
        <CardHead icon={<Sigma size={17} />} title="Analysis per step" sub="Mann-Whitney U per metric · extended windows are shown as attempt 2" />
        <div className="stack-sm">
          {sim.timeline.map((st) => (
            <Expandable key={st.step} defaultOpen={st.decision !== "PROMOTE"}
              title={<><span className="stepbadge">{st.weight}%</span> Step {st.step} <DecisionPill d={st.decision} />{st.extended && <span className="muted small">extended window</span>}</>}
              meta={<span className="mono small">{st.start_min}–{st.end_min} min · score {st.analyses.slice(-1)[0].score}</span>}>
              {st.analyses.map((a, i) => (
                <div key={i} className="stack-sm">
                  {st.analyses.length > 1 && <p className="eyebrow">Attempt {i + 1} · {a.decision}</p>}
                  <ul className="reasons">{a.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
                  <MetricTable metrics={a.metrics} />
                </div>
              ))}
            </Expandable>
          ))}
        </div>
      </Card>

      <Card>
        <CardHead icon={<FileCode2 size={17} />} title="Export to Argo Rollouts" sub="Rollout steps + AnalysisTemplate with Prometheus queries · thresholds = baseline × (1 + tolerance)"
          actions={<div className="chips">
            <label className="field field--inline"><span>service</span><input value={service} onChange={(e) => setService(e.target.value)} maxLength={52} /></label>
            <button className="btn btn--primary" onClick={exportArgo}>Generate YAML</button>
          </div>} />
        {argo ? <>
          <JsonBlock label="rollout.yaml" value={argo} />
          <button className="btn" onClick={() => downloadText(`${service}-rollout.yaml`, argo, "text/yaml")}><Download size={14} /> Download</button>
        </> : <p className="muted small">Generates manifests you can review and apply to a cluster running the Argo Rollouts controller.</p>}
      </Card>
    </div>
  );
}

function JudgementView({ id, j }: { id: number; j: Judgement }) {
  const toast = useToast();
  const copyMd = async () => {
    try {
      await navigator.clipboard.writeText(await api.markdown(id));
      toast.push({ tone: "success", title: "Markdown copied" });
    } catch (e) {
      toast.push({ tone: "error", title: "Could not copy", body: (e as Error).message });
    }
  };
  return (
    <div className="stack-lg">
      <section className={`card verdictcard verdictcard--${j.decision.toLowerCase()}`}>
        <div className="verdictcard__main">
          <p className="eyebrow">Canary judgement · α = {j.policy.alpha}</p>
          <div className="verdictcard__row"><DecisionPill d={j.decision} size="lg" /><span className="verdictcard__text">{DECISION_TEXT[j.decision]}</span></div>
          <ul className="reasons">{j.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
          <div className="chips"><button className="btn" onClick={copyMd}><Copy size={14} /> Markdown</button>
            <button className="btn" onClick={() => downloadText(`canarylens-judgement-${id}.json`, JSON.stringify(j, null, 2))}><Download size={14} /> JSON</button></div>
        </div>
        <div className="resultbox resultbox--on"><Gauge size={22} /><p className="scorebig">{j.score}<small>/100</small></p><p className="muted small">promote ≥ {j.policy.pass_score} · hold ≥ {j.policy.marginal_score}</p></div>
      </section>
      <Card><CardHead title="How much worse is the canary?" /><DegradationBars metrics={j.metrics} /></Card>
      <Card><CardHead icon={<Sigma size={17} />} title="Metric details" sub="Mann-Whitney U (two-sided) · ★ = critical metric" /><MetricTable metrics={j.metrics} /></Card>
    </div>
  );
}

export default function RunPage() {
  const { query } = useRoute();
  const id = Number(query.get("id"));
  const run = useAsync((sig) => (id ? api.run(id, sig) : Promise.resolve(null)), [id]);
  if (!id) return <EmptyState title="No run selected"><a href="#/simulate">Run a simulation</a> or <a href="#/judge">judge your own data</a>.</EmptyState>;
  if (run.error) return <ErrorState error={run.error} onRetry={run.reload} />;
  if (!run.data) return <div className="stack"><Skeleton h={220} /><Skeleton h={300} /></div>;
  const r = run.data;
  return (
    <div className="stack-lg">
      <PageHeader eyebrow={`Run #${r.id} · ${r.kind}`} title={r.name} description={<>created {ago(r.created_at)}{r.kind === "simulation" && " · synthetic telemetry from a seeded model, not production data"}</>}
        actions={<a className="btn" href={r.kind === "simulation" ? "#/simulate" : "#/judge"}>New {r.kind === "simulation" ? "simulation" : "judgement"}</a>} />
      {r.kind === "simulation" ? <SimulationView key={r.id} id={r.id} sim={r.result as Simulation} /> : <JudgementView id={r.id} j={r.result as Judgement} />}
    </div>
  );
}

