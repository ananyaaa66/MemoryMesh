export type SourceKind = "monitoring" | "config" | "human" | "chat" | "document" | "unknown";
export type MemoryStatus = "current" | "historical" | "disputed" | "stale" | "rejected";
export type DecisionAction = "CREATE" | "REPLACE" | "MODIFY" | "COEXIST" | "REJECT" | "DISPUTED";

export interface HealthResponse {
  status: string;
  version: string;
  llm_provider: string;
  llm_model: string;
  database: string;
  counts: {
    entities: number;
    memories: number;
    current: number;
    historical: number;
    stale: number;
    disputed: number;
    rejected: number;
    sources: number;
    dependencies: number;
    contradictions: number;
    decisions: number;
    events: number;
  };
}

export interface GraphNode {
  id: string;
  node_type: "entity" | "memory";
  label: string;
  entity_type?: string;
  aliases?: string[];
  entity_id?: string;
  entity_name?: string;
  attribute?: string;
  value?: unknown;
  value_text?: string;
  status?: MemoryStatus;
  confidence?: number;
  context?: Record<string, string>;
  source_name?: string;
  source_kind?: SourceKind;
  source_trust?: number;
  valid_from?: string;
  valid_to?: string | null;
  recorded_at?: string;
  superseded_at?: string | null;
  stale_reason?: string | null;
  decision_id?: string | null;
  x?: number;
  y?: number;
}

export interface GraphEdge {
  id: string;
  source: string | GraphNode;
  target: string | GraphNode;
  kind: "belongs_to" | "dependency" | "contradiction" | "supersedes";
  dep_kind?: string;
  inferred?: boolean;
  status?: string;
  strength?: number;
  reason?: string;
  resolved?: boolean;
}

export interface GraphResponse {
  nodes: GraphNode[];
  edges: GraphEdge[];
  timeline_bounds: {
    min_at: string | null;
    max_at: string | null;
  };
}

export interface DecisionSummary {
  id: string;
  action: DecisionAction;
  reason: string;
  rule_id: string;
  rule_path: "rule" | "llm";
  score_breakdown: Record<string, unknown>;
  rule_trace: Array<{
    rule_id: string;
    name?: string;
    passed?: boolean;
    matched?: boolean;
    detail?: string;
    note?: string;
  }>;
  target_memory_id: string | null;
  created_at: string;
}

export interface MemorySummary {
  id: string;
  entity_id: string;
  entity_name: string;
  attribute: string;
  value: unknown;
  value_text: string;
  status: MemoryStatus;
  confidence: number;
  confidence_breakdown: Record<string, unknown>;
  context: Record<string, string>;
  valid_from: string;
  valid_to: string | null;
  recorded_at: string;
  superseded_at: string | null;
  source_id: string;
  source_name: string;
  source_kind: SourceKind;
  source_trust: number;
  supersedes_id: string | null;
  decision_id: string | null;
  stale_reason: string | null;
}

export interface IngestResponse {
  claim: {
    subject: string;
    attribute: string;
    value: unknown;
    value_text: string | null;
    context: Record<string, string>;
    source: string;
    source_kind: SourceKind;
  };
  decision: DecisionSummary;
  primary_memory: MemorySummary | null;
  affected_memories: MemorySummary[];
  stale_memories: MemorySummary[];
  inferred_dependencies_created: string[];
}

export interface MemoryInspectorPayload {
  memory: {
    id: string;
    entity_id: string;
    entity_name: string;
    entity_type: string;
    attribute: string;
    value: unknown;
    value_text: string;
    status: MemoryStatus;
    confidence: number;
    effective_confidence: number;
    confidence_math: {
      stored_confidence: number;
      effective_confidence: number;
      steps: Array<{ label: string; value: number; delta?: number }>;
    };
    context: Record<string, string>;
    valid_from: string;
    valid_to: string | null;
    recorded_at: string;
    superseded_at: string | null;
    stale_reason: string | null;
    supersedes_id: string | null;
  };
  source: {
    id: string;
    name: string;
    kind: SourceKind;
    trust: number;
    notes: string | null;
  };
  decision: DecisionSummary | null;
  dependencies_out: Array<{
    id: string;
    from_memory_id: string;
    to_memory_id: string;
    kind: string;
    strength: number;
    inferred: boolean;
    status: string;
  }>;
  dependencies_in: Array<{
    id: string;
    from_memory_id: string;
    to_memory_id: string;
    kind: string;
    strength: number;
    inferred: boolean;
    status: string;
  }>;
  contradictions: Array<{
    id: string;
    memory_a: string;
    memory_b: string;
    reason: string;
    resolved: boolean;
  }>;
  history_chain: Array<{
    id: string;
    value_text: string;
    status: MemoryStatus;
    valid_from: string;
    valid_to: string | null;
    source_name: string;
    confidence: number;
  }>;
}

export interface QueryResponse {
  question: string;
  intent: {
    entity: string | null;
    attribute: string | null;
    as_of: string | null;
    known_at: string | null;
    context: Record<string, string>;
    query_kind: string;
  };
  answer: string;
  supporting_memory_ids: string[];
  supporting_memories: MemorySummary[];
  warnings: string[];
  why_chain: Array<{
    memory_id: string;
    entity_name: string;
    attribute: string;
    value_text: string;
    source_name: string;
    source_trust: number;
    decision_id: string | null;
    action: string | null;
    rule_id: string | null;
    rule_path: string | null;
    reason: string | null;
  }>;
  retrieval_method: string;
}

export interface BenchmarkSystemMetrics {
  system: string;
  total_cases: number;
  decision_accuracy: number;
  stale_answer_rate: number;
  contradiction_precision: number;
  contradiction_recall: number;
  dependency_staleness_recall: number;
  time_travel_accuracy: number;
  avg_latency_ms: number;
  llm_calls_per_100_facts: number;
}

export interface BenchmarkResults {
  generated_at: string;
  provider: string;
  total_cases: number;
  systems: BenchmarkSystemMetrics[];
  by_category: Array<{
    category: string;
    count: number;
    memorymesh_accuracy: number;
    b1_naive_accuracy: number;
    b2_lww_accuracy: number;
  }>;
  case_results: Array<{
    id: string;
    category: string;
    passed: boolean;
    expected_decisions: string[];
    actual_decisions: string[];
    expected_answer: string;
    actual_answer: string;
    expected_stale_count: number;
    actual_stale_count: number;
    diff_note?: string;
  }>;
}
