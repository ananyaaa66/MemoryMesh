import { useCallback, useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { ChevronLeft, ChevronRight, Play, X } from "lucide-react";
import { api } from "../api/client";
import { useMeshStore } from "../store/useMeshStore";

interface DemoStep {
  title: string;
  caption: string;
  run?: () => Promise<void>;
}

export function DemoOverlay() {
  const queryClient = useQueryClient();
  const {
    demoMode,
    setDemoActive,
    setDemoStep,
    setSelectedMemoryId,
    setSelectedDecisionId,
    setActiveRightTab,
    setActiveRoute,
    setScrubberTs,
    setTimelineMode,
    setLastQueryResult,
    setHighlightedMemoryIds,
    triggerNodeAnimation,
    pushToast,
  } = useMeshStore();

  const [busy, setBusy] = useState(false);

  const steps: DemoStep[] = [
    {
      title: "1. Problem: Agents Remember, Facts Expire",
      caption: "Reset workspace and prepare a fresh memory graph for live conflict resolution.",
      run: async () => {
        setActiveRoute("workspace");
        setScrubberTs(null);
        await api.demoReset();
        await api.ingest({
          text: "Server A uses Python 3.10",
          source: "Terraform Config",
          source_kind: "config",
          context: { env: "prod" },
          valid_from: new Date(Date.now() - 30 * 86400_000).toISOString(),
        });
        await api.ingest({
          text: "Deploy Script requires Python 3.10",
          source: "Architecture Runbook",
          source_kind: "document",
          context: { env: "prod" },
          valid_from: new Date(Date.now() - 25 * 86400_000).toISOString(),
        });
      },
    },
    {
      title: "2. Replace: Server A Migrated to 3.12",
      caption: "Fleet Monitor reports Python 3.12. R3 supersedes 3.10 to historical and ripples staleness to Deploy Script.",
      run: async () => {
        const res = await api.ingest({
          text: "Server A migrated to Python 3.12",
          source: "Fleet Monitor",
          source_kind: "monitoring",
          context: { env: "prod" },
        });
        if (res.primary_memory) {
          setSelectedMemoryId(res.primary_memory.id);
          triggerNodeAnimation(res.primary_memory.id, "replace_new");
        }
        res.stale_memories.forEach((m) => triggerNodeAnimation(m.id, "ripple"));
        setSelectedDecisionId(res.decision.id);
      },
    },
    {
      title: "3. Trust Conflict: Weak Chat Rejected (R5)",
      caption: "Informal Slack message claims Server A is on 3.9 — R5 rejects low-trust claim without overwriting.",
      run: async () => {
        const res = await api.ingest({
          text: "Server A is on Python 3.9",
          source: "Slack #ops-random",
          source_kind: "chat",
          context: { env: "prod" },
        });
        if (res.primary_memory) triggerNodeAnimation(res.primary_memory.id, "reject");
        setSelectedDecisionId(res.decision.id);
        setActiveRightTab("why");
      },
    },
    {
      title: "4. Context Coexistence: Staging vs Prod (R2)",
      caption: "Staging runs Python 3.11 while Prod runs 3.12 — R2 splits cleanly on 'env' so both remain current.",
      run: async () => {
        const res = await api.ingest({
          text: "Staging runs Python 3.11",
          source: "Terraform Config",
          source_kind: "config",
        });
        if (res.primary_memory) setSelectedMemoryId(res.primary_memory.id);
      },
    },
    {
      title: "5. Tie Dispute: Concurrent DB Claims (R7)",
      caption: "Alice and Bob report PostgreSQL 15 vs 16 concurrently -> R7 marks both DISPUTED and logs a contradiction.",
      run: async () => {
        await api.ingest({
          text: "Primary DB uses PostgreSQL 15",
          source: "Alice (Staff SRE)",
          source_kind: "human",
          context: { env: "prod" },
        });
        const res2 = await api.ingest({
          text: "Primary DB uses PostgreSQL 16",
          source: "Bob (Backend Lead)",
          source_kind: "human",
          context: { env: "prod" },
        });
        if (res2.primary_memory) {
          triggerNodeAnimation(res2.primary_memory.id, "dispute");
          setSelectedMemoryId(res2.primary_memory.id);
        }
      },
    },
    {
      title: "6. Bi-Temporal Time Travel",
      caption: "Rewind the timeline 15 days back: Python 3.10 becomes active again at that point in time.",
      run: async () => {
        setTimelineMode("as_of");
        setScrubberTs(new Date(Date.now() - 15 * 86400_000).toISOString());
      },
    },
    {
      title: "7. Ask + Evidence & Staleness Warning",
      caption: "Return to Live and ask 'What is Server A running and can I trust it?' — surfaces evidence chips and downstream stale warning.",
      run: async () => {
        setScrubberTs(null);
        const q = await api.query({ question: "What is Server A running in prod and can I trust it?" });
        setLastQueryResult(q);
        setHighlightedMemoryIds(q.supporting_memory_ids);
        setActiveRightTab("ask");
      },
    },
    {
      title: "8. Quantitative Benchmark vs Baselines",
      caption: "Compare MemoryMesh across 60 conflict scenarios against Naive Append and Latest-Write-Wins.",
      run: async () => {
        setActiveRoute("benchmark");
      },
    },
  ];

  const executeStep = useCallback(
    async (index: number) => {
      if (index < 0 || index >= steps.length) return;
      setDemoStep(index);
      const step = steps[index];
      if (!step.run) return;
      setBusy(true);
      try {
        await step.run();
        await queryClient.invalidateQueries();
      } catch (err) {
        pushToast({
          title: "Demo step failed",
          detail: err instanceof Error ? err.message : "Error",
          action: "INFO",
        });
      } finally {
        setBusy(false);
      }
    },
    [queryClient, pushToast, setDemoStep]
  );

  useEffect(() => {
    if (!demoMode.active) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.code === "Space" && document.activeElement?.tagName !== "INPUT" && document.activeElement?.tagName !== "TEXTAREA") {
        e.preventDefault();
        executeStep(Math.min(demoMode.stepIndex + 1, steps.length - 1));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [demoMode.active, demoMode.stepIndex, executeStep, steps.length]);

  if (!demoMode.active) return null;

  const current = steps[demoMode.stepIndex] || steps[0];

  return (
    <motion.div
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      className="fixed bottom-16 left-1/2 -translate-x-1/2 z-40 glass-panel border border-[#7C5CFF]/60 rounded-2xl p-4 w-[520px] max-w-[92vw] shadow-[0_0_40px_rgba(124,92,255,0.3)] space-y-3"
    >
      <div className="flex items-center justify-between">
        <span className="text-[11px] font-mono text-[#C4B5FD] uppercase tracking-wider">
          Guided Demo · Step {demoMode.stepIndex + 1} / {steps.length}
        </span>
        <button
          type="button"
          onClick={() => setDemoActive(false)}
          className="text-slate-400 hover:text-slate-200"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <div>
        <h4 className="text-sm font-semibold text-slate-100">{current.title}</h4>
        <p className="text-xs text-slate-300 mt-1 leading-relaxed">{current.caption}</p>
      </div>

      <div className="flex items-center justify-between pt-1">
        <button
          type="button"
          disabled={busy || demoMode.stepIndex === 0}
          onClick={() => executeStep(demoMode.stepIndex - 1)}
          className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-40 text-xs text-slate-200"
        >
          <ChevronLeft className="w-3.5 h-3.5" />
          Back
        </button>

        <button
          type="button"
          disabled={busy}
          onClick={() => executeStep(demoMode.stepIndex)}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#7C5CFF]/20 hover:bg-[#7C5CFF]/30 border border-[#7C5CFF]/50 text-xs text-[#DDD6FE]"
        >
          <Play className="w-3 h-3 fill-current" />
          {busy ? "Running..." : "Run Step"}
        </button>

        <button
          type="button"
          disabled={busy || demoMode.stepIndex >= steps.length - 1}
          onClick={() => executeStep(demoMode.stepIndex + 1)}
          className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[#7C5CFF] hover:bg-[#6A48F5] disabled:opacity-40 text-xs text-white font-medium"
        >
          Next (Space)
          <ChevronRight className="w-3.5 h-3.5" />
        </button>
      </div>
    </motion.div>
  );
}
