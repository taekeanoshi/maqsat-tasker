import { PageHeader } from "../components/States";
import { Counter } from "../components/motion";
import { useState } from "react";
import { ErrorState, Empty, Loading } from "../components/States";
import { useAnalytics } from "../hooks/useFeatures";
import { useWorkspace } from "../hooks/useWorkspace";
import { displayName } from "../utils/format";

const PERIODS = [7, 30, 90];
const fmtHours = (h: number | null) => (h == null ? "—" : h < 48 ? `${Math.round(h)} ч` : `${(h / 24).toFixed(1)} дн`);

export default function Stats() {
  const { group } = useWorkspace();
  const [days, setDays] = useState(30);
  const { data, isLoading, error, refetch } = useAnalytics(group?.id, days);
  const maxActive = Math.max(1, ...(data?.members ?? []).map((m) => m.active));

  return (
    <div>
      <PageHeader icon="📈" title="Статистика" subtitle="Кто перегружен, кто закрывает вовремя" />
      <div className="inline-flex rounded-md bg-hover p-0.5" role="tablist" aria-label="Период">
        {PERIODS.map((p) => (
          <button key={p} role="tab" aria-selected={days === p} onClick={() => setDays(p)}
            className={`rounded px-3 py-1 text-[13px] ${days === p ? "bg-bg font-medium shadow-sm" : "text-hint"}`}>
            {p} дней
          </button>
        ))}
      </div>

      {isLoading ? <Loading /> : error || !data ? <ErrorState error={error} onRetry={refetch} /> : (
        <>
          <dl className="mt-4 grid grid-cols-2 gap-2">
            {([
              ["Закрыто", data.summary.done],
              ["Создано", data.summary.created],
              ["Вовремя", data.summary.on_time_pct == null ? "—" : `${data.summary.on_time_pct}%`],
              ["Средний срок", fmtHours(data.summary.avg_hours)],
            ] as [string, string | number][]).map(([label, value]) => (
              <div key={label} className="card px-4 py-3">
                <dt className="text-[13px] text-hint">{label}</dt>
                <dd className="tnum text-[24px] font-semibold leading-tight">{typeof value === "number" ? <Counter value={value} /> : value}</dd>
              </div>
            ))}
          </dl>

          <h2 className="mb-2 mt-7 text-[17px] font-semibold">Нагрузка</h2>
          {data.members.length === 0 ? <Empty>Участники появятся, когда напишут в группе.</Empty> : (
            <ul className="space-y-3">
              {data.members.map((m) => (
                <li key={m.user.id} className="card px-4 py-3">
                  <div className="flex items-baseline justify-between gap-3">
                    <span className="truncate text-[15px] font-medium">{displayName(m.user)}</span>
                    {m.overloaded && <span className="shrink-0 text-[12px] font-semibold text-danger">перегружен</span>}
                  </div>
                  <div className="mt-2 h-2 overflow-hidden rounded-full bg-bg" aria-hidden>
                    <div className={`h-full rounded-full ${m.overloaded ? "bg-danger" : "bg-accent"}`}
                      style={{ width: `${Math.round((100 * m.active) / maxActive)}%` }} />
                  </div>
                  <p className="tnum mt-1.5 text-[13px] text-hint">
                    в работе {m.active}
                    {m.overdue > 0 && <span className="text-danger"> · просрочено {m.overdue}</span>}
                    {" "}· закрыто {m.done}
                    {m.on_time_pct != null && ` · вовремя ${m.on_time_pct}%`}
                    {m.avg_hours != null && ` · ~${fmtHours(m.avg_hours)}`}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  );
}
