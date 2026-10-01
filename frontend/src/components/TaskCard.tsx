import { Link } from "react-router-dom";
import type { Task } from "../types/api";
import { displayName, fmtDate, fmtTime } from "../utils/format";
import { PriorityMark, StatusBadge } from "./StatusBadge";

export function TaskCard({ task, tz }: { task: Task; tz: string }) {
  const overdue = task.status === "OVERDUE";
  const closed = task.status === "DONE" || task.status === "CANCELLED";
  return (
    <Link
      to={`/tasks/${task.id}`}
      className={`block rounded-xl bg-surface px-4 py-3 ${overdue ? "border-l-[3px] border-danger" : ""}`}
    >
      <div className="flex items-start justify-between gap-3">
        <h3 className={`text-[16px] font-medium leading-snug ${closed ? "text-hint line-through decoration-1" : ""}`}>
          {task.title}
        </h3>
        {task.deadline && (
          <span className={`tnum shrink-0 text-[16px] font-semibold ${overdue ? "text-danger" : ""}`}>
            {fmtTime(task.deadline, tz)}
          </span>
        )}
      </div>
      <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] text-hint">
        <StatusBadge status={task.status} />
        <span>👤 {displayName(task.assignee)}</span>
        {task.deadline && <span>📅 {fmtDate(task.deadline, tz)}</span>}
        {(task.priority === "HIGH" || task.priority === "URGENT") && <PriorityMark priority={task.priority} />}
        {task.subtasks_total > 0 && (
          <span className="tnum" aria-label={`Чек-лист: ${task.subtasks_done} из ${task.subtasks_total}`}>☑️ {task.subtasks_done}/{task.subtasks_total}</span>
        )}
      </div>
    </Link>
  );
}
