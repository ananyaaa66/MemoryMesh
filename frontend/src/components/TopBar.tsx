import { useEffect, useRef, useState } from "react";
import { Activity, BarChart3, Cpu, GitGraph, Play, Search, Sparkles } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { useMeshStore } from "../store/useMeshStore";

export function TopBar() {
  const {
    activeRoute,
    setActiveRoute,
    setActiveRightTab,
    setLastQueryResult,
    setHighlightedMemoryIds,
    demoMode,
    setDemoActive,
    setDemoStep,
    pushToast,
  } = useMeshStore();

  const [askInput, setAskInput] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  const { data: health } = useQuery({
    queryKey: ["health"],
    queryFn: api.health,
    refetchInterval: 8000,
  });

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        inputRef.current?.focus();
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);

  const handleGlobalAsk = async (e: React.FormEvent) => {
    e.preventDefault();
    const q = askInput.trim();
    if (!q) return;
    try {
      const res = await api.query({ question: q });
      setLastQueryResult(res);
      setHighlightedMemoryIds(res.supporting_memory_ids);
      setActiveRoute("workspace");
      setActiveRightTab("ask");
    } catch (err) {
      pushToast({
        title: "Query failed",
        detail: err instanceof Error ? err.message : "Unknown error",
        action: "INFO",
      });
    }
  };

  const counts = health?.counts;
  const providerLabel = health?.llm_provider === "mock" ? "Mock (Offline)" : health?.llm_provider || "Mock";

  return (
    <header className="h-14 shrink-0 glass-panel border-b border-slate-800/80 px-4 flex items-center justify-between gap-4 z-30">
      {/* Logo */}
      <div className="flex items-center gap-3">
        <button
          onClick={() => setActiveRoute("workspace")}
          className="flex items-center gap-2.5 group text-left"
        >
          <div className="w-8 h-8 rounded-lg bg-[#7C5CFF]/20 border border-[#7C5CFF]/50 flex items-center justify-center shadow-[0_0_18px_rgba(124,92,255,0.35)] group-hover:scale-105 transition-transform">
            <Sparkles className="w-4 h-4 text-[#7C5CFF]" />
          </div>
          <div>
            <div className="text-sm font-semibold tracking-tight text-slate-100 leading-none">
              Memory<span className="text-[#7C5CFF]">Mesh</span>
            </div>
            <div className="text-[10px] font-mono text-slate-400 mt-0.5">
              BI-TEMPORAL CONFLICT ENGINE
            </div>
          </div>
        </button>

        {/* Route switcher */}
        <nav className="ml-4 flex items-center bg-slate-900/80 rounded-lg p-0.5 border border-slate-800">
          <button
            onClick={() => setActiveRoute("workspace")}
            className={`flex items-center gap-1.5 px-3 py-1 rounded-md text-xs font-medium transition-all ${
              activeRoute === "workspace"
                ? "bg-[#7C5CFF] text-white shadow-sm"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <GitGraph className="w-3.5 h-3.5" />
            Graph
          </button>
          <button
            onClick={() => setActiveRoute("benchmark")}
            className={`flex items-center gap-1.5 px-3 py-1 rounded-md text-xs font-medium transition-all ${
              activeRoute === "benchmark"
                ? "bg-[#7C5CFF] text-white shadow-sm"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <BarChart3 className="w-3.5 h-3.5" />
            Benchmark
          </button>
        </nav>
      </div>

      {/* Global Ask Bar (Cmd+K) */}
      <form onSubmit={handleGlobalAsk} className="flex-1 max-w-md relative">
        <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
        <input
          ref={inputRef}
          value={askInput}
          onChange={(e) => setAskInput(e.target.value)}
          placeholder="Ask MemoryMesh anything... (e.g. What is stale?)"
          className="w-full bg-slate-900/90 border border-slate-700/70 focus:border-[#7C5CFF] rounded-lg pl-9 pr-14 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 outline-none transition-colors"
        />
        <kbd className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[10px] font-mono text-slate-400 bg-slate-800 px-1.5 py-0.5 rounded border border-slate-700">
          Ctrl+K
        </kbd>
      </form>

      {/* Right Status Pills */}
      <div className="flex items-center gap-2.5">
        <button
          onClick={() => {
            setActiveRoute("workspace");
            if (!demoMode.active) {
              setDemoStep(0);
              setDemoActive(true);
            } else {
              setDemoActive(false);
            }
          }}
          className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border transition-all ${
            demoMode.active
              ? "bg-[#7C5CFF]/20 border-[#7C5CFF] text-[#C4B5FD] shadow-[0_0_15px_rgba(124,92,255,0.3)]"
              : "bg-slate-900/80 border-slate-700/80 text-slate-300 hover:border-[#7C5CFF]/60"
          }`}
        >
          <Play className="w-3 h-3 fill-current" />
          {demoMode.active ? "Exit Demo" : "Demo Script"}
        </button>

        <div
          title={`Model: ${health?.llm_model || "mock"}`}
          className="hidden xl:flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-900/80 border border-slate-800 text-[11px] font-mono text-slate-300"
        >
          <Cpu className="w-3.5 h-3.5 text-[#7C5CFF]" />
          <span>{providerLabel}</span>
        </div>

        <div className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-900/90 border border-slate-800 text-[11px] font-mono">
          <Activity className="w-3.5 h-3.5 text-emerald-400" />
          <span className="text-emerald-400">{counts?.current ?? 0} current</span>
          <span className="text-slate-600">·</span>
          <span className="text-amber-400">{counts?.stale ?? 0} stale</span>
          <span className="text-slate-600">·</span>
          <span className="text-orange-400">{counts?.disputed ?? 0} disputed</span>
        </div>
      </div>
    </header>
  );
}
