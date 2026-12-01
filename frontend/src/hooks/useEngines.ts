import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { AntifraudEngineView } from "../types/api";

/** The engine list, shared with the workflow's query cache (same key). */
export function useEngines(): AntifraudEngineView[] {
  const q = useQuery({ queryKey: ["externalEngines"], queryFn: api.listExternalEngines });
  return q.data || [];
}
