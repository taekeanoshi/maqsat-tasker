import type { Priority, Status } from "../types/api";
import { PRIORITY_LABEL, STATUS_LABEL, STATUS_TONE } from "../utils/format";

const DOT: Record<Status, string> = {
  TODO: "bg-hint", IN_PROGRESS: "bg-warn", DONE: "bg-ok", OVERDUE: "bg-danger", CANCELLED: "bg-hint",
};

export function StatusBadge({ status }: { status: Status }) {
  return (
    <span className={`inline-flex items-center gap-1.5 text-[13px] ${STATUS_TONE[status]}`}>
      <span className={`h-2 w-2 rounded-full ${DOT[status]}`} aria-hidden />
      {STATUS_LABEL[status]}
    </span>
  );
}

const PRIORITY_TONE: Record<Priority, string> = {
  LOW: "text-hint", MEDIUM: "text-hint", HIGH: "text-warn", URGENT: "text-danger font-semibold",
};

export function PriorityMark({ priority }: { priority: Priority }) {
  return <span className={`text-[13px] ${PRIORITY_TONE[priority]}`}>{PRIORITY_LABEL[priority]} приоритет</span>;
}
