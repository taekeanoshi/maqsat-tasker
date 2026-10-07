import { PageHeader } from "../components/States";
import { Link } from "react-router-dom";
import { ErrorState, Empty, Loading } from "../components/States";
import { useMembers } from "../hooks/useApi";
import { useWorkspace } from "../hooks/useWorkspace";
import { displayName } from "../utils/format";

const ROLE: Record<string, string> = { OWNER: "Владелец", ADMIN: "Админ", MEMBER: "Участник" };

export default function Team() {
  const { group } = useWorkspace();
  const { data, isLoading, error, refetch } = useMembers(group?.id);
  if (isLoading) return <Loading />;
  if (error || !data) return <ErrorState error={error} onRetry={refetch} />;
  const members = [...data].sort((a, b) => b.overdue - a.overdue || b.active - a.active);

  return (
    <div>
      <PageHeader icon="👥" title="Команда" right={<Link to="/stats" className="btn-ghost">Нагрузка →</Link>} />
      {members.length === 0 ? <Empty>Участники появятся, когда напишут в группе.</Empty> : (
        <ul className="divide-y divide-line card">
          {members.map((m) => (
            <li key={m.user.id}>
              <Link to={`/tasks?assignee=${m.user.id}`} className="flex items-center justify-between gap-3 px-4 py-3">
                <span className="min-w-0">
                  <span className="block truncate text-[16px] font-medium">{displayName(m.user)}</span>
                  <span className="block text-[13px] text-hint">
                    {m.user.username ? `@${m.user.username} · ` : ""}{ROLE[m.role] ?? m.role}
                  </span>
                </span>
                <span className="tnum shrink-0 text-right text-[13px]">
                  <span className="block">{m.active} активных</span>
                  <span className={`block ${m.overdue ? "text-danger" : "text-hint"}`}>{m.overdue} просрочено</span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
