import { useState } from "react";
import { IconFilter, IconSearch } from "./Icons";
import { AnimatePresence, m } from "./motion";
import type { Member, Priority, Status } from "../types/api";
import { PRIORITIES, PRIORITY_LABEL, STATUS_LABEL, displayName } from "../utils/format";

export type Preset = "all" | "mine" | "today" | "overdue" | "done";
export interface FilterState {
  preset: Preset; status?: Status; assignee?: string; priority?: Priority; due?: "today" | "week"; q: string;
}

const PRESETS: [Preset, string][] = [
  ["all", "Все"], ["mine", "Мои"], ["today", "Сегодня"], ["overdue", "Просрочено"], ["done", "Выполнено"],
];

export function Filters({ value, onChange, members }: {
  value: FilterState; onChange: (v: FilterState) => void; members: Member[];
}) {
  const [open, setOpen] = useState(false);
  const set = (patch: Partial<FilterState>) => onChange({ ...value, ...patch });
  const extra = [value.status, value.assignee, value.priority, value.due].filter(Boolean).length;

  return (
    <div className="space-y-2">
      <div className="-mx-4 flex items-center gap-1 overflow-x-auto border-b border-line px-4" role="tablist">
        {PRESETS.map(([key, label]) => (
          <button key={key} role="tab" aria-selected={value.preset === key} onClick={() => set({ preset: key })}
            className={`relative shrink-0 px-2 pb-2 pt-1 text-[14px] ${value.preset === key ? "font-medium text-fg" : "text-hint"}`}>
            {label}
            {value.preset === key && <m.span layoutId="view-underline" className="absolute inset-x-1 -bottom-px h-[2px] rounded bg-fg" />}
          </button>
        ))}
        <button onClick={() => setOpen(!open)} aria-expanded={open}
          className={`ml-auto flex shrink-0 items-center gap-1 rounded px-2 pb-2 pt-1 text-[14px] ${extra ? "text-accent" : "text-hint"}`}>
          <IconFilter size={16} />Фильтр{extra ? ` · ${extra}` : ""}
        </button>
      </div>
      <label className="row text-hint focus-within:text-fg">
        <IconSearch size={16} />
        <input type="search" placeholder="Поиск по названию" value={value.q} onChange={(e) => set({ q: e.target.value })}
          id="task-search" className="w-full bg-transparent text-[14px] text-fg outline-none placeholder:text-faint" aria-label="Поиск задач" />
      </label>
      <AnimatePresence initial={false}>
        {open && (
          <m.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }}
            className="overflow-hidden">
            <div className="grid grid-cols-2 gap-2 pb-1 pt-1">
              <select className="field" value={value.status ?? ""} onChange={(e) => set({ status: (e.target.value || undefined) as Status })} aria-label="Статус">
                <option value="">Любой статус</option>
                {(Object.keys(STATUS_LABEL) as Status[]).map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
              </select>
              <select className="field" value={value.assignee ?? ""} onChange={(e) => set({ assignee: e.target.value || undefined })} aria-label="Исполнитель">
                <option value="">Любой исполнитель</option>
                {members.map((mm) => <option key={mm.user.id} value={mm.user.id}>{displayName(mm.user)}</option>)}
              </select>
              <select className="field" value={value.priority ?? ""} onChange={(e) => set({ priority: (e.target.value || undefined) as Priority })} aria-label="Приоритет">
                <option value="">Любой приоритет</option>
                {PRIORITIES.map((p) => <option key={p} value={p}>{PRIORITY_LABEL[p]}</option>)}
              </select>
              <select className="field" value={value.due ?? ""} onChange={(e) => set({ due: (e.target.value || undefined) as FilterState["due"] })} aria-label="Дедлайн">
                <option value="">Любой дедлайн</option>
                <option value="today">Сегодня</option>
                <option value="week">Ближайшие 7 дней</option>
              </select>
              {extra > 0 && (
                <button className="btn-ghost col-span-2" onClick={() => set({ status: undefined, assignee: undefined, priority: undefined, due: undefined })}>
                  Сбросить фильтры
                </button>
              )}
            </div>
          </m.div>
        )}
      </AnimatePresence>
    </div>
  );
}
