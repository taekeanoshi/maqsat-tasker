import type { Priority, User } from "./api";

export interface Subtask { id: string; task_id: string; title: string; done: boolean; position: number }
export interface MemberStat {
  user: User; active: number; overdue: number; done: number;
  avg_hours: number | null; on_time_pct: number | null; overloaded: boolean;
}
export interface Analytics {
  days: number;
  summary: { done: number; created: number; active: number; overdue: number; avg_hours: number | null; on_time_pct: number | null };
  members: MemberStat[];
}
export interface RecurringRule {
  id: string; title: string; frequency: "DAILY" | "WEEKLY" | "MONTHLY"; priority: Priority;
  next_deadline_at: string; assignee: User | null; creator: User | null; can_stop: boolean;
}
