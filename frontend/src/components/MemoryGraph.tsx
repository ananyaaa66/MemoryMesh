import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import ForceGraph2D, { type ForceGraphMethods } from "react-force-graph-2d";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Database, Filter, RefreshCw, Sparkles, Trash2 } from "lucide-react";
import { api } from "../api/client";
import type { GraphEdge, GraphNode, MemoryStatus, SourceKind } from "../api/types";
import { useMeshStore } from "../store/useMeshStore";
import { TimelineScrubber } from "./TimelineScrubber";

const STATUS_COLORS: Record<MemoryStatus, string> = {
  current: "#10B981",
  historical: "#64748B",
  stale: "#F59E0B",
  disputed: "#F97316",
  rejected: "#F43F5E",
};

const SOURCE_BADGE: Record<SourceKind, string> = {
  monitoring: "M",
  config: "C",
  document: "D",
  human: "E",
  chat: "💬",
  unknown: "?",
};

export function MemoryGraph() {
  const queryClient = useQueryClient();
  const {
    filters,
    setFilter,
    resetFilters,
    timeline,
    selectedMemoryId,
    setSelectedMemoryId,
    highlightedMemoryIds,
    nodeAnimations,
    pushToast,
  } = useMeshStore();

  const containerRef = useRef<HTMLDivElement>(null);
  const fgRef = useRef<ForceGraphMethods>();
  const [dims, setDims] = useState({ width: 720, height: 520 });
  const [hoveredNode, setHoveredNode] = useState<GraphNode | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const ro = new ResizeObserver((entries) => {
      for (const entry of entries) {
        setDims({
          width: Math.max(320, Math.floor(entry.contentRect.width)),
          height: Math.max(300, Math.floor(entry.contentRect.height)),
        });
      }
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const queryParams = useMemo(
    () => ({
      as_of: timeline.mode === "as_of" ? timeline.scrubberTs : null,
      known_at: timeline.mode === "known_at" ? timeline.scrubberTs : null,
      status: filters.status || null,
      entity: filters.entity || null,
      source: filters.source || null,
      context: filters.context || null,
      include_rejected: filters.includeRejected,
    }),
    [filters, timeline]
  );

  const { data: graphData, isLoading } = useQuery({
    queryKey: ["graph", queryParams],
    queryFn: () => api.graph(queryParams),
  });

  const loadDemoMut = useMutation({
    mutationFn: api.demoLoad,
    onSuccess: () => {
      queryClient.invalidateQueries();
      pushToast({ title: "Demo dataset loaded", detail: "Seeded entities, conflicts, and dependencies.", action: "INFO" });
    },
  });

  const resetDemoMut = useMutation({
    mutationFn: api.demoReset,
    onSuccess: () => {
      setSelectedMemoryId(null);
      queryClient.invalidateQueries();
      pushToast({ title: "Workspace reset", detail: "Cleared all graph memories and events.", action: "INFO" });
    },
  });

  // Focus camera gently when a memory node is selected externally (e.g. Demo mode or Ask chip)
  useEffect(() => {
    if (!selectedMemoryId || !fgRef.current || !graphData) return;
    const node = graphData.nodes.find((n) => n.id === selectedMemoryId);
    if (node && typeof node.x === "number" && typeof node.y === "number") {
      fgRef.current.centerAt(node.x, node.y, 450);
    }
  }, [selectedMemoryId, graphData]);

  const forceGraphData = useMemo(() => {
    if (!graphData) return { nodes: [], links: [] };
    return {
      nodes: graphData.nodes.map((n) => ({ ...n })),
      links: graphData.edges.map((e) => ({ ...e })),
    };
  }, [graphData]);

  const entityOptions = useMemo(() => {
    if (!graphData) return [];
    return graphData.nodes.filter((n) => n.node_type === "entity").map((n) => n.label);
  }, [graphData]);

  const drawNode = useCallback(
    (rawNode: object, ctx: CanvasRenderingContext2D, globalScale: number) => {
      const node = rawNode as GraphNode;
      const x = node.x ?? 0;
      const y = node.y ?? 0;
      const now = Date.now();
      const anim = nodeAnimations[node.id];
      const isSelected = node.id === selectedMemoryId;
      const isHighlighted = highlightedMemoryIds.includes(node.id);

      if (node.node_type === "entity") {
        const radius = 13;
        // Outer hub aura
        ctx.beginPath();
        ctx.arc(x, y, radius + 5, 0, 2 * Math.PI);
        ctx.fillStyle = "rgba(124, 92, 255, 0.14)";
        ctx.fill();

        // Core hub
        ctx.beginPath();
        ctx.arc(x, y, radius, 0, 2 * Math.PI);
        ctx.fillStyle = "#1E1B4B";
        ctx.fill();
        ctx.lineWidth = 2 / globalScale;
        ctx.strokeStyle = "#7C5CFF";
        ctx.stroke();

        // Label
        const fontSize = Math.max(10, 12 / globalScale);
        ctx.font = `600 ${fontSize}px Inter, sans-serif`;
        ctx.textAlign = "center";
        ctx.textBaseline = "top";
        ctx.fillStyle = "#E2E8F0";
        ctx.fillText(node.label, x, y + radius + 4);
        return;
      }

      const status = (node.status || "current") as MemoryStatus;
      const color = STATUS_COLORS[status] || "#10B981";
      const conf = node.confidence ?? 0.75;
      let radius = 7 + conf * 3.5;
      let alpha = status === "historical" ? 0.65 : status === "rejected" ? 0.5 : 1.0;
      let offsetX = 0;

      if (anim && anim.expiresAt > now) {
        const progress = 1 - (anim.expiresAt - now) / 2500;
        if (anim.type === "reject") {
          offsetX = Math.sin(progress * Math.PI * 10) * 4 * (1 - progress);
          alpha = Math.max(0.25, 1 - progress * 0.7);
        } else if (anim.type === "replace_new" || anim.type === "reverify") {
          radius += Math.sin(progress * Math.PI) * 4;
          ctx.beginPath();
          ctx.arc(x, y, radius + 8 * progress, 0, 2 * Math.PI);
          ctx.strokeStyle = "rgba(124, 92, 255, 0.55)";
          ctx.lineWidth = 2 / globalScale;
          ctx.stroke();
        } else if (anim.type === "ripple") {
          ctx.beginPath();
          ctx.arc(x, y, radius + 12 * ((now % 900) / 900), 0, 2 * Math.PI);
          ctx.strokeStyle = "rgba(245, 158, 11, 0.7)";
          ctx.lineWidth = 2.5 / globalScale;
          ctx.stroke();
        }
      }

      if (status === "disputed") {
        const pulse = (Math.sin(now / 260) + 1) / 2;
        ctx.beginPath();
        ctx.arc(x + offsetX, y, radius + 4 + pulse * 4, 0, 2 * Math.PI);
        ctx.strokeStyle = `rgba(249, 115, 22, ${0.35 + pulse * 0.45})`;
        ctx.lineWidth = 2 / globalScale;
        ctx.stroke();
      }

      if (isSelected || isHighlighted) {
        ctx.beginPath();
        ctx.arc(x + offsetX, y, radius + 5, 0, 2 * Math.PI);
        ctx.strokeStyle = "#7C5CFF";
        ctx.lineWidth = 2.5 / globalScale;
        ctx.stroke();
      }

      ctx.save();
      ctx.globalAlpha = alpha;

      // Confidence ring fill
      ctx.beginPath();
      ctx.arc(x + offsetX, y, radius, 0, 2 * Math.PI);
      ctx.fillStyle = "#0F172A";
      ctx.fill();

      ctx.beginPath();
      ctx.arc(x + offsetX, y, radius, -Math.PI / 2, -Math.PI / 2 + 2 * Math.PI * conf);
      ctx.strokeStyle = color;
      ctx.lineWidth = (2 + conf * 2) / globalScale;
      ctx.stroke();

      // Inner status core
      ctx.beginPath();
      ctx.arc(x + offsetX, y, radius * 0.58, 0, 2 * Math.PI);
      ctx.fillStyle = color;
      ctx.fill();

      // Source kind badge
      if (node.source_kind) {
        const badge = SOURCE_BADGE[node.source_kind] || "?";
        ctx.font = `600 ${Math.max(7, 8 / globalScale)}px "JetBrains Mono", monospace`;
        ctx.fillStyle = "#F8FAFC";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(badge, x + offsetX + radius * 0.78, y - radius * 0.78);
      }

      // Value label
      const fontSize = Math.max(8, 10 / globalScale);
      ctx.font = `500 ${fontSize}px "JetBrains Mono", monospace`;
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      ctx.fillStyle = "#CBD5E1";
      const shortVal = (node.value_text || "").slice(0, 22);
      ctx.fillText(shortVal, x + offsetX, y + radius + 3);
      ctx.restore();
    },
    [selectedMemoryId, highlightedMemoryIds, nodeAnimations]
  );

  const drawLink = useCallback((rawLink: object, ctx: CanvasRenderingContext2D, globalScale: number) => {
    const link = rawLink as GraphEdge;
    const src = link.source as GraphNode;
    const tgt = link.target as GraphNode;
    if (!src || !tgt || src.x == null || src.y == null || tgt.x == null || tgt.y == null) return;

    ctx.save();
    ctx.beginPath();
    ctx.moveTo(src.x, src.y);
    ctx.lineTo(tgt.x, tgt.y);

    if (link.kind === "dependency") {
      ctx.setLineDash(link.inferred ? [3, 4] : [6, 3]);
      ctx.strokeStyle = link.inferred ? "rgba(167, 139, 250, 0.75)" : "#7C5CFF";
      ctx.lineWidth = 1.8 / globalScale;
    } else if (link.kind === "contradiction") {
      ctx.setLineDash([4, 3]);
      ctx.strokeStyle = "#F97316";
      ctx.lineWidth = 2.0 / globalScale;
    } else if (link.kind === "supersedes") {
      ctx.setLineDash([]);
      ctx.strokeStyle = "rgba(148, 163, 184, 0.45)";
      ctx.lineWidth = 1.2 / globalScale;
    } else {
      ctx.setLineDash([]);
      ctx.strokeStyle = "rgba(148, 163, 184, 0.18)";
      ctx.lineWidth = 1.0 / globalScale;
    }
    ctx.stroke();
    ctx.restore();
  }, []);

  const isEmpty = !isLoading && (!graphData || graphData.nodes.length === 0);

  return (
    <section className="flex-1 flex flex-col h-full relative overflow-hidden mesh-bg-grid">
      {/* Top Filter Toolbar */}
      <div className="glass-panel border-b border-slate-800/80 px-3 py-2 flex flex-wrap items-center justify-between gap-2 z-20">
        <div className="flex flex-wrap items-center gap-2">
          <Filter className="w-3.5 h-3.5 text-slate-400" />
          <select
            value={filters.status}
            onChange={(e) => setFilter("status", e.target.value)}
            className="bg-slate-900/90 border border-slate-700/70 rounded px-2 py-1 text-[11px] text-slate-200 outline-none"
          >
            <option value="">All Statuses</option>
            <option value="current">Current</option>
            <option value="stale">Stale</option>
            <option value="disputed">Disputed</option>
            <option value="historical">Historical</option>
            <option value="rejected">Rejected</option>
          </select>

          <select
            value={filters.entity}
            onChange={(e) => setFilter("entity", e.target.value)}
            className="bg-slate-900/90 border border-slate-700/70 rounded px-2 py-1 text-[11px] text-slate-200 outline-none"
          >
            <option value="">All Entities</option>
            {entityOptions.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>

          <select
            value={filters.source}
            onChange={(e) => setFilter("source", e.target.value)}
            className="bg-slate-900/90 border border-slate-700/70 rounded px-2 py-1 text-[11px] text-slate-200 outline-none"
          >
            <option value="">All Sources</option>
            <option value="monitoring">Monitoring</option>
            <option value="config">Config</option>
            <option value="document">Docs</option>
            <option value="human">Engineer</option>
            <option value="chat">Chat</option>
          </select>

          <label className="flex items-center gap-1.5 text-[11px] text-slate-400 cursor-pointer ml-1">
            <input
              type="checkbox"
              checked={filters.includeRejected}
              onChange={(e) => setFilter("includeRejected", e.target.checked)}
              className="accent-[#7C5CFF]"
            />
            Show rejected
          </label>

          {(filters.status || filters.entity || filters.source || filters.includeRejected) && (
            <button
              type="button"
              onClick={resetFilters}
              className="text-[11px] text-[#C4B5FD] hover:underline px-1"
            >
              Clear
            </button>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => loadDemoMut.mutate()}
            disabled={loadDemoMut.isPending}
            className="flex items-center gap-1 px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] text-slate-200 transition-colors"
          >
            <Database className="w-3 h-3 text-[#7C5CFF]" />
            Load Demo
          </button>
          <button
            type="button"
            onClick={() => resetDemoMut.mutate()}
            disabled={resetDemoMut.isPending}
            className="flex items-center gap-1 px-2.5 py-1 rounded bg-slate-900 hover:bg-rose-950/60 border border-slate-800 hover:border-rose-500/40 text-[11px] text-slate-300 transition-colors"
          >
            <Trash2 className="w-3 h-3 text-rose-400" />
            Reset
          </button>
        </div>
      </div>

      {/* Graph Canvas */}
      <div ref={containerRef} className="flex-1 relative overflow-hidden">
        {isLoading ? (
          <div className="absolute inset-0 flex items-center justify-center">
            <div className="flex items-center gap-2 text-xs text-slate-400 font-mono">
              <RefreshCw className="w-4 h-4 animate-spin text-[#7C5CFF]" />
              Loading memory graph...
            </div>
          </div>
        ) : isEmpty ? (
          <div className="absolute inset-0 flex flex-col items-center justify-center text-center p-6">
            <div className="w-16 h-16 rounded-2xl bg-[#7C5CFF]/15 border border-[#7C5CFF]/40 flex items-center justify-center mb-4 shadow-[0_0_32px_rgba(124,92,255,0.25)]">
              <Sparkles className="w-7 h-7 text-[#7C5CFF]" />
            </div>
            <h3 className="text-lg font-semibold text-slate-100">No memories in this view</h3>
            <p className="text-xs text-slate-400 max-w-sm mt-1.5 leading-relaxed">
              Teach MemoryMesh a fact on the left, or load the curated multi-source conflict dataset to explore bi-temporal graphs, staleness ripples, and contradictions.
            </p>
            <button
              type="button"
              onClick={() => loadDemoMut.mutate()}
              className="mt-5 px-4 py-2 rounded-lg bg-[#7C5CFF] hover:bg-[#6A48F5] text-white text-xs font-medium shadow-[0_0_24px_rgba(124,92,255,0.4)] transition-all"
            >
              Load Demo Data
            </button>
          </div>
        ) : (
          <ForceGraph2D
            ref={fgRef}
            width={dims.width}
            height={dims.height}
            graphData={forceGraphData}
            backgroundColor="rgba(0,0,0,0)"
            nodeRelSize={6}
            nodeCanvasObject={drawNode}
            linkCanvasObject={drawLink}
            linkDirectionalParticles={(link) => ((link as GraphEdge).kind === "dependency" ? 2 : 0)}
            linkDirectionalParticleSpeed={0.005}
            linkDirectionalParticleWidth={2}
            linkDirectionalParticleColor={() => "#F59E0B"}
            onNodeHover={(node) => setHoveredNode((node as GraphNode) || null)}
            onNodeClick={(node) => {
              const gn = node as GraphNode;
              if (gn.node_type === "memory") {
                setSelectedMemoryId(gn.id);
              }
            }}
            cooldownTicks={90}
          />
        )}

        {/* Legend */}
        <div className="absolute top-3 left-3 glass-panel rounded-lg px-2.5 py-1.5 flex items-center gap-3 text-[10px] font-mono text-slate-300 pointer-events-none">
          <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-emerald-500" />current</span>
          <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-amber-500" />stale</span>
          <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-orange-500" />disputed</span>
          <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-slate-500" />historical</span>
          <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-rose-500" />rejected</span>
        </div>

        {/* Hover Tooltip */}
        {hoveredNode && hoveredNode.node_type === "memory" && (
          <div className="absolute bottom-4 right-4 glass-panel rounded-lg p-3 max-w-xs border border-slate-700/80 shadow-xl pointer-events-none space-y-1">
            <div className="flex items-center justify-between gap-3">
              <span className="text-xs font-semibold text-slate-100">{hoveredNode.entity_name}</span>
              <span className="text-[10px] font-mono uppercase px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">
                {hoveredNode.status}
              </span>
            </div>
            <div className="text-xs font-mono text-[#C4B5FD]">
              {hoveredNode.attribute}: {hoveredNode.value_text}
            </div>
            <div className="text-[11px] text-slate-400">
              Source: {hoveredNode.source_name} ({hoveredNode.source_trust?.toFixed(2)}) · Conf:{" "}
              {hoveredNode.confidence?.toFixed(2)}
            </div>
            {hoveredNode.valid_from && (
              <div className="text-[10px] font-mono text-slate-500">
                Valid: {hoveredNode.valid_from.slice(0, 10)} →{" "}
                {hoveredNode.valid_to ? hoveredNode.valid_to.slice(0, 10) : "present"}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Bottom Timeline Scrubber */}
      <TimelineScrubber
        minAt={graphData?.timeline_bounds.min_at || null}
        maxAt={graphData?.timeline_bounds.max_at || null}
      />
    </section>
  );
}
