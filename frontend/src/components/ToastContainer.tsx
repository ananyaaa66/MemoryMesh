import { AnimatePresence, motion } from "framer-motion";
import { X } from "lucide-react";
import { useMeshStore } from "../store/useMeshStore";

export function ToastContainer() {
  const { toasts, dismissToast } = useMeshStore();

  return (
    <div className="fixed bottom-16 right-4 z-50 flex flex-col gap-2 max-w-sm pointer-events-none">
      <AnimatePresence>
        {toasts.map((t) => (
          <motion.div
            key={t.id}
            initial={{ opacity: 0, x: 24 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: 24 }}
            className="pointer-events-auto glass-panel border border-[#7C5CFF]/40 rounded-xl p-3 shadow-2xl flex items-start justify-between gap-3"
          >
            <div className="space-y-0.5">
              <div className="text-xs font-semibold font-mono text-[#C4B5FD]">{t.title}</div>
              <p className="text-[11px] text-slate-300 leading-snug">{t.detail}</p>
            </div>
            <button
              type="button"
              onClick={() => dismissToast(t.id)}
              className="text-slate-500 hover:text-slate-200"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  );
}
