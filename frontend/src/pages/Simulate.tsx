import { FlaskConical, Play, SlidersHorizontal } from "lucide-react";
import { useState } from "react";
import { useToast } from "../components/Toasts";
import { Card, CardHead, DecisionPill, ErrorState, PageHeader, Segmented, Select, Skeleton } from "../components/ui";
import { api } from "../lib/api";
import { useAsync } from "../lib/hooks";
import { navigate, useRoute } from "../lib/router";
import { useStatus } from "../lib/status";

const PLANS = { "5,10,25,50,100": "5 → 10 → 25 → 50 → 100", "1,5,25,100": "1 → 5 → 25 → 100", "10,50,100": "10 → 50 → 100", "25,100": "25 → 100 (aggressive)" } as const;
type Plan = keyof typeof PLANS;

export default function Simulate() {
  const { query } = useRoute();
  const { bump } = useStatus();
  const toast = useToast();
  const scenarios = useAsync((sig) => api.scenarios(sig), []);
  const [pick, setPick] = useState(query.get("scenario") ?? "error-spike-under-load");
  const [plan, setPlan] = useState<Plan>("5,10,25,50,100");
  const [windowMin, setWindowMin] = useState(5);
  const [seed, setSeed] = useState(42);
  const [alpha, setAlpha] = useState("0.05");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async () => {
    setBusy(true); setError(null);
    try {
      const res = await api.simulate({ scenario: pick, seed, steps: plan.split(",").map(Number), window_min: windowMin, policy: { alpha: Number(alpha), pass_score: 85, marginal_score: 60 } });
      bump();
      toast.push({ tone: res.result.decision === "PROMOTE" ? "success" : res.result.decision === "HOLD" ? "warn" : "error", title: `${res.result.scenario.title}: ${res.result.decision}`, body: "Replaying the rollout…" });
      navigate(`/run?id=${res.id}`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="stack-lg">
      <PageHeader eyebrow="Rollout simulator" title="Watch a canary get judged, step by step"
        description="Pick a failure mode, choose how traffic is shifted, and CanaryLens generates seeded telemetry for a baseline and a canary, runs a statistical test after every window and decides to promote, hold or roll back." />
      <section className="grid grid--lab">
        <Card>
          <CardHead icon={<FlaskConical size={17} />} title="Scenario" sub="Each one models a real production failure mode" />
          {scenarios.error ? <ErrorState error={scenarios.error} onRetry={scenarios.reload} /> : !scenarios.data ? <Skeleton h={300} /> : (
            <div className="scenarios" role="radiogroup" aria-label="Scenarios">
              {scenarios.data.map((s) => (
                <button key={s.name} role="radio" aria-checked={pick === s.name} className={`scenario ${pick === s.name ? "on" : ""}`} onClick={() => setPick(s.name)}>
                  <span className="scenario__top"><b>{s.title}</b><span className="muted small">expected</span><DecisionPill d={s.expected} /></span>
                  <span className="muted small">{s.story}</span>
                </button>
              ))}
            </div>
          )}
        </Card>
        <Card>
          <CardHead icon={<SlidersHorizontal size={17} />} title="Rollout plan" />
          <div className="form">
            <Select label="Traffic steps (%)" value={plan} onChange={(v) => setPlan(v as Plan)} options={Object.entries(PLANS).map(([value, label]) => ({ value, label }))} />
            <div className="field"><span>Analysis window per step</span>
              <Segmented label="Window" value={windowMin} onChange={setWindowMin} options={[2, 5, 10].map((v) => ({ value: v, label: `${v} min` }))} /></div>
            <Select label="Significance level α" value={alpha} onChange={setAlpha} options={[{ value: "0.01", label: "0.01 (strict, fewer false alarms)" }, { value: "0.05", label: "0.05 (default)" }, { value: "0.1", label: "0.10 (sensitive)" }]} />
            <label className="field"><span>Random seed (same seed = same run)</span><input type="number" min={0} max={1000000} value={seed} onChange={(e) => setSeed(Math.max(0, Math.min(1_000_000, Number(e.target.value) || 0)))} /></label>
            <div className="legendbox">
              <p><span className="pill pill--promote pill--sm">PROMOTE</span> score ≥ 85 and no failing metric → next step</p>
              <p><span className="pill pill--hold pill--sm">HOLD</span> score ≥ 60 → collect one more window, then roll back if still unsure</p>
              <p><span className="pill pill--rollback pill--sm">ROLLBACK</span> a critical metric failed or score &lt; 60</p>
            </div>
            {error && <p className="formerror" role="alert">{error}</p>}
            <button className="btn btn--primary btn--block" onClick={() => void run()} disabled={busy}><Play size={15} />{busy ? "Simulating…" : "Start rollout"}</button>
            <p className="badge badge--demo">All telemetry here is synthetic (seeded). Use “Judge Your Data” for real numbers.</p>
          </div>
        </Card>
      </section>
    </div>
  );
}
