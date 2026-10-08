import { useState, type FormEvent } from "react";
import { ApiError } from "../api/client";
import { IconBell, IconCalendar, IconTrash } from "../components/Icons";
import { AnimatePresence, m } from "../components/motion";
import { Empty, ErrorState, Loading, PageHeader } from "../components/States";
import { useReminderMutations, useReminders } from "../hooks/useFeatures";
import { haptic, openBotChat, openExternal } from "../telegram/webapp";
import type { Lead, Reminder, Repeat } from "../types/features";
import { gcalLink } from "../utils/calendar";
import { dayKey, fmtTime, relativeDay } from "../utils/format";

const TZ = import.meta.env.VITE_DEFAULT_TZ ?? "Asia/Almaty"; // the backend reads naive times in this zone
const BOT = import.meta.env.VITE_BOT_USERNAME ?? "maksatasker_bot";
const LEADS: [Lead, string, number][] = [["AT", "В это время", 0], ["H1", "За 1 час", 3_600_000], ["D1", "За 1 день", 86_400_000], ["CUSTOM", "Своё время", 0]];
const LEAD_LABEL: Record<Lead, string> = { AT: "в это время", H1: "за 1 час", D1: "за 1 день", CUSTOM: "своё время" };
const REPEATS: [Repeat, string][] = [["NONE", "Один раз"], ["DAILY", "Каждый день"], ["WEEKDAYS", "По будням"],
  ["WEEKLY", "Каждую неделю"], ["MONTHLY", "Каждый месяц"], ["YEARLY", "Каждый год"]];

