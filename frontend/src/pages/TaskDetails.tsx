import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { Checklist } from "../components/Checklist";
import { ErrorState, Loading } from "../components/States";
import { PriorityMark, StatusBadge } from "../components/StatusBadge";
import { useMembers, useTask, useTaskAction } from "../hooks/useApi";
import { useWorkspace } from "../hooks/useWorkspace";
import { confirmAction, haptic } from "../telegram/webapp";
import type { Priority, Task } from "../types/api";
import { PRIORITIES, PRIORITY_LABEL, dayKey, displayName, fmtDate, fmtTime } from "../utils/format";

type Panel = "none" | "edit" | "assign" | "deadline";

export default function TaskDetails() {
  const { id } = useParams();
  const { data: task, isLoading, error, refetch } = useTask(id);
  const { groups, group, setGroupId } = useWorkspace();

  // Deep links can point to a task from another workspace: switch to it once the task is loaded.
  useEffect(() => {
    if (task && group && task.group_id !== group.id && groups.some((g) => g.id === task.group_id)) setGroupId(task.group_id);
  }, [task, group, groups, setGroupId]);

  if (isLoading) return <Loading />;
  if (error instanceof ApiError && error.status === 404)
    return <ErrorState error={new ApiError(404, "Задача не найдена или у вас нет к ней доступа.")} />;
  if (error || !task) return <ErrorState error={error} onRetry={refetch} />;
  const tz = groups.find((g) => g.id === task.group_id)?.timezone ?? "Asia/Almaty";
  return <Details task={task} tz={tz} />;
}

