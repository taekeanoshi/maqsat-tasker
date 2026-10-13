import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ApiError } from "../api/client";
import { IconBell, IconCheck, IconPlus, IconTrash, IconX } from "../components/Icons";
import { AnimatePresence, Stagger, StaggerItem, m } from "../components/motion";
import { ErrorState, Loading, PageHeader } from "../components/States";
import { useAcceptPlan, useFocus, useFocusMutations, useListMutations, useLists, usePlan } from "../hooks/usePersonal";
import { haptic, confirmAction } from "../telegram/webapp";
import type { Focus, PersonalList } from "../types/features";
import { dayKey, fmtTime, relativeDay } from "../utils/format";

const TZ = import.meta.env.VITE_DEFAULT_TZ ?? "Asia/Almaty";

function useNow(active: boolean) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!active) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [active]);
  return now;
}

const fmtDur = (sec: number) => {
  const mins = Math.round(sec / 60);
  return mins >= 60 ? `${Math.floor(mins / 60)} ч ${mins % 60} мин` : `${mins} мин`;
};

export default function Personal() {
  return (
    <div>
      <PageHeader icon="🧘" title="Личное" subtitle="Ваши дела, списки, план дня и фокус — видите только вы." />
      <div className="grid gap-3 lg:grid-cols-2">
        <FocusCard />
        <PlanCard />
      </div>
      <Link to="/personal/health" className="callout mt-3 items-center hover:bg-hover">
        <span className="flex h-7 w-7 items-center justify-center rounded-md tag-blue" aria-hidden>💧</span>
        <span className="flex-1 font-medium">Здоровье</span>
        <span className="text-[12.5px] text-hint">вода и еда →</span>
      </Link>
      <Link to="/reminders" className="callout mt-3 items-center hover:bg-hover">
        <span className="flex h-7 w-7 items-center justify-center rounded-md tag-yellow"><IconBell size={16} /></span>
        <span className="flex-1 font-medium">Напоминания</span>
        <span className="text-[12.5px] text-hint">в т.ч. повторяющиеся →</span>
      </Link>
      <Lists />
    </div>
  );
}

/* ------------------------------------------------------------------ focus */

function Ring({ progress }: { progress: number }) {
  const r = 26, c = 2 * Math.PI * r;
  return (
    <svg width="64" height="64" viewBox="0 0 64 64" className="-rotate-90" aria-hidden>
      <circle cx="32" cy="32" r={r} fill="none" stroke="var(--line)" strokeWidth="5" />
      <m.circle cx="32" cy="32" r={r} fill="none" stroke="var(--accent)" strokeWidth="5" strokeLinecap="round"
        strokeDasharray={c} initial={false} animate={{ strokeDashoffset: c * (1 - progress) }} transition={{ duration: 0.9, ease: "linear" }} />
    </svg>
  );
}

