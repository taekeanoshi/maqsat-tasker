import { Link } from "react-router-dom";
import { ErrorState, Loading, Empty } from "../components/States";
import { useDashboard } from "../hooks/useApi";
import { useWorkspace } from "../hooks/useWorkspace";
import { displayName, fmtTime, relativeDay } from "../utils/format";

export default function Dashboard() {
  const { group } = useWorkspace();
  const { data, isLoading, error, refetch } = useDashboard(group?.id);
  if (isLoading || !group) return <Loading />;
  if (error || !data) return <ErrorState error={error} onRetry={refetch} />;
  const tz = data.group.timezone;
  const s = data.stats;

  return (
    <div>
      <h1 className="text-[22px] font-bold">Maqsat Tasker</h1>
      <dl className="mt-4 grid grid-cols-4 divide-x divide-line rounded-xl bg-surface py-3 text-center">
        {[
          [s.active, "активных"], [s.today, "сегодня"], [s.overdue, "просрочено"], [s.done_week, "за неделю"],
        ].map(([n, label]) => (
          <div key={label as string} className="px-1">
            <dt className="sr-only">{label}</dt>
            <dd className={`tnum text-[22px] font-semibold ${label === "просрочено" && Number(n) > 0 ? "text-danger" : ""}`}>{n}</dd>
            <dd className="text-[12px] text-hint">{label}</dd>
          </div>
        ))}
      </dl>

      <div className="mt-7 flex items-baseline justify-between">
        <h2 className="text-[17px] font-semibold">Ближайшие задачи</h2>
        <Link to="/my" className="text-[14px] text-accent">Мои задачи</Link>
      </div>

      {data.upcoming.length === 0 ? (
        <Empty action={<Link to="/tasks/new" className="btn-primary">Создать задачу</Link>}>
          Впереди нет задач с дедлайном.
        </Empty>
      ) : (
        <ol className="relative mt-3 border-l-2 border-line pl-0">
          {data.upcoming.map((t) => (
            <li key={t.id} className="relative">
              <Link to={`/tasks/${t.id}`} className="flex items-baseline gap-4 py-3 pl-5">
                <span className="absolute -left-[5px] top-[22px] h-2 w-2 rounded-full bg-accent" aria-hidden />
                <span className="w-[76px] shrink-0">
                  <span className="tnum block text-[28px] font-semibold leading-none tracking-tight">{fmtTime(t.deadline!, tz)}</span>
                  <span className="mt-1 block text-[12px] text-hint">{relativeDay(t.deadline!, tz)}</span>
                </span>
                <span className="min-w-0">
                  <span className="block truncate text-[16px] font-medium">{t.title}</span>
                  <span className="block text-[13px] text-hint">{displayName(t.assignee)}</span>
                </span>
              </Link>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
