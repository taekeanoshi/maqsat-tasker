import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Analytics, Lead, RecurringRule, Reminder, Reminders, Repeat, Subtask } from "../types/features";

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

export const useReminders = () =>
  useQuery({ queryKey: ["reminders"], queryFn: () => api<Reminders>("/reminders") });

export interface NewReminder { text: string; event_at: string; lead: Lead; remind_at?: string; repeat?: Repeat }
export function useReminderMutations() {
  const qc = useQueryClient();
  const done = () => qc.invalidateQueries({ queryKey: ["reminders"] });
  return {
    create: useMutation({
      mutationFn: (body: NewReminder) => api<Reminder>("/reminders", { method: "POST", body: JSON.stringify(body) }),
      onSuccess: done,
    }),
    cancel: useMutation({
      mutationFn: (id: string) => fetchDelete(`/reminders/${id}`),
      onMutate: (id: string) => {
        qc.setQueryData<Reminders>(["reminders"], (old) => old && { ...old, active: old.active.filter((r) => r.id !== id) });
      },
      onSettled: done,
    }),
  };
}
