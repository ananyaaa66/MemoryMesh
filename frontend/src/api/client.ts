import type {
  BenchmarkResults,
  DecisionSummary,
  GraphResponse,
  HealthResponse,
  IngestResponse,
  MemoryInspectorPayload,
  QueryResponse,
  SourceKind,
} from "./types";

export const API_BASE = import.meta.env.VITE_API_URL || "/api";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    ...init,
  });
  if (!resp.ok) {
    const detail = await resp.text();
    throw new Error(`API ${resp.status}: ${detail}`);
  }
  return (await resp.json()) as T;
}

export const api = {
  health: () => request<HealthResponse>("/health"),

  graph: (params: {
    as_of?: string | null;
    known_at?: string | null;
    status?: string | null;
    entity?: string | null;
    source?: string | null;
    context?: string | null;
    include_rejected?: boolean;
  }) => {
    const qs = new URLSearchParams();
    if (params.as_of) qs.set("as_of", params.as_of);
    if (params.known_at) qs.set("known_at", params.known_at);
    if (params.status) qs.set("status", params.status);
    if (params.entity) qs.set("entity", params.entity);
    if (params.source) qs.set("source", params.source);
    if (params.context) qs.set("context", params.context);
    if (params.include_rejected) qs.set("include_rejected", "true");
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<GraphResponse>(`/graph${suffix}`);
  },

  ingest: (payload: {
    text?: string;
    claim?: Record<string, unknown>;
    source: string;
    source_kind?: SourceKind;
    context?: Record<string, string>;
    valid_from?: string;
  }) =>
    request<IngestResponse>("/ingest", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  memoryDetail: (id: string) => request<MemoryInspectorPayload>(`/memories/${id}`),

  reverifyMemory: (id: string) =>
    request(`/memories/${id}/reverify`, { method: "POST" }),

  query: (payload: {
    question: string;
    as_of?: string | null;
    known_at?: string | null;
    context?: Record<string, string>;
  }) =>
    request<QueryResponse>("/query", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  decisions: (limit = 40) => request<DecisionSummary[]>(`/decisions?limit=${limit}`),

  decisionTrace: (id: string) => request<DecisionSummary & { incoming_claim: Record<string, unknown> }>(`/decisions/${id}/trace`),

  createDependency: (payload: { from_memory_id: string; to_memory_id: string; kind?: string }) =>
    request<{ id: string }>("/dependencies", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  confirmDependency: (id: string) =>
    request(`/dependencies/${id}/confirm`, { method: "POST" }),

  dismissDependency: (id: string) =>
    request(`/dependencies/${id}/dismiss`, { method: "POST" }),

  demoLoad: () => request<{ status: string; summary: Record<string, number> }>("/demo/load", { method: "POST" }),

  demoReset: () => request<{ status: string }>("/demo/reset", { method: "POST" }),

  benchmarkResults: () => request<BenchmarkResults>("/benchmark/results"),

  benchmarkRun: () => request<BenchmarkResults>("/benchmark/run", { method: "POST" }),
};
