import type { Priority, Status } from "../types/api";
import { PRIORITY_LABEL, STATUS_LABEL } from "../utils/format";

const STATUS_TAG: Record<Status, string> = {
  TODO: "tag-gray", IN_PROGRESS: "tag-blue", DONE: "tag-green", OVERDUE: "tag-red", CANCELLED: "tag-gray",
};
const DOT: Record<Status, string> = {
  TODO: "bg-faint", IN_PROGRESS: "bg-accent", DONE: "bg-ok", OVERDUE: "bg-danger", CANCELLED: "bg-faint",
};

export function StatusBadge({ status }: { status: Status }) {
  return (
    <span className={`tag ${STATUS_TAG[status]}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${DOT[status]}`} aria-hidden />
      {STATUS_LABEL[status]}
    </span>
  );
}

const PRIORITY_TAG: Record<Priority, string> = { LOW: "tag-gray", MEDIUM: "tag-yellow", HIGH: "tag-orange", URGENT: "tag-red" };

export function PriorityMark({ priority }: { priority: Priority }) {
  return <span className={`tag ${PRIORITY_TAG[priority]}`}>{PRIORITY_LABEL[priority]}</span>;
}
