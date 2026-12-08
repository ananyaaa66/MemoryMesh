import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { AlertTriangle, MessageSquare, Send, Sparkles } from "lucide-react";
import { api } from "../api/client";
import { useMeshStore } from "../store/useMeshStore";

const SAMPLE_QUESTIONS = [
  "What is Server A running and can I trust it?",
  "What is stale?",
  "What is disputed?",
  "Why do we believe Server A runs Python 3.12?",
];

export function AskTab() {
  const {
    lastQueryResult,
    setLastQueryResult,
    setHighlightedMemoryIds,
    setSelectedMemoryId,
    timeline,
  } = useMeshStore();

  const [question, setQuestion] = useState("");

  const queryMut = useMutation({
    mutationFn: api.query,
    onSuccess: (res) => {
      setLastQueryResult(res);
      setHighlightedMemoryIds(res.supporting_memory_ids);
    },
  });

  const submitQuestion = (q: string) => {
    if (!q.trim()) return;
    queryMut.mutate({
      question: q.trim(),
      as_of: timeline.mode === "as_of" ? timeline.scrubberTs : null,
      known_at: timeline.mode === "known_at" ? timeline.scrubberTs : null,
    });
  };

  return (
    <div className="p-4 flex flex-col h-full overflow-hidden space-y-3 text-xs">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submitQuestion(question);
        }}
        className="flex gap-1.5"
      >
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask about current, past, stale, or disputed state..."
          className="flex-1 bg-slate-950/80 border border-slate-700/70 focus:border-[#7C5CFF] rounded-lg px-3 py-2 text-xs text-slate-100 placeholder:text-slate-500 outline-none"
        />
        <button
          type="submit"
          disabled={queryMut.isPending || !question.trim()}
          className="px-3 py-2 rounded-lg bg-[#7C5CFF] hover:bg-[#6A48F5] disabled:opacity-50 text-white"
        >
          <Send className="w-3.5 h-3.5" />
        </button>
      </form>

      <div className="flex flex-wrap gap-1.5">
        {SAMPLE_QUESTIONS.map((sq) => (
          <button
            key={sq}
            type="button"
            onClick={() => {
              setQuestion(sq);
              submitQuestion(sq);
            }}
            className="px-2 py-1 rounded bg-slate-900/80 hover:bg-slate-800 border border-slate-800 text-[10px] text-slate-300 text-left"
          >
            {sq}
          </button>
        ))}
      </div>

      <div className="flex-1 overflow-y-auto space-y-3 pr-1">
        {!lastQueryResult ? (
          <div className="p-6 text-center text-slate-400 space-y-2">
            <MessageSquare className="w-6 h-6 text-[#7C5CFF] mx-auto opacity-80" />
            <p>Ask MemoryMesh a question. Answers include inline evidence chips and staleness/dispute warnings.</p>
          </div>
        ) : (
          <>
            <div className="p-3 rounded-xl bg-slate-900/80 border border-slate-800 space-y-2">
              <div className="flex items-center justify-between text-[10px] font-mono text-slate-400">
                <span className="flex items-center gap-1 text-[#C4B5FD]">
                  <Sparkles className="w-3 h-3" />
                  {lastQueryResult.intent.query_kind.toUpperCase()}
                </span>
                <span>{lastQueryResult.retrieval_method}</span>
              </div>
              <p className="text-slate-100 leading-relaxed text-[13px]">{lastQueryResult.answer}</p>
            </div>

            {lastQueryResult.warnings.length > 0 && (
              <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/40 space-y-1.5">
                <div className="text-[11px] font-semibold text-amber-300 flex items-center gap-1.5">
                  <AlertTriangle className="w-3.5 h-3.5" />
                  Trust & Staleness Warnings
                </div>
                {lastQueryResult.warnings.map((w, i) => (
                  <p key={i} className="text-[11px] text-amber-200/90 leading-relaxed">
                    • {w}
                  </p>
                ))}
              </div>
            )}

            {lastQueryResult.supporting_memories.length > 0 && (
              <div className="space-y-1.5">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                  Evidence Chips (hover to highlight on graph)
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {lastQueryResult.supporting_memories.map((mem) => (
                    <button
                      key={mem.id}
                      type="button"
                      onMouseEnter={() => setHighlightedMemoryIds([mem.id])}
                      onMouseLeave={() => setHighlightedMemoryIds(lastQueryResult.supporting_memory_ids)}
                      onClick={() => setSelectedMemoryId(mem.id)}
                      className="px-2.5 py-1 rounded-full bg-[#7C5CFF]/15 hover:bg-[#7C5CFF]/30 border border-[#7C5CFF]/40 text-[11px] font-mono text-[#DDD6FE] transition-colors"
                    >
                      {mem.entity_name}: {mem.value_text} ({mem.status})
                    </button>
                  ))}
                </div>
              </div>
            )}

            {lastQueryResult.why_chain.length > 0 && (
              <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                  Provenance Why-Chain
                </div>
                {lastQueryResult.why_chain.map((step) => (
                  <div key={step.memory_id} className="p-2 rounded bg-slate-950/60 border border-slate-800 space-y-0.5">
                    <div className="flex items-center justify-between font-mono text-[10px] text-slate-300">
                      <span>{step.source_name} ({step.source_trust.toFixed(2)})</span>
                      {step.rule_id && <span className="text-[#C4B5FD]">{step.action} · {step.rule_id}</span>}
                    </div>
                    {step.reason && <p className="text-[11px] text-slate-400">{step.reason}</p>}
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
