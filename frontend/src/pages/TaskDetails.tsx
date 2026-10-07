import { useEffect, useState, type ReactNode } from "react";
import { IconCalendar, IconCheck, IconClock, IconExternal, IconFlag, IconStatus, IconUser, IconUsers } from "../components/Icons";
import { AnimatePresence, Stagger, StaggerItem, m } from "../components/motion";
import { taskGcalLink } from "../utils/calendar";
import { useParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { Checklist } from "../components/Checklist";
import { ErrorState, Loading } from "../components/States";
import { PriorityMark, StatusBadge } from "../components/StatusBadge";
import { useMembers, useTask, useTaskAction } from "../hooks/useApi";
import { useWorkspace } from "../hooks/useWorkspace";
import { confirmAction, haptic, openExternal } from "../telegram/webapp";
import type { Priority, Task } from "../types/api";
import { PRIORITIES, PRIORITY_LABEL, dayKey, displayName, fmtDate, fmtTime } from "../utils/format";

const BOT = import.meta.env.VITE_BOT_USERNAME ?? "maksatasker_bot";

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

  const overdue = task.status === "OVERDUE";
  const link = `https://t.me/${BOT}/app?startapp=task_${task.id}`;
  const props: [ReactNode, string, ReactNode][] = [
    [<IconStatus size={16} />, "Статус", <StatusBadge status={task.status} />],
    [<IconFlag size={16} />, "Приоритет", <PriorityMark priority={task.priority} />],
    [<IconCalendar size={16} />, "Дедлайн", task.deadline
      ? <span className={`tnum ${overdue ? "font-medium text-danger" : ""}`}>{fmtDate(task.deadline, tz)}, {fmtTime(task.deadline, tz)}</span>
      : <span className="text-faint">Пусто</span>],
    [<IconUser size={16} />, "Исполнитель", <Person name={displayName(task.assignee)} />],
    [<IconUsers size={16} />, "Создатель", <Person name={displayName(task.creator)} />],
    [<IconClock size={16} />, "Создана", <span className="tnum">{fmtDate(task.created_at, tz)}, {fmtTime(task.created_at, tz)}</span>],
  ];

  return (
    <article>
      <m.span className="page-icon" aria-hidden initial={{ scale: 0.5, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
        transition={{ type: "spring", stiffness: 380, damping: 16 }} key={task.status}>
        {task.status === "DONE" ? "✅" : overdue ? "🔥" : task.status === "CANCELLED" ? "🗂" : "📌"}
      </m.span>
      <h1 className={`page-title ${task.status === "DONE" || task.status === "CANCELLED" ? "text-hint" : ""}`}>{task.title}</h1>
      <p className="tnum mt-1 text-[12.5px] text-faint">#{task.short_id}</p>

      <Stagger as="div" className="mt-5 space-y-0.5">
        {props.map(([icon, k, v]) => (
          <StaggerItem key={k} className="flex min-h-[34px] items-center gap-2 text-[14px]">
            <span className="flex w-[132px] shrink-0 items-center gap-1.5 text-hint">{icon}{k}</span>
            <span className="min-w-0 flex-1">{v}</span>
          </StaggerItem>
        ))}
      </Stagger>
      <div className="mt-4 h-px bg-line" />

      {task.description && <p className="mt-5 whitespace-pre-wrap text-[15px] leading-relaxed">{task.description}</p>}

      <Checklist task={task} />

      {task.deadline && task.status !== "DONE" && task.status !== "CANCELLED" && (
        <m.button whileTap={{ scale: 0.98 }} onClick={() => { haptic.tap(); openExternal(taskGcalLink(task.title, task.deadline!, link)); }}
          className="callout mt-6 w-full items-center text-left hover:bg-hover">
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md tag-blue"><IconCalendar size={18} /></span>
          <span className="flex-1">
            <span className="block font-medium">Добавить в Google Calendar</span>
            <span className="block text-[12.5px] text-hint">Откроется календарь с заполненным событием — нажмите «Сохранить»</span>
          </span>
          <IconExternal size={16} className="text-faint" />
        </m.button>
      )}

      <AnimatePresence>
        {act.error && (
          <m.p initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
            className="mt-4 text-[14px] text-danger" role="alert">
            {act.error instanceof ApiError ? act.error.message : "Не удалось выполнить действие."}
          </m.p>
        )}
      </AnimatePresence>

      <AnimatePresence mode="wait" initial={false}>
        {(task.can_complete || task.can_manage) && panel === "none" && (
          <m.div key="actions" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }}
            className="mt-6 grid grid-cols-2 gap-2">
            {task.can_complete && (
              <m.button whileTap={{ scale: 0.97 }} className="btn-primary col-span-2 py-2.5" disabled={act.isPending}
                onClick={() => run({ action: "complete" })}>
                <IconCheck size={18} /> Выполнить
              </m.button>
            )}
            {task.can_complete && task.status === "TODO" && (
              <button className="btn-quiet col-span-2" disabled={act.isPending} onClick={() => run({ action: "patch", body: { status: "IN_PROGRESS" } })}>Взять в работу</button>
            )}
            {task.can_manage && <>
              <button className="btn-quiet" onClick={() => setPanel("edit")}>Редактировать</button>
              <button className="btn-quiet" onClick={() => setPanel("assign")}>Переназначить</button>
              <button className="btn-quiet" onClick={() => setPanel("deadline")}>Изменить дедлайн</button>
              <button className="btn-danger" disabled={act.isPending}
                onClick={async () => { if (await confirmAction("Отменить задачу? Напоминания перестанут приходить.")) run({ action: "cancel" }); }}>
                Отменить задачу
              </button>
            </>}
          </m.div>
        )}

        {panel === "edit" && (
          <Panel key="edit" title="Редактирование" onClose={() => setPanel("none")} busy={act.isPending} disabled={!title.trim()}
            onSave={() => run({ action: "patch", body: { title: title.trim(), description, priority } })}>
            <input className="field" value={title} maxLength={255} onChange={(e) => setTitle(e.target.value)} aria-label="Название" />
            <textarea className="field min-h-[88px]" value={description} maxLength={4000} onChange={(e) => setDescription(e.target.value)} aria-label="Описание" placeholder="Описание" />
            <div className="grid grid-cols-4 gap-1.5">
              {PRIORITIES.map((p) => (
                <button type="button" key={p} onClick={() => setPriority(p)} aria-pressed={priority === p}
                  className={`rounded-md border py-1.5 text-[13px] ${priority === p ? "border-fg font-medium" : "border-line text-hint"}`}>
                  {PRIORITY_LABEL[p]}
                </button>
              ))}
            </div>
          </Panel>
        )}
        {panel === "assign" && (
          <Panel key="assign" title="Новый исполнитель" onClose={() => setPanel("none")} busy={act.isPending} disabled={!assignee || assignee === task.assignee?.id}
            onSave={() => run({ action: "assign", body: { assignee_id: assignee } })}>
            <select className="field" value={assignee} onChange={(e) => setAssignee(e.target.value)} aria-label="Исполнитель">
              {members.map((mm) => <option key={mm.user.id} value={mm.user.id}>{displayName(mm.user)}</option>)}
            </select>
          </Panel>
        )}
        {panel === "deadline" && (
          <Panel key="deadline" title="Новый дедлайн" onClose={() => setPanel("none")} busy={act.isPending} disabled={!date || !time}
            onSave={() => run({ action: "deadline", body: { deadline: `${date}T${time}:00` } })}>
            <div className="grid grid-cols-2 gap-2">
              <input type="date" className="field tnum" value={date} onChange={(e) => setDate(e.target.value)} aria-label="Дата" />
              <input type="time" className="field tnum" value={time} onChange={(e) => setTime(e.target.value)} aria-label="Время" />
            </div>
            <p className="text-[12.5px] text-hint">Часовой пояс группы: {tz}</p>
          </Panel>
        )}
      </AnimatePresence>
    </article>
  );
}

function Person({ name }: { name: string }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className="flex h-5 w-5 items-center justify-center rounded-full bg-hover text-[11px] font-medium" aria-hidden>{name.replace("@", "").charAt(0).toUpperCase()}</span>
      {name}
    </span>
  );
}

function Panel({ title, children, onSave, onClose, busy, disabled }: {
  title: string; children: React.ReactNode; onSave: () => void; onClose: () => void; busy: boolean; disabled: boolean;
}) {
  return (
    <m.section initial={{ opacity: 0, y: 8, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 8 }}
      className="card mt-6 space-y-3 p-4 shadow-pop">
      <h2 className="text-[14px] font-semibold">{title}</h2>
      {children}
      <div className="grid grid-cols-2 gap-2">
        <button className="btn-quiet" onClick={onClose}>Назад</button>
        <button className="btn-primary" onClick={onSave} disabled={busy || disabled}>{busy ? "Сохраняем…" : "Сохранить"}</button>
      </div>
    </m.section>
  );
}
