import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, CheckCircle2, Clock, GitBranch, ShieldCheck, X } from "lucide-react";
import { api } from "../api/client";
import { useMeshStore } from "../store/useMeshStore";

export function InspectorTab() {
  const queryClient = useQueryClient();
  const { selectedMemoryId, setSelectedMemoryId, setSelectedDecisionId, pushToast, triggerNodeAnimation } =
    useMeshStore();

  const { data, isLoading } = useQuery({
    queryKey: ["memory", selectedMemoryId],
    queryFn: () => api.memoryDetail(selectedMemoryId!),
    enabled: Boolean(selectedMemoryId),
  });

  const reverifyMut = useMutation({
    mutationFn: api.reverifyMemory,
    onSuccess: () => {
      if (selectedMemoryId) triggerNodeAnimation(selectedMemoryId, "reverify");
      queryClient.invalidateQueries();
      pushToast({ title: "Memory re-verified", detail: "Restored status to current.", action: "INFO" });
    },
  });

  const confirmDepMut = useMutation({
    mutationFn: api.confirmDependency,
    onSuccess: () => queryClient.invalidateQueries(),
  });

  const dismissDepMut = useMutation({
    mutationFn: api.dismissDependency,
    onSuccess: () => queryClient.invalidateQueries(),
  });

  if (!selectedMemoryId) {
    return (
      <div className="p-6 text-center text-xs text-slate-400 space-y-2">
        <p className="font-medium text-slate-300">No memory selected</p>
        <p>Click any memory node on the graph or a decision card to inspect its validity window, confidence math, dependencies, and history.</p>
      </div>
    );
  }

  if (isLoading || !data) {
    return (
      <div className="p-4 space-y-3 animate-pulse">
        <div className="h-5 bg-slate-800 rounded w-1/2" />
        <div className="h-20 bg-slate-800/70 rounded" />
        <div className="h-28 bg-slate-800/70 rounded" />
      </div>
    );
  }

  const { memory, source, decision, dependencies_in, dependencies_out, history_chain, contradictions } = data;
  const isStale = memory.status === "stale";

  return (
    <div className="p-4 space-y-4 text-xs overflow-y-auto h-full">
      {/* Header Card */}
      <div className="p-3 rounded-xl bg-slate-900/80 border border-slate-800 space-y-2">
        <div className="flex items-center justify-between gap-2">
          <span className="font-semibold text-slate-100 text-sm">{memory.entity_name}</span>
          <span
            className={`px-2 py-0.5 rounded text-[10px] font-mono uppercase font-semibold ${
              memory.status === "current"
                ? "bg-emerald-500/15 text-emerald-300 border border-emerald-500/40"
                : memory.status === "stale"
                  ? "bg-amber-500/15 text-amber-300 border border-amber-500/40"
                  : memory.status === "disputed"
                    ? "bg-orange-500/15 text-orange-300 border border-orange-500/40"
                    : memory.status === "rejected"
                      ? "bg-rose-500/15 text-rose-300 border border-rose-500/40"
                      : "bg-slate-700/40 text-slate-300 border border-slate-600"
            }`}
          >
            {memory.status}
          </span>
        </div>

        <div className="font-mono text-sm text-[#C4B5FD] bg-slate-950/70 px-2.5 py-1.5 rounded-lg border border-slate-800">
          {memory.attribute} = {memory.value_text}
        </div>

        {Object.keys(memory.context).length > 0 && (
          <div className="flex flex-wrap gap-1">
            {Object.entries(memory.context).map(([k, v]) => (
              <span key={k} className="px-2 py-0.5 rounded bg-slate-800 font-mono text-[10px] text-slate-300">
                {k}={String(v)}
              </span>
            ))}
          </div>
        )}

        {isStale && (
          <div className="p-2.5 rounded-lg bg-amber-500/10 border border-amber-500/40 text-amber-200 space-y-2">
            <div className="flex items-start gap-1.5">
              <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
              <span className="text-[11px]">{memory.stale_reason || "Upstream dependency changed."}</span>
            </div>
            <button
              type="button"
              onClick={() => reverifyMut.mutate(memory.id)}
              disabled={reverifyMut.isPending}
              className="w-full py-1 rounded bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/40 text-amber-200 text-[11px] font-medium flex items-center justify-center gap-1"
            >
              <CheckCircle2 className="w-3 h-3" />
              Re-verify as Current
            </button>
          </div>
        )}
      </div>

      {/* Bi-temporal Validity Bar */}
      <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
          <Clock className="w-3.5 h-3.5 text-[#7C5CFF]" />
          Bi-Temporal Windows
        </div>
        <div className="h-2 rounded-full bg-slate-800 overflow-hidden flex">
          <div
            className={`h-full ${memory.valid_to ? "w-2/3 bg-slate-500" : "w-full bg-emerald-500"}`}
          />
        </div>
        <div className="grid grid-cols-2 gap-2 text-[10px] font-mono text-slate-400">
          <div>
            <div className="text-slate-500">VALID FROM</div>
            <div className="text-slate-200">{memory.valid_from.slice(0, 16).replace("T", " ")}</div>
          </div>
          <div>
            <div className="text-slate-500">VALID TO</div>
            <div className="text-slate-200">{memory.valid_to ? memory.valid_to.slice(0, 16).replace("T", " ") : "still valid"}</div>
          </div>
          <div>
            <div className="text-slate-500">RECORDED AT</div>
            <div className="text-slate-300">{memory.recorded_at.slice(0, 16).replace("T", " ")}</div>
          </div>
          <div>
            <div className="text-slate-500">SUPERSEDED AT</div>
            <div className="text-slate-300">{memory.superseded_at ? memory.superseded_at.slice(0, 16).replace("T", " ") : "—"}</div>
          </div>
        </div>
      </div>

      {/* Provenance & Confidence Math */}
      <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2.5">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
            Confidence Math
          </span>
          <span className="font-mono text-sm font-semibold text-emerald-300">
            {(memory.effective_confidence * 100).toFixed(1)}%
          </span>
        </div>

        <div className="flex items-center justify-between text-[11px] text-slate-300">
          <span>{source.name} ({source.kind})</span>
          <span className="font-mono text-slate-400">trust {source.trust.toFixed(2)}</span>
        </div>
        <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
          <div className="h-full bg-[#7C5CFF]" style={{ width: `${source.trust * 100}%` }} />
        </div>

        <div className="space-y-1 pt-1 border-t border-slate-800/80">
          {memory.confidence_math.steps.map((step, i) => (
            <div key={i} className="flex items-center justify-between text-[11px] font-mono">
              <span className="text-slate-400 truncate pr-2">{step.label}</span>
              <span className={step.delta && step.delta < 0 ? "text-rose-400" : "text-emerald-300"}>
                {step.delta !== undefined ? (step.delta >= 0 ? `+${step.delta.toFixed(3)}` : step.delta.toFixed(3)) : step.value.toFixed(3)}
              </span>
            </div>
          ))}
        </div>
      </div>

      {/* Dependencies (In & Out) */}
      {(dependencies_in.length > 0 || dependencies_out.length > 0) && (
        <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
            <GitBranch className="w-3.5 h-3.5 text-[#7C5CFF]" />
            Dependencies
          </div>
          {[...dependencies_in, ...dependencies_out].map((dep) => (
            <div
              key={dep.id}
              className="flex items-center justify-between gap-2 p-2 rounded-lg bg-slate-950/70 border border-slate-800 text-[11px]"
            >
              <div className="min-w-0">
                <div className="font-mono text-slate-300 truncate">
                  {dep.from_memory_id === memory.id ? `→ affects ${dep.to_memory_id}` : `← requires ${dep.from_memory_id}`}
                </div>
                <div className="text-[10px] text-slate-500">
                  {dep.kind} · {dep.inferred ? "inferred" : "confirmed"} ({dep.status})
                </div>
              </div>
              {dep.status === "inferred" && (
                <div className="flex items-center gap-1 shrink-0">
                  <button
                    type="button"
                    onClick={() => confirmDepMut.mutate(dep.id)}
                    className="p-1 rounded bg-emerald-500/15 hover:bg-emerald-500/30 text-emerald-300"
                    title="Confirm inferred dependency"
                  >
                    <Check className="w-3 h-3" />
                  </button>
                  <button
                    type="button"
                    onClick={() => dismissDepMut.mutate(dep.id)}
                    className="p-1 rounded bg-rose-500/15 hover:bg-rose-500/30 text-rose-300"
                    title="Dismiss inferred dependency"
                  >
                    <X className="w-3 h-3" />
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Contradictions */}
      {contradictions.length > 0 && (
        <div className="p-3 rounded-xl bg-orange-500/10 border border-orange-500/30 space-y-1.5">
          <div className="text-[11px] font-semibold text-orange-300">Contradictions</div>
          {contradictions.map((c) => (
            <p key={c.id} className="text-[11px] text-orange-200/90">
              {c.reason}
            </p>
          ))}
        </div>
      )}

      {/* History Chain */}
      {history_chain.length > 0 && (
        <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            History Chain ({history_chain.length})
          </div>
          <div className="space-y-1.5">
            {history_chain.map((h) => (
              <button
                key={h.id}
                type="button"
                onClick={() => setSelectedMemoryId(h.id)}
                className={`w-full text-left p-2 rounded-lg border text-[11px] flex items-center justify-between ${
                  h.id === memory.id
                    ? "bg-[#7C5CFF]/15 border-[#7C5CFF]/50 text-white"
                    : "bg-slate-950/60 border-slate-800 text-slate-300 hover:border-slate-700"
                }`}
              >
                <span className="font-mono truncate">{h.value_text}</span>
                <span className="text-[10px] font-mono text-slate-400 ml-2">{h.status}</span>
              </button>
            ))}
          </div>
        </div>
      )}

      {decision && (
        <button
          type="button"
          onClick={() => setSelectedDecisionId(decision.id)}
          className="w-full py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-[#C4B5FD] font-medium"
        >
          Inspect Creating Decision ({decision.action} · {decision.rule_id}) →
        </button>
      )}
    </div>
  );
}
