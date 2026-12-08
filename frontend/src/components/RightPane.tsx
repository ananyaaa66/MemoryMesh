import { Eye, GitCompare, MessageSquare } from "lucide-react";
import { useMeshStore } from "../store/useMeshStore";
import { AskTab } from "./AskTab";
import { InspectorTab } from "./InspectorTab";
import { WhyStepperTab } from "./WhyStepperTab";

export function RightPane() {
  const { activeRightTab, setActiveRightTab } = useMeshStore();

  const tabs = [
    { id: "inspector" as const, label: "Inspector", icon: Eye },
    { id: "ask" as const, label: "Ask", icon: MessageSquare },
    { id: "why" as const, label: "Why", icon: GitCompare },
  ];

  return (
    <aside className="w-[380px] shrink-0 glass-panel border-l border-slate-800/80 flex flex-col h-full overflow-hidden">
      <div className="p-2 border-b border-slate-800/80 grid grid-cols-3 gap-1 bg-slate-950/40">
        {tabs.map((tab) => {
          const Icon = tab.icon;
          const active = activeRightTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveRightTab(tab.id)}
              className={`flex items-center justify-center gap-1.5 py-1.5 rounded-lg text-xs font-medium transition-all ${
                active
                  ? "bg-[#7C5CFF]/20 border border-[#7C5CFF]/50 text-white shadow-sm"
                  : "text-slate-400 hover:text-slate-200 border border-transparent"
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {tab.label}
            </button>
          );
        })}
      </div>

      <div className="flex-1 overflow-hidden">
        {activeRightTab === "inspector" && <InspectorTab />}
        {activeRightTab === "ask" && <AskTab />}
        {activeRightTab === "why" && <WhyStepperTab />}
      </div>
    </aside>
  );
}
