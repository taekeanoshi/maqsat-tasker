export type Status = "TODO" | "IN_PROGRESS" | "DONE" | "OVERDUE" | "CANCELLED";
export type Priority = "LOW" | "MEDIUM" | "HIGH" | "URGENT";

export interface User { id: string; username: string | null; first_name: string | null; last_name: string | null }
export interface Me extends User { telegram_id: number; notifications_enabled: boolean }
export interface Group { id: string; title: string | null; timezone: string; role: string }
export interface Member { user: User; role: string; active: number; overdue: number }
export interface Task {
  id: string; short_id: string; group_id: string; title: string; description: string | null;
  status: Status; priority: Priority; deadline: string | null; completed_at: string | null; created_at: string;
  creator: User | null; assignee: User | null; can_complete: boolean; can_manage: boolean;
  subtasks_total: number; subtasks_done: number;
}
export interface Stats { active: number; today: number; overdue: number; done_week: number }
export interface Dashboard { group: Group; stats: Stats; upcoming: Task[] }
