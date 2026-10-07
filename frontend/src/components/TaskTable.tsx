import { Link } from "react-router-dom";
import { useTaskAction } from "../hooks/useApi";
import { haptic } from "../telegram/webapp";
import type { Task } from "../types/api";
import { displayName, fmtTime, relativeDay } from "../utils/format";
import { IconCalendar, IconCheck, IconFlag, IconStatus, IconUser } from "./Icons";
import { AnimatePresence, Stagger, StaggerItem, m } from "./motion";
import { PriorityMark, StatusBadge } from "./StatusBadge";

/** Desktop: Notion database table. Mobile keeps the swipeable cards. */
export function TaskTable({ tasks, tz }: { tasks: Task[]; tz: string }) {
  return (
    <div className="hidden md:block">
      <div className="grid grid-cols-[minmax(0,1fr)_150px_150px_160px_110px] border-b border-line text-[13px] text-hint">
        <span className="flex items-center gap-1.5 px-2 py-1.5">Название</span>
        <span className="flex items-center gap-1.5 border-l border-line px-2 py-1.5"><IconStatus size={14} />Статус</span>
        <span className="flex items-center gap-1.5 border-l border-line px-2 py-1.5"><IconCalendar size={14} />Дедлайн</span>
        <span className="flex items-center gap-1.5 border-l border-line px-2 py-1.5"><IconUser size={14} />Исполнитель</span>
        <span className="flex items-center gap-1.5 border-l border-line px-2 py-1.5"><IconFlag size={14} />Приоритет</span>
      </div>
      <Stagger>
        {tasks.map((t) => <StaggerItem key={t.id}><Row task={t} tz={tz} /></StaggerItem>)}
      </Stagger>
    </div>
  );
}

function Row({ task, tz }: { task: Task; tz: string }) {
  const act = useTaskAction(task.id);
  const closed = task.status === "DONE" || task.status === "CANCELLED";
  const can = task.can_complete && !closed;
  const done = act.isSuccess || task.status === "DONE";
  const overdue = task.status === "OVERDUE";
  return (
    <Link to={`/tasks/${task.id}`}
      className="group grid grid-cols-[minmax(0,1fr)_150px_150px_160px_110px] border-b border-line text-[14px] transition-colors hover:bg-hover">
      <span className="flex min-w-0 items-center gap-2 px-2 py-2">
        <button type="button" disabled={!can} aria-label={can ? `Выполнить «${task.title}»` : undefined}
          onClick={(e) => { e.preventDefault(); e.stopPropagation(); if (can && !act.isPending) { haptic.success(); act.mutate({ action: "complete" }); } }}
          className={`flex h-4 w-4 shrink-0 items-center justify-center rounded-full border-[1.5px] transition-colors ${
            done ? "border-ok bg-ok text-white" : overdue ? "border-danger" : "border-faint group-hover:border-hint"}`}>
          <AnimatePresence>{done && <m.span initial={{ scale: 0 }} animate={{ scale: 1 }}><IconCheck size={10} strokeWidth={3} /></m.span>}</AnimatePresence>
        </button>
        <span className={`truncate ${closed || done ? "text-hint line-through decoration-faint" : "font-medium"}`}>{task.title}</span>
        {task.subtasks_total > 0 && <span className="tnum shrink-0 text-[12px] text-hint">☑ {task.subtasks_done}/{task.subtasks_total}</span>}
      </span>
      <span className="flex items-center px-2"><StatusBadge status={task.status} /></span>
      <span className={`tnum flex items-center px-2 text-[13px] ${overdue ? "text-danger" : ""}`}>
        {task.deadline ? `${relativeDay(task.deadline, tz)}, ${fmtTime(task.deadline, tz)}` : <span className="text-faint">—</span>}
      </span>
      <span className="flex min-w-0 items-center px-2 text-[13px]"><span className="truncate">{displayName(task.assignee)}</span></span>
      <span className="flex items-center px-2"><PriorityMark priority={task.priority} /></span>
    </Link>
  );
}