function Details({ task, tz }: { task: Task; tz: string }) {
  const act = useTaskAction(task.id);
  const { data: members = [] } = useMembers(task.can_manage ? task.group_id : undefined);
  const [panel, setPanel] = useState<Panel>("none");
  const [title, setTitle] = useState(task.title);
  const [description, setDescription] = useState(task.description ?? "");
  const [priority, setPriority] = useState<Priority>(task.priority);
  const [assignee, setAssignee] = useState(task.assignee?.id ?? "");
  const [date, setDate] = useState(task.deadline ? dayKey(task.deadline, tz) : "");
  const [time, setTime] = useState(task.deadline ? fmtTime(task.deadline, tz) : "18:00");

  const run = (a: Parameters<typeof act.mutate>[0], after?: () => void) =>
    act.mutate(a, { onSuccess: () => { haptic.success(); setPanel("none"); after?.(); }, onError: () => haptic.error() });

  const rows: [string, string][] = [
    ["Исполнитель", displayName(task.assignee)],
    ["Создатель", displayName(task.creator)],
    ["Создана", `${fmtDate(task.created_at, tz)}, ${fmtTime(task.created_at, tz)}`],
  ];

  return (
    <article>
      <p className="tnum text-[13px] text-hint">#{task.short_id}</p>
      <h1 className="mt-1 text-[22px] font-bold leading-tight">{task.title}</h1>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
        <StatusBadge status={task.status} />
        <PriorityMark priority={task.priority} />
      </div>

      {task.deadline && (
        <div className={`mt-5 rounded-xl bg-surface p-4 ${task.status === "OVERDUE" ? "border-l-[3px] border-danger" : ""}`}>
          <span className="text-[13px] text-hint">Дедлайн</span>
          <div className="flex items-baseline gap-3">
            <span className={`tnum text-[34px] font-semibold leading-none tracking-tight ${task.status === "OVERDUE" ? "text-danger" : ""}`}>
              {fmtTime(task.deadline, tz)}
            </span>
            <span className="text-[16px]">{fmtDate(task.deadline, tz)}</span>
          </div>
        </div>
      )}

      {task.description && <p className="mt-5 whitespace-pre-wrap text-[15px] leading-relaxed">{task.description}</p>}

      <Checklist task={task} />

      <dl className="mt-5 divide-y divide-line">
        {rows.map(([k, v]) => (
          <div key={k} className="flex justify-between gap-4 py-2.5 text-[15px]">
            <dt className="text-hint">{k}</dt><dd className="text-right">{v}</dd>
          </div>
        ))}
      </dl>

      {act.error && <p className="mt-4 text-[14px] text-danger" role="alert">{act.error instanceof ApiError ? act.error.message : "Не удалось выполнить действие."}</p>}

      {(task.can_complete || task.can_manage) && panel === "none" && (
        <div className="mt-6 grid grid-cols-2 gap-2">
          {task.can_complete && (
            <button className="btn-primary col-span-2" disabled={act.isPending} onClick={() => run({ action: "complete" })}>✅ Выполнить</button>
          )}
          {task.can_complete && task.status === "TODO" && (
            <button className="btn-quiet col-span-2" disabled={act.isPending} onClick={() => run({ action: "patch", body: { status: "IN_PROGRESS" } })}>Взять в работу</button>
          )}
          {task.can_manage && <>
            <button className="btn-quiet" onClick={() => setPanel("edit")}>✏️ Редактировать</button>
            <button className="btn-quiet" onClick={() => setPanel("assign")}>👤 Переназначить</button>
            <button className="btn-quiet" onClick={() => setPanel("deadline")}>📅 Изменить дедлайн</button>
            <button className="btn-danger" disabled={act.isPending}
              onClick={async () => { if (await confirmAction("Отменить задачу? Напоминания перестанут приходить.")) run({ action: "cancel" }); }}>
              ❌ Отменить
            </button>
          </>}
        </div>
      )}

      {panel === "edit" && (
        <Panel title="Редактирование" onClose={() => setPanel("none")} busy={act.isPending} disabled={!title.trim()}
          onSave={() => run({ action: "patch", body: { title: title.trim(), description, priority } })}>
          <input className="field" value={title} maxLength={255} onChange={(e) => setTitle(e.target.value)} aria-label="Название" />
          <textarea className="field min-h-[88px]" value={description} maxLength={4000} onChange={(e) => setDescription(e.target.value)} aria-label="Описание" />
          <select className="field" value={priority} onChange={(e) => setPriority(e.target.value as Priority)} aria-label="Приоритет">
            {PRIORITIES.map((p) => <option key={p} value={p}>{PRIORITY_LABEL[p]} приоритет</option>)}
          </select>
        </Panel>
      )}
      {panel === "assign" && (
        <Panel title="Новый исполнитель" onClose={() => setPanel("none")} busy={act.isPending} disabled={!assignee || assignee === task.assignee?.id}
          onSave={() => run({ action: "assign", body: { assignee_id: assignee } })}>
          <select className="field" value={assignee} onChange={(e) => setAssignee(e.target.value)} aria-label="Исполнитель">
            {members.map((m) => <option key={m.user.id} value={m.user.id}>{displayName(m.user)}</option>)}
          </select>
        </Panel>
      )}
      {panel === "deadline" && (
        <Panel title="Новый дедлайн" onClose={() => setPanel("none")} busy={act.isPending} disabled={!date || !time}
          onSave={() => run({ action: "deadline", body: { deadline: `${date}T${time}:00` } })}>
          <div className="grid grid-cols-2 gap-2">
            <input type="date" className="field tnum" value={date} onChange={(e) => setDate(e.target.value)} aria-label="Дата" />
            <input type="time" className="field tnum" value={time} onChange={(e) => setTime(e.target.value)} aria-label="Время" />
          </div>
          <p className="text-[13px] text-hint">Часовой пояс группы: {tz}</p>
        </Panel>
      )}
    </article>
  );
}

function Panel({ title, children, onSave, onClose, busy, disabled }: {
  title: string; children: React.ReactNode; onSave: () => void; onClose: () => void; busy: boolean; disabled: boolean;
}) {
  return (
    <section className="mt-6 space-y-3 rounded-xl border border-line p-4">
      <h2 className="text-[15px] font-semibold">{title}</h2>
      {children}
      <div className="grid grid-cols-2 gap-2">
        <button className="btn-quiet" onClick={onClose}>Назад</button>
        <button className="btn-primary" onClick={onSave} disabled={busy || disabled}>{busy ? "Сохраняем…" : "Сохранить"}</button>
      </div>
    </section>
  );
}
