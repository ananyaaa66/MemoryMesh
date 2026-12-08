import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { API_BASE } from "../api/client";
import { useMeshStore } from "../store/useMeshStore";

export function useSSE() {
  const queryClient = useQueryClient();
  const triggerNodeAnimation = useMeshStore((s) => s.triggerNodeAnimation);

  useEffect(() => {
    const es = new EventSource(`${API_BASE}/events/stream`);

    const invalidateAll = () => {
      queryClient.invalidateQueries({ queryKey: ["graph"] });
      queryClient.invalidateQueries({ queryKey: ["health"] });
      queryClient.invalidateQueries({ queryKey: ["decisions"] });
    };

    es.addEventListener("MEMORY_SUPERSEDED", (ev) => {
      try {
        const parsed = JSON.parse((ev as MessageEvent).data);
        const p = parsed.payload || {};
        if (p.old_memory_id) triggerNodeAnimation(p.old_memory_id, "replace_old", 2400);
        if (p.new_memory_id) triggerNodeAnimation(p.new_memory_id, "replace_new", 2600);
      } catch {
        // ignore malformed frame
      }
      invalidateAll();
    });

    es.addEventListener("MEMORY_MARKED_STALE", (ev) => {
      try {
        const parsed = JSON.parse((ev as MessageEvent).data);
        const p = parsed.payload || {};
        const delay = Math.max(0, ((p.depth || 1) - 1) * 320);
        if (p.memory_id) {
          window.setTimeout(() => triggerNodeAnimation(p.memory_id, "ripple", 2600), delay);
        }
      } catch {
        // ignore
      }
      invalidateAll();
    });

    es.addEventListener("MEMORY_DISPUTED", (ev) => {
      try {
        const parsed = JSON.parse((ev as MessageEvent).data);
        const p = parsed.payload || {};
        if (p.memory_id) triggerNodeAnimation(p.memory_id, "dispute", 3200);
        if (p.target_memory_id) triggerNodeAnimation(p.target_memory_id, "dispute", 3200);
      } catch {
        // ignore
      }
      invalidateAll();
    });

    es.addEventListener("MEMORY_REJECTED", (ev) => {
      try {
        const parsed = JSON.parse((ev as MessageEvent).data);
        const p = parsed.payload || {};
        if (p.memory_id) triggerNodeAnimation(p.memory_id, "reject", 2200);
      } catch {
        // ignore
      }
      invalidateAll();
    });

    es.addEventListener("MEMORY_REVERIFIED", (ev) => {
      try {
        const parsed = JSON.parse((ev as MessageEvent).data);
        const p = parsed.payload || {};
        if (p.memory_id) triggerNodeAnimation(p.memory_id, "reverify", 2200);
      } catch {
        // ignore
      }
      invalidateAll();
    });

    const refreshEvents = ["MEMORY_CREATED", "MEMORY_UPDATED", "DECISION_MADE", "DEMO_SEEDED", "SYSTEM_RESET"];
    refreshEvents.forEach((evtName) => {
      es.addEventListener(evtName, invalidateAll);
    });

    return () => {
      es.close();
    };
  }, [queryClient, triggerNodeAnimation]);
}
