import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Analytics, RecurringRule, Subtask } from "../types/features";

export const useSubtasks = (taskId?: string) =>
  useQuery({ queryKey: ["subtasks", taskId], queryFn: () => api<Subtask[]>(`/tasks/${taskId}/subtasks`), enabled: !!taskId });

export function useSubtaskMutations(taskId: string) {
  const qc = useQueryClient();
  const done = () => {
    qc.invalidateQueries({ queryKey: ["subtasks", taskId] });
    qc.invalidateQueries({ queryKey: ["tasks"] }); // '2/5' badge in lists
  };
  const base = `/tasks/${taskId}/subtasks`;
  return {
    add: useMutation({ mutationFn: (title: string) => api<Subtask>(base, { method: "POST", body: JSON.stringify({ title }) }), onSuccess: done }),
    toggle: useMutation({
      mutationFn: (s: Subtask) => api<Subtask>(`${base}/${s.id}`, { method: "PATCH", body: JSON.stringify({ done: !s.done }) }),
      onMutate: async (s: Subtask) => { // optimistic tick
        qc.setQueryData<Subtask[]>(["subtasks", taskId], (old) => old?.map((x) => (x.id === s.id ? { ...x, done: !s.done } : x)));
      },
      onSettled: done,
    }),
    remove: useMutation({
      mutationFn: (id: string) => fetchDelete(`${base}/${id}`),
      onSuccess: done,
    }),
  };
}

async function fetchDelete(path: string) {
  await api<void>(path, { method: "DELETE" }); // 204 No Content
}

export const useAnalytics = (gid: string | undefined, days: number) =>
  useQuery({ queryKey: ["analytics", gid, days], queryFn: () => api<Analytics>(`/groups/${gid}/analytics?days=${days}`), enabled: !!gid });

export const useRecurring = (gid?: string) =>
  useQuery({ queryKey: ["recurring", gid], queryFn: () => api<RecurringRule[]>(`/groups/${gid}/recurring`), enabled: !!gid });

export function useStopRecurring(gid?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => fetchDelete(`/groups/${gid}/recurring/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["recurring", gid] }),
  });
}
