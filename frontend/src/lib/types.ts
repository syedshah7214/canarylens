export type Decision = "PROMOTE" | "HOLD" | "ROLLBACK";
export type Verdict = "PASS" | "MARGINAL" | "FAIL";

export interface MetricResult {
  name: string; unit: string; kind: string; direction: "lower" | "higher"; critical: boolean;
  verdict: Verdict; reason: string; baseline: number; canary: number; baseline_p95: number; canary_p95: number;
  change_pct: number; degradation_pct: number; p_value: number; prob_superiority: number;
  ci_low: number; ci_high: number; n_baseline: number; n_canary: number; tolerance_pct: number; improved: boolean;
}
export interface Judgement { decision: Decision; score: number; reasons: string[]; metrics: MetricResult[]; policy: Policy }
export interface Policy { alpha: number; pass_score: number; marginal_score: number }
export interface MetricSpec { name: string; unit: string; direction: string; kind: string; tolerance: number; min_effect: number; critical: boolean; weight: number }
export interface Step { step: number; weight: number; start_min: number; end_min: number; extended: boolean; decision: Decision; analyses: Judgement[] }
export interface Point { t: number; weight: number; baseline: number; canary: number }
export interface Simulation {
  scenario: { name: string; title: string; story: string; expected: Decision };
  decision: Decision; stopped_at_weight: number | null; reached_weight: number; duration_min: number;
  steps_planned: number[]; window_min: number; seed: number; timeline: Step[]; series: Record<string, Point[]>;
  metrics: MetricSpec[];
  impact: { requests_on_canary: number; excess_failed_requests: number; degraded_requests: number; bigbang_excess_failed_requests: number | null; bigbang_degraded_requests: number | null; model: string };
  baseline_reference: Record<string, number>; policy: Policy; simulated: true;
}
export interface RunSummary { id: number; kind: "simulation" | "judgement"; name: string; decision: Decision; score: number | null; reached: number | null; metrics: number; created_at: string }
export type AnalysisSummary = RunSummary;
export interface Run<T = Simulation | Judgement> { id: number; kind: "simulation" | "judgement"; name: string; created_at: string; result: T }
export interface Page<T> { total: number; limit: number; offset: number; items: T[] }
export interface Scenario { name: string; title: string; story: string; expected: Decision }
export interface Stats { runs: number; promote: number; hold: number; rollback: number; simulations: number; judgements: number; degraded_requests_avoided_simulated: number }
export interface JudgeInput { name?: string; note?: string; policy?: Partial<Policy>; metrics: (Partial<MetricSpec> & { name: string; baseline: number[]; canary: number[] })[] }
