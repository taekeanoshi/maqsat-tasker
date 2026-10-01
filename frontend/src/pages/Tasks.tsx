import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Filters, type FilterState } from "../components/Filters";
import { Empty, ErrorState, Loading } from "../components/States";
import { TaskCard } from "../components/TaskCard";
import { useMe, useMembers, useTasks, type TaskQuery } from "../hooks/useApi";
import { useWorkspace } from "../hooks/useWorkspace";
import { ACTIVE, displayName, isToday, withinDays } from "../utils/format";

export default function Tasks() {
  const { group } = useWorkspace();
  const [params] = useSearchParams();
  const { data: me } = useMe();
  const { data: members = [] } = useMembers(group?.id);
  const [f, setF] = useState<FilterState>({ preset: "all", q: "", assignee: params.get("assignee") ?? undefined });

  const query = useMemo<TaskQuery>(() => {
    let status: string[] | undefined;
    if (f.status) status = [f.status];
    else if (f.preset === "overdue") status = ["OVERDUE"];
    else if (f.preset === "done") status = ["DONE"];
    else if (f.preset === "today") status = ACTIVE;
    const assignee = f.preset === "mine" ? me?.id : f.assignee;
    return { status, assignee_id: assignee, priority: f.priority, q: f.q.trim() || undefined };
  }, [f, me?.id]);

  const { data, isLoading, error, refetch } = useTasks(group?.id, query);
  const tz = group?.timezone ?? "Asia/Almaty";
  const tasks = (data ?? []).filter((t) => {
    if (f.preset === "today" || f.due === "today") return isToday(t.deadline, tz);
    if (f.due === "week") return withinDays(t.deadline, 7);
    return true;
  });
  const person = f.assignee ? members.find((m) => m.user.id === f.assignee) : undefined;

  return (
    <div>
      <h1 className="mb-4 text-[22px] font-bold">{person ? `Задачи: ${displayName(person.user)}` : "Задачи"}</h1>
      <Filters value={f} onChange={setF} members={members} />
      <div className="mt-4 space-y-2">
        {isLoading ? <Loading /> : error ? <ErrorState error={error} onRetry={refetch} /> :
          tasks.length === 0 ? (
            <Empty action={<Link to="/tasks/new" className="btn-primary">Создать задачу</Link>}>
              Под эти условия задач нет.
            </Empty>
          ) : tasks.map((t) => <TaskCard key={t.id} task={t} tz={tz} />)}
      </div>
    </div>
  );
}
