import { useState, type FormEvent } from "react";
import { ApiError } from "../api/client";
import { useSubtaskMutations, useSubtasks } from "../hooks/useFeatures";
import { haptic } from "../telegram/webapp";
import type { Task } from "../types/api";

export function Checklist({ task }: { task: Task }) {
  const { data: subs = [], isLoading } = useSubtasks(task.id);
  const m = useSubtaskMutations(task.id);
  const [title, setTitle] = useState("");
  const editable = task.can_complete;
  if (isLoading || (!editable && subs.length === 0)) return null;
  const done = subs.filter((s) => s.done).length;
  const pct = subs.length ? Math.round((100 * done) / subs.length) : 0;
  const err = [m.add.error, m.toggle.error, m.remove.error].find(Boolean);

  const add = (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    m.add.mutate(title.trim(), { onSuccess: () => { setTitle(""); haptic.tap(); } });
  };

  return (
    <section className="mt-6" aria-label="Чек-лист">
      <div className="flex items-baseline justify-between">
        <h2 className="text-[15px] font-semibold">Чек-лист</h2>
        {subs.length > 0 && <span className="tnum text-[13px] text-hint">{done}/{subs.length}</span>}
      </div>
      {subs.length > 0 && (
        <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-surface" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
          <div className="h-full rounded-full bg-ok transition-[width]" style={{ width: `${pct}%` }} />
        </div>
      )}
      <ul className="mt-1 divide-y divide-line">
        {subs.map((s) => (
          <li key={s.id} className="flex items-center gap-3 py-2.5">
            <button
              role="checkbox" aria-checked={s.done} aria-label={s.title} disabled={!editable}
              onClick={() => { haptic.tap(); m.toggle.mutate(s); }}
              className={`flex h-[22px] w-[22px] shrink-0 items-center justify-center rounded-md border-2 text-[13px] font-bold ${
                s.done ? "border-ok bg-ok text-white" : "border-hint"}`}
            >
              {s.done ? "✓" : ""}
            </button>
            <span className={`min-w-0 flex-1 text-[15px] ${s.done ? "text-hint line-through decoration-1" : ""}`}>{s.title}</span>
            {editable && (
              <button aria-label={`Удалить «${s.title}»`} onClick={() => m.remove.mutate(s.id)} className="px-2 text-[18px] leading-none text-hint">
                ×
              </button>
            )}
          </li>
        ))}
      </ul>
      {editable && (
        <form onSubmit={add} className="mt-2 flex gap-2">
          <input className="field" placeholder="Новый пункт" maxLength={255} value={title} onChange={(e) => setTitle(e.target.value)} aria-label="Новый пункт чек-листа" />
          <button type="submit" className="btn-quiet shrink-0" disabled={!title.trim() || m.add.isPending}>Добавить</button>
        </form>
      )}
      {err && <p className="mt-2 text-[14px] text-danger" role="alert">{err instanceof ApiError ? err.message : "Не удалось сохранить."}</p>}
    </section>
  );
}
