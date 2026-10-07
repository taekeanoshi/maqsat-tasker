import { useMotionValue, useTransform } from "motion/react";
import { useRef } from "react";
import { Link } from "react-router-dom";
import { useTaskAction } from "../hooks/useApi";
import { haptic } from "../telegram/webapp";
import type { Task } from "../types/api";
import { displayName, fmtTime, relativeDay } from "../utils/format";
import { IconCheck } from "./Icons";
import { AnimatePresence, m } from "./motion";
import { PriorityMark, StatusBadge } from "./StatusBadge";

const SWIPE = 96;

/** Notion-style database row. Swipe right (or tap the circle) to complete. */
export function TaskCard({ task, tz }: { task: Task; tz: string }) {
  const act = useTaskAction(task.id);
  const x = useMotionValue(0);
  const reveal = useTransform(x, [0, SWIPE], [0, 1]);
  const scale = useTransform(x, [0, SWIPE], [0.6, 1]);
  const dragged = useRef(false);
  const overdue = task.status === "OVERDUE";
  const closed = task.status === "DONE" || task.status === "CANCELLED";
  const canSwipe = task.can_complete && !closed;
  const done = act.isSuccess || task.status === "DONE";

  const complete = () => {
    if (!canSwipe || act.isPending) return;
    haptic.success();
    act.mutate({ action: "complete" }, { onError: () => haptic.error() });
  };

  return (
    <div className="relative overflow-hidden rounded-md">
      {canSwipe && (
        <m.div style={{ opacity: reveal }} className="absolute inset-0 flex items-center rounded-md bg-ok pl-4 text-white" aria-hidden>
          <m.span style={{ scale }} className="flex items-center gap-1.5 text-[13px] font-medium"><IconCheck size={18} /> Выполнено</m.span>
        </m.div>
      )}
      <m.div
        drag={canSwipe ? "x" : false} dragDirectionLock dragConstraints={{ left: 0, right: 0 }} dragElastic={{ left: 0, right: 0.6 }}
        style={{ x }} className="relative bg-bg"
        onDragStart={() => { dragged.current = true; }}
        onDragEnd={(_, info) => { if (info.offset.x > SWIPE) complete(); setTimeout(() => { dragged.current = false; }, 0); }}
      >
        <Link to={`/tasks/${task.id}`} onClick={(e) => { if (dragged.current) e.preventDefault(); }}
          className="row items-start gap-2.5 border-b border-line py-2.5">
          <button
            type="button" aria-label={canSwipe ? `Выполнить «${task.title}»` : undefined} disabled={!canSwipe}
            onClick={(e) => { e.preventDefault(); e.stopPropagation(); complete(); }}
            className={`mt-[3px] flex h-[18px] w-[18px] shrink-0 items-center justify-center rounded-full border-[1.5px] transition-colors ${
              done ? "border-ok bg-ok text-white" : overdue ? "border-danger" : "border-faint"}`}
          >
            <AnimatePresence>{done && (
              <m.span initial={{ scale: 0 }} animate={{ scale: 1 }} exit={{ scale: 0 }}><IconCheck size={12} strokeWidth={3} /></m.span>
            )}</AnimatePresence>
          </button>
          <span className="min-w-0 flex-1">
            <span className={`block text-[15px] leading-snug ${closed || done ? "text-hint line-through decoration-faint" : ""}`}>{task.title}</span>
            <span className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[12.5px] text-hint">
              {task.deadline && (
                <span className={`tnum ${overdue ? "font-medium text-danger" : ""}`}>{relativeDay(task.deadline, tz)}, {fmtTime(task.deadline, tz)}</span>
              )}
              <span>· {displayName(task.assignee)}</span>
              {task.subtasks_total > 0 && (
                <span className="tnum" aria-label={`Чек-лист: ${task.subtasks_done} из ${task.subtasks_total}`}>· ☑ {task.subtasks_done}/{task.subtasks_total}</span>
              )}
            </span>
          </span>
          <span className="flex shrink-0 flex-col items-end gap-1">
            {task.status !== "TODO" && <StatusBadge status={task.status} />}
            {(task.priority === "HIGH" || task.priority === "URGENT") && <PriorityMark priority={task.priority} />}
          </span>
        </Link>
      </m.div>
    </div>
  );
}
