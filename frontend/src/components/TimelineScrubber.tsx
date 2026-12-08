import { useEffect, useMemo, useRef } from "react";
import { Clock, RotateCcw } from "lucide-react";
import { useMeshStore } from "../store/useMeshStore";

interface Props {
  minAt: string | null;
  maxAt: string | null;
}

export function TimelineScrubber({ minAt, maxAt }: Props) {
  const { timeline, setTimelineMode, setScrubberTs } = useMeshStore();
  const rangeRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() === "t" && document.activeElement?.tagName !== "INPUT" && document.activeElement?.tagName !== "TEXTAREA") {
        e.preventDefault();
        rangeRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const bounds = useMemo(() => {
    const min = minAt ? new Date(minAt).getTime() : Date.now() - 60 * 86400_000;
    const max = Math.max(maxAt ? new Date(maxAt).getTime() : Date.now(), Date.now());
    return { min, max: Math.max(max, min + 1000) };
  }, [minAt, maxAt]);

  const currentVal = timeline.scrubberTs ? new Date(timeline.scrubberTs).getTime() : bounds.max;
  const isLive = !timeline.scrubberTs;

  const formattedDate = isLive
    ? "LIVE (Now)"
    : new Date(currentVal).toISOString().slice(0, 16).replace("T", " ") + " UTC";

  return (
    <div className="glass-panel border-t border-slate-800/80 px-4 py-2.5 flex items-center gap-4 z-20">
      {/* Mode toggle: True at vs Known at */}
      <div className="flex items-center gap-1.5 bg-slate-900/90 p-0.5 rounded-lg border border-slate-800 shrink-0">
        <button
          type="button"
          onClick={() => setTimelineMode("as_of")}
          className={`px-2.5 py-1 rounded-md text-[11px] font-medium transition-all ${
            timeline.mode === "as_of"
              ? "bg-[#7C5CFF] text-white"
              : "text-slate-400 hover:text-slate-200"
          }`}
        >
          True at
        </button>
        <button
          type="button"
          onClick={() => setTimelineMode("known_at")}
          className={`px-2.5 py-1 rounded-md text-[11px] font-medium transition-all ${
            timeline.mode === "known_at"
              ? "bg-[#7C5CFF] text-white"
              : "text-slate-400 hover:text-slate-200"
          }`}
        >
          Known at
        </button>
      </div>

      {/* Slider */}
      <div className="flex-1 flex items-center gap-3">
        <Clock className="w-3.5 h-3.5 text-[#7C5CFF] shrink-0" />
        <input
          ref={rangeRef}
          type="range"
          min={bounds.min}
          max={bounds.max}
          value={Math.min(Math.max(currentVal, bounds.min), bounds.max)}
          onChange={(e) => {
            const ms = Number(e.target.value);
            if (ms >= bounds.max - 500) {
              setScrubberTs(null);
            } else {
              setScrubberTs(new Date(ms).toISOString());
            }
          }}
          className="w-full accent-[#7C5CFF] cursor-pointer h-1.5 bg-slate-800 rounded-lg"
        />
      </div>

      {/* Date Display & Snap to Live */}
      <div className="flex items-center gap-2 shrink-0">
        <span
          className={`text-[11px] font-mono px-2.5 py-1 rounded border ${
            isLive
              ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
              : "bg-[#7C5CFF]/15 border-[#7C5CFF]/40 text-[#C4B5FD]"
          }`}
        >
          {formattedDate}
        </span>
        {!isLive && (
          <button
            type="button"
            onClick={() => setScrubberTs(null)}
            className="flex items-center gap-1 px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-[11px] text-slate-200"
          >
            <RotateCcw className="w-3 h-3" />
            Live
          </button>
        )}
      </div>
    </div>
  );
}