function FocusCard() {
  const { data } = useFocus();
  const mut = useFocusMutations();
  const [minutes, setMinutes] = useState(25);
  const [label, setLabel] = useState("");
  const f: Focus | undefined = data;
  const ticking = !!f?.active && !!f.ends_at;
  const now = useNow(ticking);
  const left = f?.ends_at ? Math.max(0, Math.round((Date.parse(f.ends_at) - now) / 1000)) : 0;
  const total = f?.status === "RUNNING" ? (f.minutes ?? 25) * 60 : 5 * 60;
  const err = mut.start.error || mut.stop.error;

  return (
    <section className="card p-4">
      <div className="flex items-center justify-between">
        <h2 className="text-[14px] font-semibold">🎯 Фокус</h2>
        {f && <span className="text-[12.5px] text-hint">сегодня: {fmtDur(f.today_seconds)}</span>}
      </div>
      <AnimatePresence mode="wait" initial={false}>
        {f?.active ? (
          <m.div key="on" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }}
            className="mt-3 flex items-center gap-4">
            {f.status !== "WAITING" && (
              <div className="relative">
                <Ring progress={total ? 1 - left / total : 0} />
                <span className="tnum absolute inset-0 flex items-center justify-center text-[13px] font-semibold">
                  {String(Math.floor(left / 60)).padStart(2, "0")}:{String(left % 60).padStart(2, "0")}
                </span>
              </div>
            )}
            <div className="min-w-0 flex-1">
              <p className="font-medium">
                {f.status === "RUNNING" ? `Раунд ${f.round} · ${f.minutes} мин` : f.status === "BREAK" ? "Перерыв ☕" : "Ещё раунд?"}
              </p>
              {f.label && <p className="truncate text-[13px] text-hint">{f.label}</p>}
              <div className="mt-2 flex gap-2">
                {f.status !== "RUNNING" && (
                  <button className="btn-primary px-2.5 py-1" onClick={() => { haptic.tap(); mut.start.mutate({ minutes: f.minutes ?? 25 }); }}>
                    ▶ Ещё {f.minutes} мин
                  </button>
                )}
                <button className="btn-quiet px-2.5 py-1" onClick={() => { haptic.tap(); mut.stop.mutate(); }}>⏹ Стоп</button>
              </div>
            </div>
          </m.div>
        ) : (
          <m.div key="off" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }} className="mt-3">
            <div className="flex gap-1.5">
              {[25, 50, 90].map((n) => (
                <button key={n} onClick={() => setMinutes(n)} aria-pressed={minutes === n}
                  className={`relative rounded-md border px-2.5 py-1 text-[13px] ${minutes === n ? "border-transparent font-medium text-accent-fg" : "border-line"}`}>
                  {minutes === n && <m.span layoutId="focus-pill" className="absolute inset-0 rounded-md bg-accent" />}
                  <span className="relative">{n} мин</span>
                </button>
              ))}
            </div>
            <div className="mt-2 flex gap-2">
              <input className="field py-1.5" placeholder="Над чем работаем? (необязательно)" maxLength={200}
                value={label} onChange={(e) => setLabel(e.target.value)} aria-label="Задача для фокуса" />
              <m.button whileTap={{ scale: 0.95 }} className="btn-primary shrink-0" disabled={mut.start.isPending}
                onClick={() => { haptic.success(); mut.start.mutate({ minutes, label: label.trim() || undefined }); setLabel(""); }}>
                Старт
              </m.button>
            </div>
            <p className="mt-2 text-[12px] text-faint">Бот напишет в личку, когда пора отдохнуть (точность — около минуты).</p>
          </m.div>
        )}
      </AnimatePresence>
      {err && <p className="mt-2 text-[13px] text-danger" role="alert">{err instanceof ApiError ? err.message : "Не получилось."}</p>}
    </section>
  );
}

/* ------------------------------------------------------------------ plan */

const KIND_ICON = { task: "📌", item: "📥", extra: "💡", reminder: "🔔" } as const;

function PlanCard() {
  const [open, setOpen] = useState(false);
  const { data: plan, isFetching, refetch } = usePlan(open);
  const accept = useAcceptPlan();
  const work = plan?.blocks.filter((b) => b.kind !== "reminder") ?? [];

  return (
    <section className="card p-4">
      <div className="flex items-center justify-between">
        <h2 className="text-[14px] font-semibold">🗓 План дня</h2>
        {open && <button className="btn-ghost px-2 py-0.5 text-[12.5px]" onClick={() => refetch()} disabled={isFetching}>🔄 Пересобрать</button>}
      </div>
      {!open ? (
        <>
          <p className="mt-2 text-[13px] text-hint">Соберу расписание из ваших задач на сегодня, личных дел и напоминаний.</p>
          <m.button whileTap={{ scale: 0.97 }} className="btn-quiet mt-3" onClick={() => { haptic.tap(); setOpen(true); }}>Собрать план</m.button>
        </>
      ) : !plan ? (
        <div className="mt-3 space-y-2">{[0.8, 0.6, 0.7].map((w, i) => <div key={i} className="skeleton h-5" style={{ width: `${w * 100}%` }} />)}</div>
      ) : plan.note ? (
        <p className="mt-3 text-[14px] text-hint">{plan.note}</p>
      ) : (
        <>
          <Stagger as="ol" className="relative mt-3 border-l border-line">
            {plan.blocks.map((b, i) => (
              <StaggerItem as="li" key={`${b.start}-${i}`} className="relative py-1.5 pl-4">
                <span className={`absolute -left-[4.5px] top-[13px] h-2 w-2 rounded-full ${b.kind === "reminder" ? "bg-warn" : b.late ? "bg-danger" : "bg-accent"}`} aria-hidden />
                <span className="tnum mr-2 text-[12.5px] text-hint">
                  {fmtTime(b.start, TZ)}{b.kind !== "reminder" && `–${fmtTime(b.end, TZ)}`}
                </span>
                <span className="text-[14px]">{KIND_ICON[b.kind]} {b.title}</span>
                {b.due && <span className={`ml-1 text-[12px] ${b.late ? "text-danger" : "text-faint"}`}>до {fmtTime(b.due, TZ)}{b.late && " ⚠️"}</span>}
              </StaggerItem>
            ))}
          </Stagger>
          {plan.skipped.length > 0 && <p className="mt-2 text-[12.5px] text-hint">⏭ Не поместилось: {plan.skipped.join(", ")}</p>}
          {work.length > 0 && (
            plan.accepted ? (
              <p className="mt-3 flex items-center gap-1.5 text-[13px] text-ok"><IconCheck size={16} /> Принято — напомню о начале каждого блока</p>
            ) : (
              <m.button whileTap={{ scale: 0.97 }} className="btn-primary mt-3" disabled={accept.isPending}
                onClick={() => accept.mutate(undefined, { onSuccess: () => haptic.success() })}>
                Принять — напоминать о начале блоков
              </m.button>
            )
          )}
        </>
      )}
    </section>
  );
}

