import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { DayPlan, Focus, PersonalItem, PersonalList } from "../types/features";

const LISTS = ["personal", "lists"];

export const useLists = () => useQuery({ queryKey: LISTS, queryFn: () => api<PersonalList[]>("/personal/lists") });

export function useListMutations() {
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: LISTS });
  const patchCache = (fn: (lists: PersonalList[]) => PersonalList[]) =>
    qc.setQueryData<PersonalList[]>(LISTS, (old) => (old ? fn(old) : old));
  return {
    createList: useMutation({
      mutationFn: (title: string) => api<PersonalList>("/personal/lists", { method: "POST", body: JSON.stringify({ title }) }),
      onSuccess: refresh,
    }),
    deleteList: useMutation({
      mutationFn: (id: string) => api<void>(`/personal/lists/${id}`, { method: "DELETE" }),
      onMutate: (id: string) => patchCache((ls) => ls.filter((l) => l.id !== id)),
      onSettled: refresh,
    }),
    addItem: useMutation({
      mutationFn: ({ listId, title, due_at }: { listId: string; title: string; due_at?: string }) =>
        api<PersonalItem>(`/personal/lists/${listId}/items`, { method: "POST", body: JSON.stringify({ title, due_at }) }),
      onSuccess: (item) => patchCache((ls) => ls.map((l) => (l.id === item.list_id ? { ...l, items: [...l.items, item] } : l))),
      onSettled: refresh,
    }),
    toggle: useMutation({
      mutationFn: (it: PersonalItem) =>
        api<PersonalItem>(`/personal/items/${it.id}`, { method: "PATCH", body: JSON.stringify({ done: !it.done }) }),
      onMutate: (it: PersonalItem) =>
        patchCache((ls) => ls.map((l) => ({ ...l, items: l.items.map((x) => (x.id === it.id ? { ...x, done: !it.done } : x)) }))),
      onSettled: refresh,
    }),
    remove: useMutation({
      mutationFn: (id: string) => api<void>(`/personal/items/${id}`, { method: "DELETE" }),
      onMutate: (id: string) => patchCache((ls) => ls.map((l) => ({ ...l, items: l.items.filter((x) => x.id !== id) }))),
      onSettled: refresh,
    }),
    clearDone: useMutation({
      mutationFn: (listId: string) => api<void>(`/personal/lists/${listId}/clear-done`, { method: "POST" }),
      onMutate: (listId: string) =>
        patchCache((ls) => ls.map((l) => (l.id === listId ? { ...l, items: l.items.filter((x) => !x.done) } : l))),
      onSettled: refresh,
    }),
  };
}

export const usePlan = (enabled: boolean) =>
  useQuery({ queryKey: ["personal", "plan"], queryFn: () => api<DayPlan>("/personal/plan"), enabled, staleTime: 0 });

export function useAcceptPlan() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<DayPlan>("/personal/plan/accept", { method: "POST" }),
    onSuccess: (plan) => { qc.setQueryData(["personal", "plan"], plan); qc.invalidateQueries({ queryKey: ["reminders"] }); },
  });
}

export const useFocus = () =>
  useQuery({
    queryKey: ["personal", "focus"], queryFn: () => api<Focus>("/personal/focus"),
    refetchInterval: (q) => (q.state.data?.active ? 20_000 : false),
  });

export function useFocusMutations() {
  const qc = useQueryClient();
  const set = (f: Focus) => qc.setQueryData(["personal", "focus"], f);
  return {
    start: useMutation({
      mutationFn: (body: { minutes: number; label?: string }) =>
        api<Focus>("/personal/focus/start", { method: "POST", body: JSON.stringify(body) }),
      onSuccess: set,
    }),
    stop: useMutation({ mutationFn: () => api<Focus>("/personal/focus/stop", { method: "POST" }), onSuccess: set }),
  };
}
