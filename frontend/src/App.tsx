import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BenchmarkView } from "./components/BenchmarkView";
import { DemoOverlay } from "./components/DemoOverlay";
import { IngestPanel } from "./components/IngestPanel";
import { MemoryGraph } from "./components/MemoryGraph";
import { RightPane } from "./components/RightPane";
import { ToastContainer } from "./components/ToastContainer";
import { TopBar } from "./components/TopBar";
import { useSSE } from "./hooks/useSSE";
import { useMeshStore } from "./store/useMeshStore";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 4000,
      refetchOnWindowFocus: false,
    },
  },
});

function Shell() {
  useSSE();
  const activeRoute = useMeshStore((s) => s.activeRoute);

  return (
    <div className="h-screen w-screen flex flex-col bg-[#0B0F1A] text-slate-100 overflow-hidden select-none sm:select-auto">
      <TopBar />
      {activeRoute === "benchmark" ? (
        <BenchmarkView />
      ) : (
        <main className="flex-1 flex overflow-hidden">
          <IngestPanel />
          <MemoryGraph />
          <RightPane />
        </main>
      )}
      <DemoOverlay />
      <ToastContainer />
    </div>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <Shell />
    </QueryClientProvider>
  );
}
