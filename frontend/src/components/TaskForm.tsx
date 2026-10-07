import { useState, type FormEvent } from "react";
import type { Member, Priority } from "../types/api";
import { PRIORITIES, PRIORITY_LABEL, dayKey, displayName } from "../utils/format";

export interface TaskFormValues {
  title: string; description: string; assignee_id: string; date: string; time: string; priority: Priority;
}

export function TaskForm({ members, tz, busy, error, onSubmit }: {
  members: Member[]; tz: string; busy: boolean; error?: string; onSubmit: (v: TaskFormValues) => void;
}) {
  const [v, setV] = useState<TaskFormValues>({
    title: "", description: "", assignee_id: "", date: dayKey(new Date(Date.now() + 86_400_000), tz),
    time: "18:00", priority: "MEDIUM",
  });
  const set = (patch: Partial<TaskFormValues>) => setV((cur) => ({ ...cur, ...patch }));
  const valid = v.title.trim() && v.assignee_id && v.date && v.time;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (valid) onSubmit(v);
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <label className="block">
        <span className="mb-1 block text-[14px] text-hint">Название *</span>
        <input className="field" required maxLength={255} value={v.title} onChange={(e) => set({ title: e.target.value })} placeholder="Сделать презентацию" />
      </label>
      <label className="block">
        <span className="mb-1 block text-[14px] text-hint">Описание</span>
        <textarea className="field min-h-[88px]" maxLength={4000} value={v.description} onChange={(e) => set({ description: e.target.value })} />
      </label>
      <label className="block">
        <span className="mb-1 block text-[14px] text-hint">Ответственный *</span>
        <select className="field" required value={v.assignee_id} onChange={(e) => set({ assignee_id: e.target.value })}>
          <option value="" disabled>Выберите участника</option>
          {members.map((m) => <option key={m.user.id} value={m.user.id}>{displayName(m.user)}</option>)}
        </select>
        {members.length === 0 && (
          <span className="mt-1 block text-[13px] text-hint">Участники появятся, когда напишут сообщение в группе с ботом.</span>
        )}
      </label>
      <div className="grid grid-cols-2 gap-3">
        <label className="block">
          <span className="mb-1 block text-[14px] text-hint">Дата *</span>
          <input type="date" className="field tnum" required value={v.date} onChange={(e) => set({ date: e.target.value })} />
        </label>
        <label className="block">
          <span className="mb-1 block text-[14px] text-hint">Время *</span>
          <input type="time" className="field tnum" required value={v.time} onChange={(e) => set({ time: e.target.value })} />
        </label>
      </div>
      <p className="-mt-2 text-[13px] text-hint">Часовой пояс группы: {tz}</p>
      <fieldset>
        <legend className="mb-1 text-[14px] text-hint">Приоритет</legend>
        <div className="grid grid-cols-4 gap-2">
          {PRIORITIES.map((p) => (
            <button
              type="button" key={p} onClick={() => set({ priority: p })} aria-pressed={v.priority === p}
              className={`rounded-md border py-1.5 text-[13px] ${v.priority === p ? "border-fg font-medium" : "border-line text-hint"}`}
            >
              {PRIORITY_LABEL[p]}
            </button>
          ))}
        </div>
      </fieldset>
      {error && <p className="text-[14px] text-danger" role="alert">{error}</p>}
      <button type="submit" className="btn-primary w-full" disabled={!valid || busy}>
        {busy ? "Создаём…" : "Создать задачу"}
      </button>
    </form>
  );
}
