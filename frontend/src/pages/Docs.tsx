import { BookOpen, ExternalLink, GitBranch, Sigma, Terminal } from "lucide-react";
import { Card, CardHead, JsonBlock, PageHeader } from "../components/ui";
import { API_BASE } from "../lib/api";

const ACTION = `# .github/workflows/canary-gate.yml — after a load test wrote metrics.json
- name: CanaryLens gate
  uses: syedshah7214/canarylens@main
  with:
    metrics-file: metrics.json   # baseline vs canary samples
# exit 0 = PROMOTE · 1 = ROLLBACK · 3 = HOLD`;

export default function Docs() {
  return (
    <div className="stack-lg">
      <PageHeader eyebrow="How it works" title="Statistics, not gut feeling"
        description="Why a canary needs a statistical test, how CanaryLens scores a release, and how to run the same gate in CI or in Kubernetes."
        actions={<a className="btn" href={`${API_BASE}/docs`} target="_blank" rel="noreferrer">API docs <ExternalLink size={13} /></a>} />
      <section className="grid grid--2">
        <Card>
          <CardHead icon={<Sigma size={17} />} title="Per metric" />
          <ul className="reasons">
            <li><b>Mann-Whitney U</b> (two-sided, tie-corrected) compares the baseline and canary samples. It does not assume a normal distribution, which matters for skewed latency data. The implementation matches SciPy to 9 decimal places in the tests.</li>
            <li><b>Degradation</b> = relative change in the bad direction (e.g. +20 % latency).</li>
            <li><b>FAIL</b> = significant (p &lt; α) <i>and</i> worse than the tolerance <i>and</i> above the absolute noise floor.</li>
            <li><b>MARGINAL</b> = worse than the tolerance but not significant yet, or significant and over half the tolerance.</li>
          </ul>
        </Card>
        <Card>
          <CardHead icon={<BookOpen size={17} />} title="Per step" />
          <ul className="reasons">
            <li><b>Score</b> = weighted share of metrics that pass (marginal counts half).</li>
            <li>A FAIL on a <b>critical</b> metric (error rate, p95 latency) forces the score to 0.</li>
            <li><b>PROMOTE</b> if score ≥ 85 and nothing failed · <b>HOLD</b> if ≥ 60 · else <b>ROLLBACK</b>.</li>
            <li>HOLD extends the analysis window once; still unsure → roll back (conservative).</li>
            <li>Across 400 seeded simulations (80 seeds × 5 scenarios) 397 reached the expected outcome; the 3 misses are false alarms in the deliberately noisy scenario.</li>
          </ul>
        </Card>
      </section>
      <section className="grid grid--2">
        <Card>
          <CardHead icon={<Terminal size={17} />} title="CLI" />
          <JsonBlock label="shell" value={`cd backend\npython -m canarylens judge canarylens/examples/checkout-v2-regression.json\npython -m canarylens simulate error-spike-under-load --steps 5,10,25,50,100\npython -m canarylens scenarios`} />
          <p className="muted small">Exit codes: 0 PROMOTE · 1 ROLLBACK · 3 HOLD · 2 invalid input — so a pipeline can stop or continue on its own.</p>
        </Card>
        <Card>
          <CardHead icon={<GitBranch size={17} />} title="GitHub Action & Argo Rollouts" />
          <JsonBlock label="yaml" value={ACTION} />
          <p className="muted small">Every run can be exported as an Argo Rollouts <code>Rollout</code> (setWeight / pause steps) plus an <code>AnalysisTemplate</code> with Prometheus queries, so the same thresholds run inside Kubernetes.</p>
        </Card>
      </section>
    </div>
  );
}
