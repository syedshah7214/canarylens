import { ArrowRight, FlaskConical, History, Play, Scale } from "lucide-react";
import { useState } from "react";
import { useToast } from "../components/Toasts";
import { Card, CardHead, DecisionPill, EmptyState, ErrorState, Pagination, Skeleton, Stat } from "../components/ui";
import { api } from "../lib/api";
import { ago } from "../lib/format";
import { useAsync } from "../lib/hooks";
import { navigate } from "../lib/router";
import { useStatus } from "../lib/status";

const FLOW: [string, string][] = [
  ["Deploy canary", "new version next to the baseline"], ["Shift traffic", "5% → 10% → 25% → 50% → 100%"],
  ["Measure", "errors · p50/p95 latency · CPU · memory"], ["Judge", "Mann-Whitney U + tolerance per metric"],
  ["Decide", "PROMOTE · HOLD · ROLLBACK"],
];
const QUICK = [
  ["error-spike-under-load", "Bug that only shows under load"], ["latency-regression", "Latency regression"],
  ["memory-leak", "Slow memory leak"], ["noisy-but-fine", "Noisy but harmless"], ["healthy-release", "Healthy release"],
];

export default function Overview() {
  const { tick, bump } = useStatus();
  const toast = useToast();
  const [offset, setOffset] = useState(0);
  const [running, setRunning] = useState<string | null>(null);
  const stats = useAsync((sig) => api.stats(sig), [tick]);
  const hist = useAsync((sig) => api.runs(8, offset, sig), [tick, offset]);

  const quick = async (scenario: string) => {
    setRunning(scenario);
    try {
      const r = await api.simulate({ scenario, seed: 42, steps: [5, 10, 25, 50, 100], window_min: 5, policy: { alpha: 0.05, pass_score: 85, marginal_score: 60 } });
      bump();
      navigate(`/run?id=${r.id}`);
    } catch (e) {
      toast.push({ tone: "error", title: "Simulation failed", body: (e as Error).message });
    } finally {
      setRunning(null);
    }
  };

  return (
    <div className="stack-lg">
      <section className="hero hero--canary">
        <div className="hero__copy">
          <p className="eyebrow">Progressive delivery · statistical canary analysis</p>
          <h1>Ship to <span className="grad">5% first.</span><br />Let the data decide.</h1>
          <p className="hero__lede">CanaryLens compares a new version (the <b>canary</b>) against the current one (the <b>baseline</b>) with a
            <b> Mann-Whitney U test</b> after every traffic step, and decides to <b>promote</b>, <b>hold</b> or <b>roll back</b> —
            the same idea Netflix and Google use in Kayenta, with an export to <b>Argo Rollouts</b>.</p>
          <div className="chips">
            <button className="btn btn--primary" onClick={() => quick("error-spike-under-load")} disabled={!!running}><Play size={15} />{running === "error-spike-under-load" ? "Simulating…" : "Watch a canary catch a bug"}</button>
            <a className="btn" href="#/judge"><Scale size={15} /> Judge your own metrics</a>
          </div>
        </div>
        <Card className="flowcard">
          <CardHead title="The loop" sub="Runs after every analysis window" />
          <ol className="vflow">{FLOW.map(([a, b], i) => <li key={a} className={i === 3 ? "vflow__gate" : ""}><span className="vflow__n">{i + 1}</span><span><b>{a}</b><small className="mono">{b}</small></span></li>)}</ol>
        </Card>
      </section>

      <section className="grid grid--4" aria-label="History statistics">
        {!stats.data ? Array.from({ length: 4 }, (_, i) => <Card key={i}><Skeleton h={50} /></Card>) : <>
          <Card><Stat label="Analyses run" value={stats.data.runs} hint={`${stats.data.simulations} simulated · ${stats.data.judgements} on your data`} /></Card>
          <Card><Stat label="Promoted" value={stats.data.promote} tone="ok" hint="canary was as good or better" /></Card>
          <Card><Stat label="Rolled back" value={stats.data.rollback} tone={stats.data.rollback ? "bad" : undefined} hint={`${stats.data.hold} held for more data`} /></Card>
          <Card><Stat label="Degraded requests avoided" value={stats.data.degraded_requests_avoided_simulated.toLocaleString("en-US")} tone="warn" hint="simulated · vs big-bang deploys" /></Card>
        </>}
      </section>
      {stats.error && <ErrorState error={stats.error} onRetry={stats.reload} />}

      <section className="grid grid--split">
        <Card>
          <CardHead icon={<History size={17} />} title="Recent analyses" sub="Stored locally by your CanaryLens API" />
          {hist.error ? <ErrorState error={hist.error} onRetry={hist.reload} /> : !hist.data ? <Skeleton h={240} /> : hist.data.total === 0 ? (
            <EmptyState title="Nothing analysed yet">Start a simulation or judge your own data.</EmptyState>
          ) : <>
            <div className="table-wrap"><table className="table table--rows">
              <thead><tr><th>#</th><th>Run</th><th>Decision</th><th>Score</th><th>Reached</th><th>When</th></tr></thead>
              <tbody>{hist.data.items.map((r) => (
                <tr key={r.id} className="clickable" tabIndex={0} onClick={() => navigate(`/run?id=${r.id}`)} onKeyDown={(e) => { if (e.key === "Enter") navigate(`/run?id=${r.id}`); }}>
                  <td className="mono muted">{r.id}</td>
                  <td>{r.name} <span className="srcdot">{r.kind === "simulation" ? "simulated" : "your data"}</span></td>
                  <td><DecisionPill d={r.decision} /></td>
                  <td className="mono">{r.score ?? "—"}</td>
                  <td className="mono">{r.reached ? `${r.reached}%` : "—"}</td>
                  <td className="muted small">{ago(r.created_at)}</td>
                </tr>))}</tbody>
            </table></div>
            <Pagination total={hist.data.total} limit={hist.data.limit} offset={hist.data.offset} onChange={setOffset} />
          </>}
        </Card>
        <Card>
          <CardHead icon={<FlaskConical size={17} />} title="Try a scenario" sub="Seeded, reproducible simulations" />
          <div className="stack-sm">
            {QUICK.map(([s, label]) => (
              <button key={s} className="samplerow" onClick={() => quick(s)} disabled={!!running}><Play size={13} />{label}{running === s ? <span className="muted small"> running…</span> : <ArrowRight size={13} className="samplerow__go" />}</button>
            ))}
          </div>
        </Card>
      </section>
    </div>
  );
}
