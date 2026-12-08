import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Cpu, GitCommit, XCircle } from "lucide-react";
import { api } from "../api/client";
import { useMeshStore } from "../store/useMeshStore";

export function WhyStepperTab() {
  const { selectedDecisionId } = useMeshStore();

  const { data, isLoading } = useQuery({
    queryKey: ["decision-trace", selectedDecisionId],
    queryFn: () => api.decisionTrace(selectedDecisionId!),
    enabled: Boolean(selectedDecisionId),
  });

  if (!selectedDecisionId) {
    return (
      <div className="p-6 text-center text-xs text-slate-400 space-y-2">
        <p className="font-medium text-slate-300">No decision selected</p>
        <p>Click any decision in the Live Decision Feed on the left (or click "Inspect Creating Decision" from the Inspector) to view the rule/LLM evaluation trace.</p>
      </div>
    );
  }

  if (isLoading || !data) {
    return (
      <div className="p-4 space-y-3 animate-pulse">
        <div className="h-12 bg-slate-800 rounded" />
        <div className="h-24 bg-slate-800/70 rounded" />
      </div>
    );
  }

  return (
    <div className="p-4 space-y-4 text-xs overflow-y-auto h-full">
      <div className="p-3 rounded-xl bg-slate-900/80 border border-slate-800 space-y-1.5">
        <div className="flex items-center justify-between">
          <span className="font-mono font-semibold text-sm text-[#C4B5FD]">{data.action}</span>
          <span className="px-2 py-0.5 rounded bg-slate-800 font-mono text-[10px] text-slate-300 flex items-center gap-1">
            {data.rule_path === "llm" && <Cpu className="w-3 h-3 text-[#7C5CFF]" />}
            {data.rule_id} · {data.rule_path.toUpperCase()}
          </span>
        </div>
        <p className="text-slate-200 leading-relaxed">{data.reason}</p>
      </div>

      {/* Incoming Claim */}
      <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800 space-y-1">
        <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
          Step 1 · Extracted Claim
        </div>
        <pre className="text-[11px] font-mono text-slate-300 bg-slate-950/80 p-2 rounded overflow-x-auto">
          {JSON.stringify(data.incoming_claim, null, 2)}
        </pre>
      </div>

      {/* Vertical Rule Trace Stepper */}
      <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2.5">
        <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
          Step 2 · Rules Evaluated
        </div>
        <div className="space-y-2 border-l border-slate-700 ml-2 pl-3">
          {(data.rule_trace || []).map((step, idx) => {
            const ok = Boolean(step.passed ?? step.matched);
            return (
              <div key={idx} className="relative space-y-0.5">
                <span className="absolute -left-[19px] top-0.5 bg-[#0B0F1A]">
                  {ok ? (
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                  ) : (
                    <XCircle className="w-3.5 h-3.5 text-slate-600" />
                  )}
                </span>
                <div className="font-mono text-[11px] text-slate-200">
                  {step.rule_id} {step.name ? `· ${step.name}` : ""}
                </div>
                <p className="text-[11px] text-slate-400">{step.detail || step.note}</p>
              </div>
            );
          })}
          <div className="relative space-y-0.5">
            <span className="absolute -left-[19px] top-0.5 bg-[#0B0F1A]">
              <GitCommit className="w-3.5 h-3.5 text-[#7C5CFF]" />
            </span>
            <div className="font-mono text-[11px] text-[#C4B5FD]">
              Final Action: {data.action}
            </div>
          </div>
        </div>
      </div>

      {/* Score Breakdown */}
      {Object.keys(data.score_breakdown || {}).length > 0 && (
        <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800 space-y-1.5">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            Score Breakdown
          </div>
          {Object.entries(data.score_breakdown).map(([k, v]) => (
            <div key={k} className="flex items-center justify-between font-mono text-[11px]">
              <span className="text-slate-400">{k}</span>
              <span className="text-slate-200">{typeof v === "object" ? JSON.stringify(v) : String(v)}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
