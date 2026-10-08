import { Link } from "react-router-dom";
import { IconBell, IconChart, IconChevron, IconInbox, IconRepeat, IconUsers } from "../components/Icons";
import { Counter, Stagger, StaggerItem, m } from "../components/motion";
import { Empty, ErrorState, Loading, PageHeader } from "../components/States";
import { useDashboard, useMe } from "../hooks/useApi";
import { useReminders } from "../hooks/useFeatures";
import { useWorkspace } from "../hooks/useWorkspace";
import { displayName, fmtTime, isToday, relativeDay } from "../utils/format";

function greeting(): [string, string] {
  const h = new Date().getHours();
  if (h < 5) return ["🌙", "Доброй ночи"];
  if (h < 12) return ["🌅", "Доброе утро"];
  if (h < 18) return ["☀️", "Добрый день"];
  return ["🌇", "Добрый вечер"];
}

export default function Dashboard() {
  const { group } = useWorkspace();
  const { data: me } = useMe();
  const { data, isLoading, error, refetch } = useDashboard(group?.id);
  const { data: rem } = useReminders();
  if (isLoading || !group) return <Loading />;
  if (error || !data) return <ErrorState error={error} onRetry={refetch} />;
  const tz = data.group.timezone;
  const s = data.stats;
  const [icon, hello] = greeting();
  const todayReminders = (rem?.active ?? []).filter((r) => isToday(r.event_at, tz));

  const stats: [number, string, string][] = [
    [s.active, "в работе", ""], [s.today, "на сегодня", ""],
    [s.overdue, "просрочено", s.overdue > 0 ? "text-danger" : ""], [s.done_week, "закрыто за неделю", "text-ok"],
  ];

  return (
    <div>
      <PageHeader icon={icon} title={`${hello}${me?.first_name ? `, ${me.first_name}` : ""}`} subtitle={data.group.title ?? undefined} />

      <Stagger className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:gap-3">
        {stats.map(([n, label, tone]) => (
          <StaggerItem key={label} className="card px-3 py-2.5">
            <Counter value={n} className={`block text-[26px] font-semibold leading-tight ${tone}`} />
            <span className="text-[12.5px] text-hint">{label}</span>
          </StaggerItem>
        ))}
      </Stagger>

      {todayReminders.length > 0 && (
        <m.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.15 }}>
          <Link to="/reminders" className="callout mt-4 items-start hover:bg-hover">
            <span aria-hidden>🔔</span>
            <span className="min-w-0 flex-1">
              <span className="block font-medium">Напоминания на сегодня</span>
              {todayReminders.slice(0, 3).map((r) => (
                <span key={r.id} className="block truncate text-hint"><span className="tnum">{fmtTime(r.event_at, tz)}</span> · {r.text}</span>
              ))}
            </span>
          </Link>
        </m.div>
      )}

      <div className="lg:mt-2 lg:grid lg:grid-cols-[minmax(0,1fr)_300px] lg:gap-10">
      <section>
      <div className="mt-8 flex items-baseline justify-between px-2">
        <h2 className="text-[13px] font-medium text-hint">Ближайшие дедлайны</h2>
        <Link to="/my" className="text-[13px] text-hint hover:text-fg">Мои задачи →</Link>
      </div>
      <div className="mt-1 h-px bg-line" />

      {data.upcoming.length === 0 ? (
        <Empty icon="🏝" action={<Link to="/tasks/new" className="btn-quiet">+ Новая задача</Link>}>Впереди нет задач с дедлайном.</Empty>
      ) : (
        <Stagger as="ol" className="mt-1">
          {data.upcoming.map((t) => (
            <StaggerItem as="li" key={t.id}>
              <Link to={`/tasks/${t.id}`} className="row gap-3 py-2">
                <span className="w-[64px] shrink-0">
                  <span className="tnum block text-[20px] font-semibold leading-none tracking-tight">{fmtTime(t.deadline!, tz)}</span>
                  <span className="mt-1 block text-[11.5px] text-hint">{relativeDay(t.deadline!, tz)}</span>
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[15px]">{t.title}</span>
                  <span className="block truncate text-[12.5px] text-hint">{displayName(t.assignee)}</span>
                </span>
                <IconChevron size={16} className="text-faint" />
              </Link>
            </StaggerItem>
          ))}
        </Stagger>
      )}

      </section>
      <aside>
      <h2 className="mt-8 px-2 text-[13px] font-medium text-hint">Разделы</h2>
      <div className="mt-1 h-px bg-line" />
      <Stagger className="mt-3 grid grid-cols-2 gap-2 lg:grid-cols-1">
        {([
          ["/personal", "Личное", IconInbox, "tag-orange"],
          ["/reminders", "Напоминания", IconBell, "tag-yellow"],
          ["/team", "Команда", IconUsers, "tag-blue"],
          ["/stats", "Статистика", IconChart, "tag-purple"],
          ["/repeats", "Повторы", IconRepeat, "tag-green"],
        ] as const).map(([to, label, Icon, tone]) => (
          <StaggerItem key={to}>
            <m.div whileHover={{ y: -2 }} whileTap={{ scale: 0.97 }}>
              <Link to={to} className="card flex items-center gap-2.5 p-3 hover:bg-hover">
                <span className={`flex h-8 w-8 items-center justify-center rounded-md ${tone}`}><Icon size={18} /></span>
                <span className="text-[14px] font-medium">{label}</span>
              </Link>
            </m.div>
          </StaggerItem>
        ))}
      </Stagger>
      <p className="mt-6 hidden px-2 text-[12px] text-faint lg:block">
        Горячие клавиши: <kbd className="tag tag-gray">N</kbd> новая задача · <kbd className="tag tag-gray">/</kbd> поиск · <kbd className="tag tag-gray">Esc</kbd> назад
      </p>
      </aside>
      </div>
    </div>
  );
}
