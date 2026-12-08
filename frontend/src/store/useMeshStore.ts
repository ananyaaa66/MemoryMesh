import { create } from "zustand";
import type { DecisionAction, QueryResponse } from "../api/types";

export interface NodeAnimation {
  type: "replace_old" | "replace_new" | "ripple" | "dispute" | "reject" | "reverify";
  expiresAt: number;
}

export interface ToastItem {
  id: string;
  title: string;
  detail: string;
  action?: DecisionAction | "STALE" | "INFO";
}

interface MeshState {
  activeRoute: "workspace" | "benchmark";
  setActiveRoute: (route: "workspace" | "benchmark") => void;

  activeRightTab: "inspector" | "ask" | "why";
  setActiveRightTab: (tab: "inspector" | "ask" | "why") => void;

  selectedMemoryId: string | null;
  setSelectedMemoryId: (id: string | null) => void;

  selectedDecisionId: string | null;
  setSelectedDecisionId: (id: string | null) => void;

  highlightedMemoryIds: string[];
  setHighlightedMemoryIds: (ids: string[]) => void;

  filters: {
    status: string;
    entity: string;
    source: string;
    context: string;
    includeRejected: boolean;
  };
  setFilter: <K extends keyof MeshState["filters"]>(key: K, value: MeshState["filters"][K]) => void;
  resetFilters: () => void;

  timeline: {
    mode: "as_of" | "known_at";
    scrubberTs: string | null;
  };
  setTimelineMode: (mode: "as_of" | "known_at") => void;
  setScrubberTs: (ts: string | null) => void;

  demoMode: {
    active: boolean;
    stepIndex: number;
  };
  setDemoActive: (active: boolean) => void;
  setDemoStep: (stepIndex: number) => void;

  nodeAnimations: Record<string, NodeAnimation>;
  triggerNodeAnimation: (nodeId: string, type: NodeAnimation["type"], durationMs?: number) => void;

  lastQueryResult: QueryResponse | null;
  setLastQueryResult: (res: QueryResponse | null) => void;

  toasts: ToastItem[];
  pushToast: (toast: Omit<ToastItem, "id">) => void;
  dismissToast: (id: string) => void;
}

export const useMeshStore = create<MeshState>((set) => ({
  activeRoute: window.location.pathname === "/benchmark" ? "benchmark" : "workspace",
  setActiveRoute: (route) => {
    const path = route === "benchmark" ? "/benchmark" : "/";
    if (window.location.pathname !== path) {
      window.history.pushState({}, "", path);
    }
    set({ activeRoute: route });
  },

  activeRightTab: "inspector",
  setActiveRightTab: (tab) => set({ activeRightTab: tab }),

  selectedMemoryId: null,
  setSelectedMemoryId: (id) =>
    set((s) => ({
      selectedMemoryId: id,
      activeRightTab: id ? "inspector" : s.activeRightTab,
    })),

  selectedDecisionId: null,
  setSelectedDecisionId: (id) =>
    set((s) => ({
      selectedDecisionId: id,
      activeRightTab: id ? "why" : s.activeRightTab,
    })),

  highlightedMemoryIds: [],
  setHighlightedMemoryIds: (ids) => set({ highlightedMemoryIds: ids }),

  filters: {
    status: "",
    entity: "",
    source: "",
    context: "",
    includeRejected: false,
  },
  setFilter: (key, value) =>
    set((s) => ({
      filters: { ...s.filters, [key]: value },
    })),
  resetFilters: () =>
    set({
      filters: { status: "", entity: "", source: "", context: "", includeRejected: false },
    }),

  timeline: {
    mode: "as_of",
    scrubberTs: null,
  },
  setTimelineMode: (mode) => set((s) => ({ timeline: { ...s.timeline, mode } })),
  setScrubberTs: (ts) => set((s) => ({ timeline: { ...s.timeline, scrubberTs: ts } })),

  demoMode: {
    active: false,
    stepIndex: 0,
  },
  setDemoActive: (active) => set((s) => ({ demoMode: { ...s.demoMode, active } })),
  setDemoStep: (stepIndex) => set((s) => ({ demoMode: { ...s.demoMode, stepIndex } })),

  nodeAnimations: {},
  triggerNodeAnimation: (nodeId, type, durationMs = 2400) => {
    const expiresAt = Date.now() + durationMs;
    set((s) => ({
      nodeAnimations: { ...s.nodeAnimations, [nodeId]: { type, expiresAt } },
    }));
    window.setTimeout(() => {
      set((s) => {
        const entry = s.nodeAnimations[nodeId];
        if (!entry || entry.expiresAt > Date.now()) return s;
        const copy = { ...s.nodeAnimations };
        delete copy[nodeId];
        return { nodeAnimations: copy };
      });
    }, durationMs + 100);
  },

  lastQueryResult: null,
  setLastQueryResult: (res) => set({ lastQueryResult: res }),

  toasts: [],
  pushToast: (toast) => {
    const id = `toast_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
    set((s) => ({ toasts: [...s.toasts.slice(-3), { ...toast, id }] }));
    window.setTimeout(() => {
      set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) }));
    }, 4500);
  },
  dismissToast: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}));
