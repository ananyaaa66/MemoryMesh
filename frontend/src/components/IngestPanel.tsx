import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { Plus, Send, Shield, Sparkles, Tag, X, Zap } from "lucide-react";
import { api } from "../api/client";
import type { DecisionAction, SourceKind } from "../api/types";
import { useMeshStore } from "../store/useMeshStore";

const SOURCES: Array<{ kind: SourceKind; label: string; defaultName: string; trust: number }> = [
  { kind: "monitoring", label: "Monitoring", defaultName: "Fleet Monitor", trust: 0.95 },
  { kind: "config", label: "Config", defaultName: "Terraform Config", trust: 0.95 },
  { kind: "document", label: "Docs", defaultName: "Architecture Runbook", trust: 0.85 },
  { kind: "human", label: "Engineer", defaultName: "Alice (Staff SRE)", trust: 0.75 },
  { kind: "chat", label: "Chat", defaultName: "Slack #ops-random", trust: 0.55 },
];

const QUICK_SCENARIOS: Array<{
  label: string;
  text: string;
  source: string;
  sourceKind: SourceKind;
  context: Record<string, string>;
}> = [
  {
    label: "1. Replace → 3.13",
    text: "Server A migrated to Python 3.13",
    source: "Fleet Monitor",
    sourceKind: "monitoring",
    context: { env: "prod" },
  },
  {
    label: "2. Weak Chat (Reject)",
    text: "Server A is on Python 3.9",
    source: "Slack #ops-random",
    sourceKind: "chat",
    context: { env: "prod" },
  },
  {
    label: "3. Coexist QA Env",
    text: "Server A uses Python 3.11 in qa",
    source: "Terraform Config",
    sourceKind: "config",
    context: { env: "qa" },
  },
  {
    label: "4. Corroborate (R1)",
    text: "Server A uses Python 3.12",
    source: "Fleet Monitor",
    sourceKind: "monitoring",
    context: { env: "prod" },
  },
  {
    label: "5. Refine → 3.12.4",
    text: "Server A uses Python 3.12.4",
    source: "Terraform Config",
    sourceKind: "config",
    context: { env: "prod" },
  },
  {
    label: "6. Tie Dispute",
    text: "Cache Cluster uses Redis 7.2",
    source: "Bob (Backend Lead)",
    sourceKind: "human",
    context: { env: "prod" },
  },
];

const ACTION_BADGE: Record<DecisionAction, string> = {
  CREATE: "bg-emerald-500/15 text-emerald-300 border-emerald-500/40",
  REPLACE: "bg-[#7C5CFF]/20 text-[#C4B5FD] border-[#7C5CFF]/50",
  MODIFY: "bg-sky-500/15 text-sky-300 border-sky-500/40",
  COEXIST: "bg-teal-500/15 text-teal-300 border-teal-500/40",
  REJECT: "bg-rose-500/15 text-rose-300 border-rose-500/40",
  DISPUTED: "bg-orange-500/15 text-orange-300 border-orange-500/40",
};