/** 'YYYY-MM-DD' + 'HH:MM' in TZ -> epoch ms (TZ has no DST: fixed offset taken from Intl). */
function toEpoch(date: string, time: string): number {
  const guess = Date.parse(`${date}T${time}:00Z`);
  const parts = new Intl.DateTimeFormat("en-US", { timeZone: TZ, hour12: false, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" })
    .formatToParts(new Date(guess)).reduce<Record<string, string>>((a, p) => ({ ...a, [p.type]: p.value }), {});
  const asLocal = Date.parse(`${parts.year}-${parts.month}-${parts.day}T${parts.hour === "24" ? "00" : parts.hour}:${parts.minute}:00Z`);
  return guess - (asLocal - guess);
}

export default function Reminders() {
  const { data, isLoading, error, refetch } = useReminders();
  const mut = useReminderMutations();
  const tomorrow = dayKey(new Date(Date.now() + 86_400_000), TZ);
  const [text, setText] = useState("");
  const [date, setDate] = useState(tomorrow);
  const [time, setTime] = useState("10:00");
  const [lead, setLead] = useState<Lead>("AT");
  const [cDate, setCDate] = useState(tomorrow);
  const [cTime, setCTime] = useState("09:00");
  const [open, setOpen] = useState(false);
  const [repeat, setRepeat] = useState<Repeat>("NONE");

  if (isLoading) return <Loading />;
  if (error || !data) return <ErrorState error={error} onRetry={refetch} />;

  const eventMs = date && time ? toEpoch(date, time) : NaN;
  // a repeating reminder rolls to the next occurrence, so every lead is possible; "own time" is one-off only
  const leadOk = (l: Lead, ms: number) => (l === "CUSTOM" ? repeat === "NONE" : repeat !== "NONE" || eventMs - ms > Date.now());
  const valid = text.trim() && !Number.isNaN(eventMs) && (eventMs > Date.now() || repeat !== "NONE") &&
    (lead !== "CUSTOM" || toEpoch(cDate, cTime) > Date.now());

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!valid) return;
    mut.create.mutate(
      { text: text.trim(), event_at: `${date}T${time}:00`, lead, repeat,
        remind_at: lead === "CUSTOM" ? `${cDate}T${cTime}:00` : undefined },
      { onSuccess: () => { haptic.success(); setText(""); setOpen(false); }, onError: () => haptic.error() },
    );
  };

  return (
    <div>
      <PageHeader icon="🔔" title="Напоминания" subtitle={<>Приходят вам в личку — даже в тихие часы. Или просто напишите боту: «напомни завтра в 10 позвонить маме».</>}
        right={!open && <m.button whileTap={{ scale: 0.95 }} className="btn-primary" onClick={() => setOpen(true)}>+ Новое</m.button>} />

      {!data.dm_enabled && (
        <div className="callout mb-5">
          <span aria-hidden>💬</span>
          <div>
            <p>Чтобы бот смог написать вам, откройте его и нажмите «Старт».</p>
            <button className="btn-quiet mt-2" onClick={() => openBotChat(BOT)}>Открыть @{BOT}</button>
          </div>
        </div>
      )}

      <AnimatePresence initial={false}>
        {open && (
          <m.form key="form" onSubmit={submit} initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }} className="overflow-hidden">
            <div className="card mb-6 space-y-3 p-4 shadow-pop">
              <input className="w-full bg-transparent text-[18px] font-semibold outline-none placeholder:text-faint" autoFocus
                placeholder="О чём напомнить?" maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} aria-label="Текст" />
              <div className="grid grid-cols-2 gap-2">
                <input type="date" className="field tnum" value={date} onChange={(e) => setDate(e.target.value)} aria-label="Дата" />
                <input type="time" className="field tnum" value={time} onChange={(e) => setTime(e.target.value)} aria-label="Время" />
              </div>
              <div>
                <p className="mb-1.5 text-[12.5px] text-hint">Повтор</p>
                <div className="flex flex-wrap gap-1.5">
                  {REPEATS.map(([key, label]) => (
                    <button type="button" key={key} aria-pressed={repeat === key}
                      onClick={() => { haptic.tap(); setRepeat(key); if (key !== "NONE" && lead === "CUSTOM") setLead("AT"); }}
                      className={`relative rounded-md border px-2.5 py-1 text-[13px] ${repeat === key ? "border-transparent font-medium" : "border-line"}`}>
                      {repeat === key && <m.span layoutId="repeat-pill" className="absolute inset-0 rounded-md tag-purple" />}
                      <span className="relative">{key !== "NONE" && "🔁 "}{label}</span>
                    </button>
                  ))}
                </div>
              </div>
              <div>
                <p className="mb-1.5 text-[12.5px] text-hint">Когда прислать</p>
                <div className="flex flex-wrap gap-1.5">
                  {LEADS.map(([key, label, ms]) => (
                    <button type="button" key={key} disabled={!leadOk(key, ms)} onClick={() => { haptic.tap(); setLead(key); }}
                      aria-pressed={lead === key}
                      className={`relative rounded-md border px-2.5 py-1 text-[13px] disabled:opacity-35 ${lead === key ? "border-transparent font-medium text-accent-fg" : "border-line"}`}>
                      {lead === key && <m.span layoutId="lead-pill" className="absolute inset-0 rounded-md bg-accent" />}
                      <span className="relative">{label}</span>
                    </button>
                  ))}
                </div>
              </div>
              <AnimatePresence initial={false}>
                {lead === "CUSTOM" && (
                  <m.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }}
                    className="grid grid-cols-2 gap-2 overflow-hidden">
                    <input type="date" className="field tnum" value={cDate} onChange={(e) => setCDate(e.target.value)} aria-label="Дата отправки" />
                    <input type="time" className="field tnum" value={cTime} onChange={(e) => setCTime(e.target.value)} aria-label="Время отправки" />
                  </m.div>
                )}
              </AnimatePresence>
              {mut.create.error && (
                <p className="text-[13.5px] text-danger" role="alert">
                  {mut.create.error instanceof ApiError ? mut.create.error.message : "Не удалось сохранить."}
                </p>
              )}
              <div className="flex justify-end gap-2 pt-1">
                <button type="button" className="btn-ghost" onClick={() => setOpen(false)}>Отмена</button>
                <button type="submit" className="btn-primary" disabled={!valid || mut.create.isPending}>
                  {mut.create.isPending ? "Сохраняем…" : "Сохранить"}
                </button>
              </div>
            </div>
          </m.form>
        )}
      </AnimatePresence>

      <h2 className="section-title">Предстоящие <span className="text-faint">{data.active.length}</span></h2>
      <div className="h-px bg-line" />
      {data.active.length === 0 ? (
        <Empty icon="🕊">Активных напоминаний нет. Создайте здесь или командой /remind в чате.</Empty>
      ) : (
        <ul>
          <AnimatePresence initial={false}>
            {data.active.map((r) => <Row key={r.id} r={r} onCancel={() => { haptic.tap(); mut.cancel.mutate(r.id); }} />)}
          </AnimatePresence>
        </ul>
      )}

      {data.recent.length > 0 && (
        <>
          <h2 className="section-title mt-8">Недавние</h2>
          <div className="h-px bg-line" />
          <ul>
            {data.recent.map((r) => (
              <li key={r.id} className="row gap-3 py-2 text-hint">
                <span className="tnum w-[64px] shrink-0 text-[13px]">{relativeDay(r.event_at, TZ)}</span>
                <span className="min-w-0 flex-1 truncate text-[14px] line-through decoration-faint">{r.text}</span>
                {r.status === "FAILED" && <span className="tag tag-red">не доставлено</span>}
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

function Row({ r, onCancel }: { r: Reminder; onCancel: () => void }) {
  return (
    <m.li layout initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, x: 40, transition: { duration: 0.2 } }} className="group border-b border-line">
      <div className="row items-start gap-3 py-2.5">
        <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-md tag-yellow"><IconBell size={16} /></span>
        <span className="min-w-0 flex-1">
          <span className="block text-[15px] leading-snug">{r.text}</span>
          <span className="tnum mt-0.5 block text-[12.5px] text-hint">
            {r.repeat && r.repeat !== "NONE" ? <>🔁 {r.repeat_label}</> : <>{relativeDay(r.event_at, TZ)}, {fmtTime(r.event_at, TZ)}</>} · пришлю {LEAD_LABEL[r.lead]}
            {r.lead === "CUSTOM" && ` (${relativeDay(r.remind_at, TZ)}, ${fmtTime(r.remind_at, TZ)})`}
          </span>
        </span>
        <button aria-label="В Google Calendar" title="В Google Calendar" className="rounded p-1.5 text-hint hover:bg-hover hover:text-fg"
          onClick={() => openExternal(gcalLink(r.text, new Date(r.event_at), undefined, "Напоминание из Maqsat Tasker", r.repeat))}>
          <IconCalendar size={17} />
        </button>
        <button aria-label="Удалить напоминание" className="rounded p-1.5 text-hint hover:bg-hover hover:text-danger" onClick={onCancel}>
          <IconTrash size={17} />
        </button>
      </div>
    </m.li>
  );
}
