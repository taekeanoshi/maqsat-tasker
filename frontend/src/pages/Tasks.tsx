import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Filters, type FilterState } from "../components/Filters";
import { Stagger, StaggerItem } from "../components/motion";
import { Empty, ErrorState, Loading, PageHeader } from "../components/States";
import { TaskCard } from "../components/TaskCard";
import { TaskTable } from "../components/TaskTable";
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
      <PageHeader icon="📋" title={person ? displayName(person.user) : "Задачи"}
        subtitle={<><span className="md:hidden">Свайп вправо — выполнить</span><span className="hidden md:inline">Клавиша N — новая задача, / — поиск</span></>} />
      <Filters value={f} onChange={setF} members={members} />
      <div className="mt-2">
        {isLoading ? <Loading /> : error ? <ErrorState error={error} onRetry={refetch} /> :
          tasks.length === 0 ? (
            <Empty icon="🔍" action={<Link to="/tasks/new" className="btn-quiet">+ Новая задача</Link>}>
              Под эти условия задач нет.
            </Empty>
          ) : (
            <>
              <Stagger key={JSON.stringify(query) + f.due} className="md:hidden">
                {tasks.map((t) => <StaggerItem key={t.id}><TaskCard task={t} tz={tz} /></StaggerItem>)}
              </Stagger>
              <TaskTable key={`t${JSON.stringify(query)}${f.due}`} tasks={tasks} tz={tz} />
            </>
          )}
        {tasks.length > 0 && <p className="px-2 pt-2 text-[12.5px] text-faint">{tasks.length} {tasks.length === 1 ? "задача" : "задач"}</p>}
      </div>
    </div>
  );
}
