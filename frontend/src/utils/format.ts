import type { Priority, Status, User } from "../types/api";

export const STATUS_LABEL: Record<Status, string> = {
  TODO: "К выполнению", IN_PROGRESS: "В работе", DONE: "Выполнено", OVERDUE: "Просрочено", CANCELLED: "Отменено",
};
export const STATUS_TONE: Record<Status, string> = {
  TODO: "text-hint", IN_PROGRESS: "text-warn", DONE: "text-ok", OVERDUE: "text-danger", CANCELLED: "text-hint",
};
export const PRIORITY_LABEL: Record<Priority, string> = { LOW: "Низкий", MEDIUM: "Средний", HIGH: "Высокий", URGENT: "Срочный" };
export const PRIORITIES: Priority[] = ["LOW", "MEDIUM", "HIGH", "URGENT"];
export const ACTIVE: Status[] = ["TODO", "IN_PROGRESS", "OVERDUE"];

export function displayName(u: User | null | undefined): string {
  if (!u) return "Не назначено";
  const full = [u.first_name, u.last_name].filter(Boolean).join(" ");
  return full || (u.username ? `@${u.username}` : "Без имени");
}

const fmt = (tz: string, opts: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("ru-RU", { timeZone: tz, ...opts });

export const fmtTime = (iso: string, tz: string) => fmt(tz, { hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
export const fmtDate = (iso: string, tz: string) => fmt(tz, { day: "numeric", month: "long" }).format(new Date(iso));
export const fmtDateShort = (iso: string, tz: string) => fmt(tz, { day: "numeric", month: "short" }).format(new Date(iso));

/** YYYY-MM-DD of an instant in the given timezone. */
export function dayKey(d: Date | string, tz: string): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit" })
    .format(typeof d === "string" ? new Date(d) : d);
}

export function relativeDay(iso: string, tz: string): string {
  const today = dayKey(new Date(), tz);
  const tomorrow = dayKey(new Date(Date.now() + 86_400_000), tz);
  const key = dayKey(iso, tz);
  if (key === today) return "сегодня";
  if (key === tomorrow) return "завтра";
  return fmtDateShort(iso, tz);
}

export function isToday(iso: string | null, tz: string): boolean {
  return !!iso && dayKey(iso, tz) === dayKey(new Date(), tz);
}

export function withinDays(iso: string | null, days: number): boolean {
  if (!iso) return false;
  const t = new Date(iso).getTime();
  return t >= Date.now() && t <= Date.now() + days * 86_400_000;
}
