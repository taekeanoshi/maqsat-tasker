import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, qs } from "../api/client";
import type { Dashboard, Group, Me, Member, Priority, Task } from "../types/api";

/** Last good response kept in localStorage: the app paints instantly on reopen, then refreshes in background. */
function persisted<T>(key: string, fetcher: () => Promise<T>) {
  const storageKey = `mt.cache.${key}`;
  let initialData: T | undefined;
  try {
    const raw = localStorage.getItem(storageKey);
    if (raw) initialData = JSON.parse(raw) as T;
  } catch { /* storage unavailable */ }
  return {
    queryFn: async () => {
      const data = await fetcher();
      try { localStorage.setItem(storageKey, JSON.stringify(data)); } catch { /* quota / private mode */ }
      return data;
    },
    initialData,
    initialDataUpdatedAt: 0, // treat as stale: refetch right away
  };
}

export const useMe = () =>
  useQuery({ queryKey: ["me"], ...persisted("me", () => api<Me>("/me")), staleTime: 60_000 });
export const useGroups = () =>
  useQuery({ queryKey: ["groups"], ...persisted("groups", () => api<Group[]>("/groups")) });

export const useDashboard = (gid?: string) =>
  useQuery({
    queryKey: ["dashboard", gid], ...persisted(`dashboard.${gid}`, () => api<Dashboard>(`/groups/${gid}/dashboard`)),
    enabled: !!gid,
  });

export const useMembers = (gid?: string) =>
  useQuery({ queryKey: ["members", gid], queryFn: () => api<Member[]>(`/groups/${gid}/members`), enabled: !!gid });

export type TaskQuery = { status?: string[]; assignee_id?: string; priority?: string; q?: string };
export const useTasks = (gid: string | undefined, params: TaskQuery) =>
  useQuery({
    queryKey: ["tasks", gid, params],
    queryFn: () => api<Task[]>(`/groups/${gid}/tasks${qs({ ...params, limit: "200" })}`),
    enabled: !!gid,
  });

export const useTask = (id?: string) =>
  useQuery({ queryKey: ["task", id], queryFn: () => api<Task>(`/tasks/${id}`), enabled: !!id });

function useInvalidate() {
  const qc = useQueryClient();
  return (task: Task) => {
    qc.setQueryData(["task", task.id], task);
    for (const key of ["tasks", "dashboard", "members"]) qc.invalidateQueries({ queryKey: [key] });
  };
}

export interface NewTask { title: string; description?: string; assignee_id: string; deadline: string; priority: Priority }
export function useCreateTask(gid?: string) {
  const done = useInvalidate();
  return useMutation({
    mutationFn: (body: NewTask) => api<Task>(`/groups/${gid}/tasks`, { method: "POST", body: JSON.stringify(body) }),
    onSuccess: done,
  });
}

type Action =
  | { action: "complete" | "cancel" }
  | { action: "assign"; body: { assignee_id: string } }
  | { action: "deadline"; body: { deadline: string } }
  | { action: "patch"; body: Partial<Pick<Task, "title" | "description" | "priority" | "status">> };

export function useTaskAction(id: string) {
  const done = useInvalidate();
  return useMutation({
    mutationFn: (a: Action) =>
      a.action === "patch"
        ? api<Task>(`/tasks/${id}`, { method: "PATCH", body: JSON.stringify(a.body) })
        : api<Task>(`/tasks/${id}/${a.action}`, {
            method: "POST",
            body: "body" in a ? JSON.stringify(a.body) : undefined,
          }),
    onSuccess: done,
  });
}
