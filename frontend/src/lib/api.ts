import type { JudgeInput, Judgement, Page, Policy, Run, RunSummary, Scenario, Simulation, Stats } from "./types";

export const API_BASE = ((import.meta.env.VITE_API_URL as string | undefined) ?? "").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(message: string, readonly status: number | null) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init: RequestInit & { timeoutMs?: number } = {}): Promise<T> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), init.timeoutMs ?? 15_000);
  init.signal?.addEventListener("abort", () => ctrl.abort());
  try {
    const res = await fetch(`${API_BASE}${path}`, { ...init, signal: ctrl.signal, headers: { Accept: "application/json", ...(init.body ? { "Content-Type": "application/json" } : {}) } });
    const text = await res.text();
    let data: unknown = text;
    try { data = text ? JSON.parse(text) : null; } catch { /* plain text */ }
    if (!res.ok) {
      const detail = (data as { detail?: unknown })?.detail;
      if (typeof detail === "string") throw new ApiError(detail, res.status);
      if (Array.isArray(detail)) throw new ApiError(detail.map((d: { msg?: string }) => d.msg).join("; "), res.status);
      if ([502, 503, 504].includes(res.status)) throw new ApiError("API unreachable — is the CanaryLens API running on port 8300?", res.status);
      throw new ApiError(`API responded ${res.status}`, res.status);
    }
    return data as T;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (init.signal?.aborted) throw err;
    throw new ApiError("API unreachable — is the CanaryLens API running on port 8300?", null);
  } finally {
    clearTimeout(timer);
  }
}

export const api = {
  health: (signal?: AbortSignal) => request<{ status: string; version: string; scenarios: number }>("/health", { signal, timeoutMs: 4000 }),
  scenarios: (signal?: AbortSignal) => request<Scenario[]>("/api/v1/scenarios", { signal }),
  examples: (signal?: AbortSignal) => request<string[]>("/api/v1/examples", { signal }),
  example: (name: string, signal?: AbortSignal) => request<JudgeInput>(`/api/v1/examples/${encodeURIComponent(name)}`, { signal }),
  stats: (signal?: AbortSignal) => request<Stats>("/api/v1/stats", { signal }),
  runs: (limit: number, offset: number, signal?: AbortSignal) => request<Page<RunSummary>>(`/api/v1/runs?limit=${limit}&offset=${offset}`, { signal }),
  run: (id: number, signal?: AbortSignal) => request<Run>(`/api/v1/runs/${id}`, { signal }),
  markdown: (id: number) => request<string>(`/api/v1/runs/${id}/markdown`),
  argo: (id: number, service: string) => request<string>(`/api/v1/runs/${id}/argo?service=${encodeURIComponent(service)}`),
  simulate: (body: { scenario: string; seed: number; steps: number[]; window_min: number; policy: Policy }) =>
    request<{ id: number; name: string; result: Simulation }>("/api/v1/simulate", { method: "POST", body: JSON.stringify(body), timeoutMs: 30_000 }),
  judge: (body: { name: string; metrics: JudgeInput["metrics"]; policy: Partial<Policy> }) =>
    request<{ id: number; name: string; result: Judgement }>("/api/v1/judge", { method: "POST", body: JSON.stringify(body), timeoutMs: 30_000 }),
};