/* ------------------------------------------------------------------ lists */

function Lists() {
  const { data, isLoading, error, refetch } = useLists();
  const mut = useListMutations();
  const [activeId, setActiveId] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const lists = data ?? [];
  const active = lists.find((l) => l.id === activeId) ?? lists[0];

  if (isLoading) return <div className="mt-8"><Loading /></div>;
  if (error) return <ErrorState error={error} onRetry={refetch} />;

  const create = (e: FormEvent) => {
    e.preventDefault();
    if (!newTitle.trim()) return;
    mut.createList.mutate(newTitle.trim(), {
      onSuccess: (l) => { setActiveId(l.id); setCreating(false); setNewTitle(""); haptic.success(); },
    });
  };

  return (
    <section className="mt-8">
      <div className="-mx-4 flex items-center gap-1 overflow-x-auto border-b border-line px-4" role="tablist" aria-label="Списки">
        {lists.map((l) => {
          const open = l.items.filter((i) => !i.done).length;
          return (
            <button key={l.id} role="tab" aria-selected={active?.id === l.id} onClick={() => { haptic.tap(); setActiveId(l.id); }}
              className={`relative shrink-0 px-2 pb-2 pt-1 text-[14px] ${active?.id === l.id ? "font-medium text-fg" : "text-hint"}`}>
              {l.emoji ?? "📋"} {l.title}{open ? <span className="ml-1 text-faint">{open}</span> : null}
              {active?.id === l.id && <m.span layoutId="list-underline" className="absolute inset-x-1 -bottom-px h-[2px] rounded bg-fg" />}
            </button>
          );
        })}
        <button className="shrink-0 px-2 pb-2 pt-1 text-[14px] text-hint" onClick={() => setCreating((v) => !v)} aria-expanded={creating}>
          + Список
        </button>
      </div>
      <AnimatePresence initial={false}>
        {creating && (
          <m.form onSubmit={create} initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }}
            className="overflow-hidden">
            <div className="flex gap-2 pt-3">
              <input className="field" autoFocus placeholder="Покупки, поездка, книги…" maxLength={60} value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)} aria-label="Название списка" />
              <button className="btn-primary shrink-0" disabled={!newTitle.trim() || mut.createList.isPending}>Создать</button>
            </div>
          </m.form>
        )}
      </AnimatePresence>
      {active && <ListView key={active.id} list={active} />}
    </section>
  );
}

