import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type { Group } from "../types/api";
import { useGroups } from "./useApi";

interface Ctx { groups: Group[]; group?: Group; setGroupId: (id: string) => void; isLoading: boolean; error: unknown }
const WorkspaceContext = createContext<Ctx | null>(null);
const KEY = "mt.workspace";

function readSaved(): string | null {
  try { return localStorage.getItem(KEY); } catch { return null; }
}

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const { data: groups = [], isLoading, error } = useGroups();
  const [groupId, setGroupIdState] = useState<string | null>(readSaved);

  useEffect(() => {
    if (groups.length && !groups.some((g) => g.id === groupId)) setGroupIdState(groups[0].id);
  }, [groups, groupId]);

  const value = useMemo<Ctx>(() => ({
    groups,
    group: groups.find((g) => g.id === groupId),
    isLoading,
    error,
    setGroupId: (id: string) => {
      setGroupIdState(id);
      try { localStorage.setItem(KEY, id); } catch { /* storage unavailable */ }
    },
  }), [groups, groupId, isLoading, error]);

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}

export function useWorkspace(): Ctx {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) throw new Error("useWorkspace must be used inside WorkspaceProvider");
  return ctx;
}
