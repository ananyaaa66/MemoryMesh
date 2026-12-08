import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ChevronDown, ChevronRight, Play, RefreshCw, Trophy } from "lucide-react";
import { api } from "../api/client";

export function BenchmarkView() {
  const queryClient = useQueryClient();
  const [expandedCase, setExpandedCase] = useState<string | null>(null);
  const [showOnlyFailed, setShowOnlyFailed] = useState(false);

  const { data, isLoading } = useQuery({
    queryKey: ["benchmark-results"],
    queryFn: api.benchmarkResults,
  });

  const runMut = useMutation({
    mutationFn: api.benchmarkRun,
    onSuccess: (res) => {
      queryClient.setQueryData(["benchmark-results"], res);
    },
  });

  if (isLoading || !data) {
    return (
      <div className="flex-1 flex items-center justify-center text-xs font-mono text-slate-400">
        <RefreshCw className="w-4 h-4 animate-spin mr-2 text-[#7C5CFF]" />
        Running 60-case evaluation suite...
      </div>
    );
  }

  const mm = data.systems[0];
  const cases = showOnlyFailed ? data.case_results.filter((c) => !c.passed) : data.case_results;

  return (
    <div className="flex-1 overflow-y-auto p-6 space-y-6 mesh-bg-grid">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-100 flex items-center gap-2">
            <Trophy className="w-5 h-5 text-[#7C5CFF]" />
            Conflict Resolution Benchmark ({data.total_cases} Cases)
          </h1>
          <p className="text-xs text-slate-400 mt-1">
            Quantitative evaluation comparing MemoryMesh against B1 (Naive Append + Embeddings) and B2 (Latest-Write-Wins).
          </p>
        </div>

        <button
          type="button"
          onClick={() => runMut.mutate()}
          disabled={runMut.isPending}
          className="flex items-center gap-2 px-4 py-2 rounded-lg bg-[#7C5CFF] hover:bg-[#6A48F5] disabled:opacity-60 text-white text-xs font-medium shadow-[0_0_20px_rgba(124,92,255,0.35)]"
        >
          {runMut.isPending ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5 fill-current" />}
          {runMut.isPending ? "Running 60 Cases..." : "Run Benchmark"}
        </button>
      </div>

      {/* Hero Metric Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-6 gap-3">
        {[
          { label: "Decision Accuracy", val: `${mm.decision_accuracy}%`, accent: "text-emerald-400" },
          { label: "Stale-Answer Rate", val: `${mm.stale_answer_rate}%`, accent: "text-[#C4B5FD]" },
          { label: "Contradiction Recall", val: `${mm.contradiction_recall}%`, accent: "text-orange-300" },
          { label: "Dep Staleness Recall", val: `${mm.dependency_staleness_recall}%`, accent: "text-amber-300" },
          { label: "Avg Latency", val: `${mm.avg_latency_ms} ms`, accent: "text-sky-300" },
          { label: "LLM Calls / 100 Facts", val: `${mm.llm_calls_per_100_facts}`, accent: "text-slate-200" },
        ].map((card) => (
          <div key={card.label} className="glass-panel rounded-xl p-3.5 border border-slate-800 space-y-1">
            <div className="text-[11px] text-slate-400">{card.label}</div>
            <div className={`text-2xl font-bold font-mono ${card.accent}`}>{card.val}</div>
          </div>
        ))}
      </div>

      {/* Side-by-Side Comparison Table */}
      <div className="glass-panel rounded-xl border border-slate-800 overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 text-xs font-semibold text-slate-200">
          System Comparison
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="bg-slate-900/80 text-slate-400 font-mono text-[11px]">
              <tr>
                <th className="px-4 py-2.5">System</th>
                <th className="px-4 py-2.5">Decision Acc</th>
                <th className="px-4 py-2.5">Stale-Answer Rate</th>
                <th className="px-4 py-2.5">Contradiction P/R</th>
                <th className="px-4 py-2.5">Dep Recall</th>
                <th className="px-4 py-2.5">Time-Travel Acc</th>
                <th className="px-4 py-2.5">Latency</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80 font-mono">
              {data.systems.map((sys) => (
                <tr key={sys.system} className={sys.system === "MemoryMesh" ? "bg-[#7C5CFF]/10" : ""}>
                  <td className="px-4 py-2.5 font-sans font-semibold text-slate-100">{sys.system}</td>
                  <td className="px-4 py-2.5 text-emerald-300">{sys.decision_accuracy}%</td>
                  <td className="px-4 py-2.5 text-amber-300">{sys.stale_answer_rate}%</td>
                  <td className="px-4 py-2.5 text-slate-300">
                    {sys.contradiction_precision}% / {sys.contradiction_recall}%
                  </td>
                  <td className="px-4 py-2.5 text-slate-300">{sys.dependency_staleness_recall}%</td>
                  <td className="px-4 py-2.5 text-slate-300">{sys.time_travel_accuracy}%</td>
                  <td className="px-4 py-2.5 text-slate-400">{sys.avg_latency_ms} ms</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Category Chart */}
      <div className="glass-panel rounded-xl border border-slate-800 p-4 space-y-3">
        <div className="text-xs font-semibold text-slate-200">Accuracy by Scenario Category (%)</div>
        <div className="h-72">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data.by_category}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
              <XAxis dataKey="category" stroke="#94A3B8" fontSize={10} angle={-15} textAnchor="end" height={55} />
              <YAxis stroke="#94A3B8" fontSize={11} domain={[0, 100]} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0F172A",
                  borderColor: "rgba(124,92,255,0.4)",
                  fontSize: "12px",
                  color: "#F1F5F9",
                }}
              />
              <Legend wrapperStyle={{ fontSize: "11px" }} />
              <Bar dataKey="memorymesh_accuracy" name="MemoryMesh" fill="#7C5CFF" radius={[4, 4, 0, 0]} />
              <Bar dataKey="b2_lww_accuracy" name="B2: Latest-Write-Wins" fill="#10B981" radius={[4, 4, 0, 0]} />
              <Bar dataKey="b1_naive_accuracy" name="B1: Naive Append" fill="#64748B" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Expandable Case Breakdown */}
      <div className="glass-panel rounded-xl border border-slate-800 overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
          <span className="text-xs font-semibold text-slate-200">Case-by-Case Results ({cases.length})</span>
          <label className="flex items-center gap-1.5 text-[11px] text-slate-400 cursor-pointer">
            <input
              type="checkbox"
              checked={showOnlyFailed}
              onChange={(e) => setShowOnlyFailed(e.target.checked)}
              className="accent-[#7C5CFF]"
            />
            Failed cases only
          </label>
        </div>
        <div className="divide-y divide-slate-800/80 max-h-80 overflow-y-auto">
          {cases.map((c) => {
            const open = expandedCase === c.id;
            return (
              <div key={c.id} className="text-xs">
                <button
                  type="button"
                  onClick={() => setExpandedCase(open ? null : c.id)}
                  className="w-full px-4 py-2 flex items-center justify-between hover:bg-slate-900/60"
                >
                  <div className="flex items-center gap-2.5 font-mono">
                    {open ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
                    <span className={c.passed ? "text-emerald-400" : "text-rose-400"}>
                      {c.passed ? "PASS" : "FAIL"}
                    </span>
                    <span className="text-slate-200">{c.id}</span>
                    <span className="text-slate-500">{c.category}</span>
                  </div>
                  <span className="font-mono text-[11px] text-slate-400">
                    {c.actual_decisions.join(" → ")}
                  </span>
                </button>
                {open && (
                  <div className="px-10 pb-3 text-[11px] font-mono text-slate-400 space-y-1">
                    <div>Expected decisions: {c.expected_decisions.join(", ")} | Actual: {c.actual_decisions.join(", ")}</div>
                    <div>Expected answer: {c.expected_answer} | Actual: {c.actual_answer}</div>
                    <div>Stale count: expected {c.expected_stale_count}, actual {c.actual_stale_count}</div>
                    {c.diff_note && <div className="text-rose-300">Diff: {c.diff_note}</div>}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
