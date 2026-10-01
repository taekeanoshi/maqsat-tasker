import { ApiError } from "../api/client";
import { ErrorState, Empty, Loading } from "../components/States";
import { useRecurring, useStopRecurring } from "../hooks/useFeatures";
import { useWorkspace } from "../hooks/useWorkspace";
import { confirmAction, haptic } from "../telegram/webapp";
import { displayName, fmtDate, fmtTime } from "../utils/format";

const FREQ = { DAILY: "Каждый день", WEEKLY: "Каждую неделю", MONTHLY: "Каждый месяц" } as const;

export default function Repeats() {
  const { group } = useWorkspace();
  const { data, isLoading, error, refetch } = useRecurring(group?.id);
  const stop = useStopRecurring(group?.id);
  const tz = group?.timezone ?? "Asia/Almaty";
  if (isLoading) return <Loading />;
  if (error || !data) return <ErrorState error={error} onRetry={refetch} />;

  return (
    <div>
      <h1 className="mb-1 text-[22px] font-bold">Повторяющиеся задачи</h1>
      <p className="mb-4 text-[14px] text-hint">Новая задача появляется за сутки до дедлайна.</p>
      {data.length === 0 ? (
        <Empty>Пока нет. Создайте задачу командой /task в группе и на последнем шаге нажмите «Повтор».</Empty>
      ) : (
        <ul className="space-y-2">
          {data.map((r) => (
            <li key={r.id} className="rounded-xl bg-surface px-4 py-3">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-[16px] font-medium leading-snug">{r.title}</p>
                  <p className="mt-1 text-[13px] text-hint">
                    🔁 {FREQ[r.frequency]} · 👤 {displayName(r.assignee)}
                  </p>
                  <p className="tnum text-[13px] text-hint">
                    Следующий дедлайн: {fmtDate(r.next_deadline_at, tz)}, {fmtTime(r.next_deadline_at, tz)}
                  </p>
                </div>
                {r.can_stop && (
                  <button className="btn-danger shrink-0 px-3 py-2 text-[14px]" disabled={stop.isPending}
                    onClick={async () => {
                      if (await confirmAction(`Остановить «${r.title}»? Уже созданные задачи останутся.`))
                        stop.mutate(r.id, { onSuccess: () => haptic.success() });
                    }}>
                    Остановить
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      {stop.error && <p className="mt-3 text-[14px] text-danger" role="alert">{stop.error instanceof ApiError ? stop.error.message : "Не удалось остановить."}</p>}
    </div>
  );
}
