import { ErrorState, Empty, Loading } from "../components/States";
import { TaskCard } from "../components/TaskCard";
import { useMe, useTasks } from "../hooks/useApi";
import { useWorkspace } from "../hooks/useWorkspace";
import { isToday } from "../utils/format";
import type { Task } from "../types/api";

const byDeadline = (a: Task, b: Task) =>
  (a.deadline ? Date.parse(a.deadline) : Infinity) - (b.deadline ? Date.parse(b.deadline) : Infinity);

export default function MyTasks() {
  const { group } = useWorkspace();
  const { data: me } = useMe();
  const { data = [], isLoading, error, refetch } = useTasks(me ? group?.id : undefined, { assignee_id: me?.id });
  if (isLoading || !me || !group) return <Loading />;
  if (error) return <ErrorState error={error} onRetry={refetch} />;
  const tz = group.timezone;
  const active = data.filter((t) => t.status === "TODO" || t.status === "IN_PROGRESS").sort(byDeadline);
  const sections: [string, Task[]][] = [
    ["🔥 Просрочено", data.filter((t) => t.status === "OVERDUE").sort(byDeadline)],
    ["📅 Сегодня", active.filter((t) => isToday(t.deadline, tz))],
    ["⏳ Предстоящие", active.filter((t) => !isToday(t.deadline, tz))],
    ["✅ Выполнено", data.filter((t) => t.status === "DONE").slice(-10).reverse()],
  ];

  return (
    <div>
      <h1 className="mb-4 text-[22px] font-bold">Мои задачи</h1>
      {data.length === 0 ? <Empty>На вас пока нет задач в этой группе.</Empty> : sections.map(([title, items]) =>
        items.length ? (
          <section key={title} className="mb-6">
            <h2 className="mb-2 text-[15px] font-semibold">{title} <span className="text-hint">{items.length}</span></h2>
            <div className="space-y-2">{items.map((t) => <TaskCard key={t.id} task={t} tz={tz} />)}</div>
          </section>
        ) : null)}
    </div>
  );
}
