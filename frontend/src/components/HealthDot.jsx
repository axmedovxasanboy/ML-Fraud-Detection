import { useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { api } from "../api/client.js";

/**
 * Health indicator. Fetches once on mount + when the user returns to the
 * tab (handled by the global QueryClient). No interval polling — clicking
 * the indicator forces a manual recheck.
 */
export default function HealthDot() {
  const qc = useQueryClient();
  const { isSuccess, isError, isFetching, refetch } = useQuery({
    queryKey: ["health"],
    queryFn: () => api.health(),
    retry: false,
    staleTime: 60_000,
  });

  const state = isFetching ? "loading" : isError ? "error" : isSuccess ? "ok" : "loading";
  const map = {
    ok:      { dot: "bg-good shadow-[0_0_8px_rgb(22_163_74_/_0.6)]", label: "API connected" },
    error:   { dot: "bg-bad",  label: "API offline" },
    loading: { dot: "bg-ink-muted/50", label: "checking…" },
  };
  const { dot, label } = map[state];

  return (
    <button
      onClick={() => {
        // Manual recheck. Also re-validates other queries the user is looking at.
        refetch();
        qc.invalidateQueries();
      }}
      title="Click to recheck the API"
      className="inline-flex items-center gap-2 text-xs text-ink-muted hover:text-ink transition-colors"
    >
      <span className={`h-2 w-2 rounded-full ${dot}`} />
      <span>{label}</span>
      <RefreshCw size={12} className={isFetching ? "animate-spin" : ""} />
    </button>
  );
}
