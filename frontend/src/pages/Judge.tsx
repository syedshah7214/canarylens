import { FileJson, Play, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { useToast } from "../components/Toasts";
import { Card, CardHead, PageHeader, Select } from "../components/ui";
import { api } from "../lib/api";
import { titleCase } from "../lib/format";
import { useAsync } from "../lib/hooks";
import { navigate } from "../lib/router";
import { useStatus } from "../lib/status";
import type { JudgeInput } from "../lib/types";

const SKELETON = `{
  "name": "checkout v2.5.0",
  "policy": { "alpha": 0.05 },
  "metrics": [
    { "name": "latency_p95", "unit": "ms", "direction": "lower", "kind": "latency",
      "tolerance": 0.10, "critical": true,
      "baseline": [301, 297, 310, 305, 299, 312, 296, 303],
      "canary":   [356, 349, 361, 352, 358, 347, 360, 355] }
  ]
}`;

export default function Judge() {
  const { bump } = useStatus();
  const toast = useToast();
  const examples = useAsync((sig) => api.examples(sig), []);
  const [text, setText] = useState(SKELETON);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const load = async (name: string) => {
    if (!name) return;
    try { setText(JSON.stringify(await api.example(name), null, 1)); setError(null); }
    catch (e) { setError((e as Error).message); }
  };
  const onFile = (f: File | undefined) => {
    if (!f) return;
    if (f.size > 5_000_000) { setError("File is larger than 5 MB."); return; }
    f.text().then((t) => { setText(t); setError(null); }).catch(() => setError("Could not read the file."));
  };
  const run = async () => {
    setBusy(true); setError(null);
    try {
      let doc: JudgeInput;
      try { doc = JSON.parse(text) as JudgeInput; } catch { throw new Error("That is not valid JSON."); }
      if (!doc || !Array.isArray(doc.metrics)) throw new Error('Expected an object with a "metrics" array.');
      const res = await api.judge({ name: (doc.name ?? "manual analysis").slice(0, 120), metrics: doc.metrics, policy: doc.policy ?? {} });
      bump();
      toast.push({ tone: res.result.decision === "PROMOTE" ? "success" : res.result.decision === "HOLD" ? "warn" : "error", title: `${res.name}: ${res.result.decision}`, body: `score ${res.result.score}/100` });
      navigate(`/run?id=${res.id}`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="stack-lg">
      <PageHeader eyebrow="Judge your data" title="Is the canary worse than the baseline?"
        description="Paste samples from Prometheus, Datadog, a k6 load test or any tool — one number per interval for the baseline and the canary. CanaryLens runs a Mann-Whitney U test per metric and gives a PROMOTE / HOLD / ROLLBACK decision." />
      <section className="grid grid--lab">
        <Card>
          <CardHead icon={<FileJson size={17} />} title="Input format" />
          <ul className="reasons small">
            <li><code>direction</code>: <code>lower</code> (latency, errors) or <code>higher</code> (throughput) is better</li>
            <li><code>tolerance</code>: allowed relative degradation, e.g. <code>0.10</code> = 10 %</li>
            <li><code>min_effect</code>: absolute noise floor — smaller changes are ignored</li>
            <li><code>critical: true</code>: a failure forces ROLLBACK</li>
            <li><code>kind: "rate"</code> compares means, others compare medians</li>
            <li>At least 5 samples per side, up to 20,000; up to 30 metrics</li>
          </ul>
          <Select label="Load an example (synthetic data)" value="" onChange={(v) => void load(v)}
            options={[{ value: "", label: "Choose an example…" }, ...(examples.data ?? []).map((e) => ({ value: e, label: titleCase(e) }))]} />
          <button className="btn" onClick={() => fileRef.current?.click()}><Upload size={14} /> Open JSON file</button>
          <input ref={fileRef} type="file" accept=".json,application/json" hidden onChange={(e) => onFile(e.target.files?.[0])} />
          <p className="muted small">The same file works with the CLI: <code>python -m canarylens judge metrics.json</code></p>
        </Card>
        <Card>
          <CardHead title="metrics.json" />
          <label className="field"><span className="sr-only">Metrics JSON</span>
            <textarea className="codearea codearea--tall" value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} aria-label="Metrics JSON" /></label>
          {error && <p className="formerror" role="alert">{error}</p>}
          <button className="btn btn--primary btn--block" onClick={() => void run()} disabled={busy}><Play size={15} />{busy ? "Judging…" : "Judge canary"}</button>
        </Card>
      </section>
    </div>
  );
}