export function IngestPanel() {
  const queryClient = useQueryClient();
  const { setSelectedDecisionId, setSelectedMemoryId, pushToast, triggerNodeAnimation } = useMeshStore();

  const [text, setText] = useState("");
  const [selectedSource, setSelectedSource] = useState(SOURCES[3]);
  const [ctxTags, setCtxTags] = useState<Array<{ key: string; value: string }>>([{ key: "env", value: "prod" }]);
  const [newKey, setNewKey] = useState("");
  const [newVal, setNewVal] = useState("");
  const [validFrom, setValidFrom] = useState("");

  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "/" && document.activeElement?.tagName !== "INPUT" && document.activeElement?.tagName !== "TEXTAREA") {
        e.preventDefault();
        textareaRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const { data: decisions = [] } = useQuery({
    queryKey: ["decisions"],
    queryFn: () => api.decisions(30),
  });

  const ingestMutation = useMutation({
    mutationFn: api.ingest,
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["graph"] });
      queryClient.invalidateQueries({ queryKey: ["health"] });
      queryClient.invalidateQueries({ queryKey: ["decisions"] });

      setSelectedDecisionId(res.decision.id);
      if (res.primary_memory) {
        setSelectedMemoryId(res.primary_memory.id);
        if (res.decision.action === "REPLACE") {
          triggerNodeAnimation(res.primary_memory.id, "replace_new");
        } else if (res.decision.action === "REJECT") {
          triggerNodeAnimation(res.primary_memory.id, "reject");
        } else if (res.decision.action === "DISPUTED") {
          triggerNodeAnimation(res.primary_memory.id, "dispute");
        }
      }
      res.stale_memories.forEach((m, idx) => {
        window.setTimeout(() => triggerNodeAnimation(m.id, "ripple"), idx * 280);
      });

      pushToast({
        title: `${res.decision.action} (${res.decision.rule_id})`,
        detail: res.stale_memories.length
          ? `${res.decision.reason} Marked ${res.stale_memories.length} dependent(s) STALE.`
          : res.decision.reason,
        action: res.decision.action,
      });
      setText("");
    },
    onError: (err) => {
      pushToast({
        title: "Ingestion error",
        detail: err instanceof Error ? err.message : "Failed to ingest",
        action: "INFO",
      });
    },
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!text.trim()) return;
    const context = Object.fromEntries(ctxTags.filter((t) => t.key.trim()).map((t) => [t.key.trim(), t.value.trim()]));
    ingestMutation.mutate({
      text: text.trim(),
      source: selectedSource.defaultName,
      source_kind: selectedSource.kind,
      context,
      valid_from: validFrom ? new Date(validFrom).toISOString() : undefined,
    });
  };

  const addTag = () => {
    if (!newKey.trim() || !newVal.trim()) return;
    setCtxTags((prev) => [...prev.filter((t) => t.key !== newKey.trim()), { key: newKey.trim(), value: newVal.trim() }]);
    setNewKey("");
    setNewVal("");
  };

  return (
    <aside className="w-[340px] shrink-0 glass-panel border-r border-slate-800/80 flex flex-col h-full overflow-hidden">
      {/* Ingest Form */}
      <div className="p-4 border-b border-slate-800/80 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
            <Sparkles className="w-3.5 h-3.5 text-[#7C5CFF]" />
            Teach MemoryMesh
          </h2>
          <kbd className="text-[10px] font-mono text-slate-500 bg-slate-900 px-1.5 py-0.5 rounded border border-slate-800">
            /
          </kbd>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3">
          <textarea
            ref={textareaRef}
            rows={3}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="e.g. Server A migrated to Python 3.12&#10;or: Deploy Script requires Python 3.10"
            className="w-full bg-slate-950/80 border border-slate-700/70 focus:border-[#7C5CFF] rounded-lg p-2.5 text-xs text-slate-100 placeholder:text-slate-500 outline-none resize-none transition-colors"
          />

          {/* Source Chips + Trust Meter */}
          <div>
            <div className="flex items-center justify-between text-[11px] text-slate-400 mb-1.5">
              <span className="flex items-center gap-1">
                <Shield className="w-3 h-3 text-[#7C5CFF]" />
                Source
              </span>
              <span className="font-mono text-slate-300">trust {selectedSource.trust.toFixed(2)}</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {SOURCES.map((src) => {
                const active = selectedSource.kind === src.kind;
                return (
                  <button
                    type="button"
                    key={src.kind}
                    onClick={() => setSelectedSource(src)}
                    className={`px-2 py-1 rounded-md text-[11px] font-medium border transition-all ${
                      active
                        ? "bg-[#7C5CFF]/20 border-[#7C5CFF] text-white shadow-[0_0_10px_rgba(124,92,255,0.25)]"
                        : "bg-slate-900/70 border-slate-800 text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {src.label}
                  </button>
                );
              })}
            </div>
            <div className="mt-1.5 h-1 rounded-full bg-slate-800 overflow-hidden">
              <div
                className="h-full bg-gradient-to-r from-[#7C5CFF] to-emerald-400 transition-all duration-300"
                style={{ width: `${selectedSource.trust * 100}%` }}
              />
            </div>
          </div>

          {/* Context Tags */}
          <div>
            <div className="flex items-center gap-1 text-[11px] text-slate-400 mb-1">
              <Tag className="w-3 h-3" />
              Context Tags
            </div>
            <div className="flex flex-wrap gap-1 mb-1.5">
              {ctxTags.map((tag) => (
                <span
                  key={tag.key}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-800/90 border border-slate-700 text-[11px] font-mono text-slate-300"
                >
                  {tag.key}={tag.value}
                  <button
                    type="button"
                    onClick={() => setCtxTags((prev) => prev.filter((t) => t.key !== tag.key))}
                    className="text-slate-500 hover:text-rose-400"
                  >
                    <X className="w-2.5 h-2.5" />
                  </button>
                </span>
              ))}
            </div>
            <div className="flex gap-1">
              <input
                value={newKey}
                onChange={(e) => setNewKey(e.target.value)}
                placeholder="key"
                className="w-20 bg-slate-950/70 border border-slate-800 rounded px-2 py-1 text-[11px] font-mono text-slate-200 outline-none focus:border-[#7C5CFF]"
              />
              <input
                value={newVal}
                onChange={(e) => setNewVal(e.target.value)}
                placeholder="value"
                className="flex-1 bg-slate-950/70 border border-slate-800 rounded px-2 py-1 text-[11px] font-mono text-slate-200 outline-none focus:border-[#7C5CFF]"
              />
              <button
                type="button"
                onClick={addTag}
                className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[11px]"
              >
                <Plus className="w-3 h-3" />
              </button>
            </div>
          </div>

          {/* Optional Effective Date + Submit */}
          <div className="flex items-center gap-2">
            <input
              type="date"
              value={validFrom}
              onChange={(e) => setValidFrom(e.target.value)}
              title="Optional valid_from date"
              className="w-32 bg-slate-950/70 border border-slate-800 rounded-lg px-2 py-1.5 text-[11px] font-mono text-slate-300 outline-none focus:border-[#7C5CFF]"
            />
            <button
              type="submit"
              disabled={ingestMutation.isPending || !text.trim()}
              className="flex-1 flex items-center justify-center gap-1.5 bg-[#7C5CFF] hover:bg-[#6A48F5] disabled:opacity-50 text-white font-medium text-xs py-2 rounded-lg transition-all shadow-[0_0_18px_rgba(124,92,255,0.3)]"
            >
              <Send className="w-3.5 h-3.5" />
              {ingestMutation.isPending ? "Resolving..." : "Ingest Fact"}
            </button>
          </div>
        </form>

        {/* Quick Scenarios */}
        <div>
          <div className="text-[11px] text-slate-400 mb-1.5 flex items-center gap-1">
            <Zap className="w-3 h-3 text-amber-400" />
            Quick Conflict Scenarios
          </div>
          <div className="grid grid-cols-2 gap-1.5">
            {QUICK_SCENARIOS.map((sc) => (
              <button
                key={sc.label}
                type="button"
                onClick={() =>
                  ingestMutation.mutate({
                    text: sc.text,
                    source: sc.source,
                    source_kind: sc.sourceKind,
                    context: sc.context,
                  })
                }
                className="text-left px-2 py-1.5 rounded-md bg-slate-900/80 hover:bg-slate-800 border border-slate-800 hover:border-[#7C5CFF]/50 text-[11px] text-slate-300 truncate transition-colors"
                title={sc.text}
              >
                {sc.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Live Decision Feed */}
      <div className="flex-1 overflow-y-auto p-3 space-y-2">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 px-1">
          Live Decision Feed ({decisions.length})
        </div>
        <AnimatePresence initial={false}>
          {decisions.map((dec) => (
            <motion.button
              key={dec.id}
              initial={{ opacity: 0, y: -8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.2 }}
              onClick={() => {
                setSelectedDecisionId(dec.id);
                if (dec.target_memory_id) setSelectedMemoryId(dec.target_memory_id);
              }}
              className="w-full text-left p-2.5 rounded-lg bg-slate-900/70 hover:bg-slate-800/80 border border-slate-800/90 hover:border-[#7C5CFF]/50 transition-all space-y-1.5"
            >
              <div className="flex items-center justify-between gap-2">
                <span className={`px-2 py-0.5 rounded text-[10px] font-mono font-semibold border ${ACTION_BADGE[dec.action]}`}>
                  {dec.action}
                </span>
                <span className="text-[10px] font-mono text-slate-400">
                  {dec.rule_id} · {dec.rule_path.toUpperCase()}
                </span>
              </div>
              <p className="text-[11px] text-slate-300 line-clamp-2 leading-relaxed">{dec.reason}</p>
            </motion.button>
          ))}
        </AnimatePresence>
      </div>
    </aside>
  );
}