function ListView({ list }: { list: PersonalList }) {
  const mut = useListMutations();
  const [title, setTitle] = useState("");
  const [withDate, setWithDate] = useState(false);
  const [date, setDate] = useState(dayKey(new Date(), TZ));
  const [time, setTime] = useState("18:00");
  const items = useMemo(() => [...list.items].sort((a, b) => Number(a.done) - Number(b.done)), [list.items]);
  const done = list.items.filter((i) => i.done).length;
  const err = mut.addItem.error;

  const add = (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    mut.addItem.mutate(
      { listId: list.id, title: title.trim(), due_at: withDate ? `${date}T${time}:00` : undefined },
      { onSuccess: () => { setTitle(""); haptic.tap(); } },
    );
  };

  return (
    <div className="mt-2">
      <ul>
        <AnimatePresence initial={false}>
          {items.map((it) => {
            const overdue = !it.done && it.due_at && Date.parse(it.due_at) < Date.now();
            return (
              <m.li key={it.id} layout initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }}
                exit={{ opacity: 0, height: 0, transition: { duration: 0.18 } }} className="group overflow-hidden">
                <div className="row gap-2.5 py-2">
                  <m.button role="checkbox" aria-checked={it.done} aria-label={it.title} whileTap={{ scale: 0.8 }}
                    onClick={() => { haptic.tap(); mut.toggle.mutate(it); }}
                    className={`flex h-[18px] w-[18px] shrink-0 items-center justify-center rounded-[4px] border-[1.5px] transition-colors ${
                      it.done ? "border-accent bg-accent text-white" : overdue ? "border-danger" : "border-faint"}`}>
                    <AnimatePresence>{it.done && (
                      <m.span initial={{ scale: 0, rotate: -30 }} animate={{ scale: 1, rotate: 0 }} exit={{ scale: 0 }}><IconCheck size={12} strokeWidth={3} /></m.span>
                    )}</AnimatePresence>
                  </m.button>
                  <span className={`min-w-0 flex-1 text-[15px] ${it.done ? "text-hint line-through decoration-faint" : ""}`}>{it.title}</span>
                  {it.due_at && !it.done && (
                    <span className={`tnum shrink-0 text-[12px] ${overdue ? "font-medium text-danger" : "text-hint"}`}>
                      {relativeDay(it.due_at, TZ)}, {fmtTime(it.due_at, TZ)}
                    </span>
                  )}
                  <button aria-label={`Удалить «${it.title}»`} onClick={() => mut.remove.mutate(it.id)}
                    className="rounded p-0.5 text-faint opacity-60 hover:bg-hover hover:text-fg group-hover:opacity-100">
                    <IconX size={15} />
                  </button>
                </div>
              </m.li>
            );
          })}
        </AnimatePresence>
      </ul>
      {items.length === 0 && (
        <p className="px-2 py-6 text-center text-[14px] text-hint">
          {list.kind === "INBOX" ? "Пусто. Добавьте дело здесь или напишите боту: /add купить воды" : "Список пуст — добавьте первый пункт."}
        </p>
      )}

      <form onSubmit={add} className="mt-1">
        <div className="row gap-2.5 text-hint focus-within:text-fg">
          <IconPlus size={17} />
          <input className="w-full bg-transparent text-[15px] text-fg outline-none placeholder:text-faint"
            placeholder={list.kind === "INBOX" ? "Новое дело" : "Новый пункт"} maxLength={500} value={title}
            onChange={(e) => setTitle(e.target.value)} aria-label="Новый пункт" />
          {list.kind === "INBOX" && (
            <button type="button" onClick={() => setWithDate((v) => !v)} aria-pressed={withDate}
              className={`shrink-0 rounded px-1.5 py-0.5 text-[12px] ${withDate ? "tag-blue" : "text-faint hover:bg-hover"}`}>
              📅 срок
            </button>
          )}
          {title.trim() && <button type="submit" className="btn-ghost shrink-0 px-2 py-0.5" disabled={mut.addItem.isPending}>Добавить</button>}
        </div>
        <AnimatePresence initial={false}>
          {withDate && list.kind === "INBOX" && (
            <m.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }}
              className="grid grid-cols-2 gap-2 overflow-hidden px-2 pt-1">
              <input type="date" className="field tnum py-1.5" value={date} onChange={(e) => setDate(e.target.value)} aria-label="Дата" />
              <input type="time" className="field tnum py-1.5" value={time} onChange={(e) => setTime(e.target.value)} aria-label="Время" />
            </m.div>
          )}
        </AnimatePresence>
      </form>
      {err && <p className="mt-2 px-2 text-[13px] text-danger" role="alert">{err instanceof ApiError ? err.message : "Не удалось добавить."}</p>}

      <div className="mt-4 flex flex-wrap gap-2 px-1">
        {done > 0 && <button className="btn-ghost px-2 py-1 text-[13px]" onClick={() => mut.clearDone.mutate(list.id)}>🧹 Убрать выполненные ({done})</button>}
        {list.kind === "LIST" && (
          <button className="btn-ghost px-2 py-1 text-[13px] hover:text-danger"
            onClick={async () => { if (await confirmAction(`Удалить список «${list.title}»?`)) mut.deleteList.mutate(list.id); }}>
            <IconTrash size={14} /> Удалить список
          </button>
        )}
      </div>
      <p className="mt-3 px-2 text-[12px] text-faint">
        В боте: <code>/list {list.kind === "INBOX" ? "покупки" : list.title.toLowerCase()}</code> — список с галочками прямо в чате, ответом на него добавляются пункты.
      </p>
    </div>
  );
}
