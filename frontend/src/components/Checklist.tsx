import { useState, type FormEvent } from "react";
import { ApiError } from "../api/client";
import { useSubtaskMutations, useSubtasks } from "../hooks/useFeatures";
import { haptic } from "../telegram/webapp";
import type { Task } from "../types/api";
import { IconCheck, IconPlus, IconX } from "./Icons";
import { AnimatePresence, m } from "./motion";

export function Checklist({ task }: { task: Task }) {
  const { data: subs = [], isLoading } = useSubtasks(task.id);
  const mut = useSubtaskMutations(task.id);
  const [title, setTitle] = useState("");
  const editable = task.can_complete;
  if (isLoading || (!editable && subs.length === 0)) return null;
  const done = subs.filter((s) => s.done).length;
  const pct = subs.length ? Math.round((100 * done) / subs.length) : 0;
  const err = [mut.add.error, mut.toggle.error, mut.remove.error].find(Boolean);
  // undone first, finished items sink to the bottom with a layout animation
  const ordered = [...subs].sort((a, b) => Number(a.done) - Number(b.done) || a.position - b.position);

  const add = (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    mut.add.mutate(title.trim(), { onSuccess: () => { setTitle(""); haptic.tap(); } });
  };

  return (
    <section className="mt-6" aria-label="Чек-лист">
      <div className="flex items-center justify-between px-1">
        <h2 className="text-[14px] font-semibold">Чек-лист</h2>
        {subs.length > 0 && <span className="tnum text-[12.5px] text-hint">{done}/{subs.length}</span>}
      </div>
      {subs.length > 0 && (
        <div className="mx-1 mt-2 h-1 overflow-hidden rounded-full bg-hover" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
          <m.div className="h-full rounded-full bg-ok" initial={false} animate={{ width: `${pct}%` }} transition={{ type: "spring", stiffness: 200, damping: 28 }} />
        </div>
      )}
      <ul className="mt-1.5">
        <AnimatePresence initial={false}>
          {ordered.map((s) => (
            <m.li key={s.id} layout initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }}
              exit={{ opacity: 0, height: 0, transition: { duration: 0.18 } }} className="group overflow-hidden">
              <div className="row gap-2.5">
                <m.button
                  role="checkbox" aria-checked={s.done} aria-label={s.title} disabled={!editable} whileTap={{ scale: 0.8 }}
                  onClick={() => { haptic.tap(); mut.toggle.mutate(s); }}
                  className={`flex h-[17px] w-[17px] shrink-0 items-center justify-center rounded-[4px] border-[1.5px] transition-colors ${
                    s.done ? "border-accent bg-accent text-white" : "border-faint"}`}
                >
                  <AnimatePresence>{s.done && (
                    <m.span initial={{ scale: 0, rotate: -30 }} animate={{ scale: 1, rotate: 0 }} exit={{ scale: 0 }}>
                      <IconCheck size={12} strokeWidth={3} />
                    </m.span>
                  )}</AnimatePresence>
                </m.button>
                <span className={`min-w-0 flex-1 text-[15px] transition-colors ${s.done ? "text-hint line-through decoration-faint" : ""}`}>{s.title}</span>
                {editable && (
                  <button aria-label={`Удалить «${s.title}»`} onClick={() => mut.remove.mutate(s.id)}
                    className="rounded p-0.5 text-faint opacity-60 hover:bg-hover hover:text-fg group-hover:opacity-100">
                    <IconX size={15} />
                  </button>
                )}
              </div>
            </m.li>
          ))}
        </AnimatePresence>
      </ul>
      {editable && (
        <form onSubmit={add} className="row gap-2.5 text-hint focus-within:text-fg">
          <IconPlus size={17} />
          <input className="w-full bg-transparent text-[15px] text-fg outline-none placeholder:text-faint" placeholder="Новый пункт"
            maxLength={255} value={title} onChange={(e) => setTitle(e.target.value)} aria-label="Новый пункт чек-листа" />
          {title.trim() && <button type="submit" className="btn-ghost shrink-0 px-2 py-0.5" disabled={mut.add.isPending}>Добавить</button>}
        </form>
      )}
      {err && <p className="mt-2 px-1 text-[14px] text-danger" role="alert">{err instanceof ApiError ? err.message : "Не удалось сохранить."}</p>}
    </section>
  );
}
