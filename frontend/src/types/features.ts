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

export type Lead = "AT" | "H1" | "D1" | "CUSTOM";
export interface Reminder {
  id: string; text: string; event_at: string; remind_at: string; lead: Lead;
  status: "PENDING" | "SENT" | "FAILED" | "CANCELLED"; repeat: Repeat; repeat_label: string;
}
export interface Reminders { active: Reminder[]; recent: Reminder[]; dm_enabled: boolean }

export type Repeat = "NONE" | "DAILY" | "WEEKDAYS" | "WEEKLY" | "MONTHLY" | "YEARLY";
export interface PersonalItem { id: string; list_id: string; title: string; done: boolean; due_at: string | null }
export interface PersonalList { id: string; title: string; kind: "INBOX" | "LIST"; emoji: string | null; items: PersonalItem[] }
export interface PlanBlock { start: string; end: string; title: string; kind: "task" | "item" | "extra" | "reminder"; due: string | null; late: boolean }
export interface DayPlan { blocks: PlanBlock[]; skipped: string[]; note: string | null; accepted: boolean }
export interface Focus {
  active: boolean; status: "RUNNING" | "BREAK" | "WAITING" | null; minutes: number | null; ends_at: string | null;
  label: string | null; round: number | null; today_seconds: number;
}

export interface Meal { id: string; title: string; kcal: number; protein: number | null; fat: number | null; carbs: number | null; source: "PHOTO" | "MANUAL"; eaten_at: string }
export interface DayValue { date: string; value: number }
export interface Health {
  water_goal_ml: number; glass_ml: number; glasses_goal: number; glasses_done: number; water_ml: number;
  kcal_goal: number | null; kcal_today: number; protein_today: number; fat_today: number; carbs_today: number;
  meals: Meal[]; water_week: DayValue[]; kcal_week: DayValue[]; ai_enabled: boolean;
}
