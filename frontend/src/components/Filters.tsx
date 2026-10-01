import { useState } from "react";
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
    <div className="space-y-3">
      <input
        type="search" placeholder="Поиск по названию" value={value.q}
        onChange={(e) => set({ q: e.target.value })} className="field" aria-label="Поиск задач"
      />
      <div className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1" role="tablist">
        {PRESETS.map(([key, label]) => (
          <button
            key={key} role="tab" aria-selected={value.preset === key}
            onClick={() => set({ preset: key })}
            className={`shrink-0 rounded-full px-3.5 py-1.5 text-[14px] ${value.preset === key ? "bg-accent text-accent-fg" : "bg-surface"}`}
          >
            {label}
          </button>
        ))}
        <button
          onClick={() => setOpen(!open)} aria-expanded={open}
          className="shrink-0 rounded-full bg-surface px-3.5 py-1.5 text-[14px] text-hint"
        >
          Фильтры{extra ? ` (${extra})` : ""}
        </button>
      </div>
      {open && (
        <div className="grid grid-cols-2 gap-2">
          <select className="field" value={value.status ?? ""} onChange={(e) => set({ status: (e.target.value || undefined) as Status })} aria-label="Статус">
            <option value="">Любой статус</option>
            {(Object.keys(STATUS_LABEL) as Status[]).map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
          </select>
          <select className="field" value={value.assignee ?? ""} onChange={(e) => set({ assignee: e.target.value || undefined })} aria-label="Исполнитель">
            <option value="">Любой исполнитель</option>
            {members.map((m) => <option key={m.user.id} value={m.user.id}>{displayName(m.user)}</option>)}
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
            <button className="col-span-2 text-[14px] text-accent" onClick={() => set({ status: undefined, assignee: undefined, priority: undefined, due: undefined })}>
              Сбросить фильтры
            </button>
          )}
        </div>
      )}
    </div>
  );
}
