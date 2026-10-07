import { PageHeader } from "../components/States";
import { Link } from "react-router-dom";
import { ErrorState, Loading } from "../components/States";
import { useMe } from "../hooks/useApi";
import { useWorkspace } from "../hooks/useWorkspace";
import { openBotChat } from "../telegram/webapp";
import { displayName } from "../utils/format";

const BOT = import.meta.env.VITE_BOT_USERNAME ?? "maksatasker_bot";
const ROLE: Record<string, string> = { OWNER: "владелец", ADMIN: "админ", MEMBER: "участник" };

export default function Profile() {
  const { data: me, isLoading, error, refetch } = useMe();
  const { groups, group, setGroupId } = useWorkspace();
  if (isLoading) return <Loading />;
  if (error || !me) return <ErrorState error={error} onRetry={refetch} />;

  return (
    <div className="space-y-6">
      <PageHeader icon="🙂" title={displayName(me)} subtitle={me.username ? `@${me.username}` : undefined} />

      <section className="callout flex-col gap-0">
        <h2 className="text-[15px] font-semibold">Уведомления</h2>
        {me.notifications_enabled ? (
          <p className="mt-1 text-[14px] text-hint">Включены. Бот пишет вам о новых задачах, дедлайнах и просрочках. С 22:30 до 07:00 — тишина: автоматические уведомления придут утром, ваши напоминания — точно в срок.</p>
        ) : (
          <>
            <p className="mt-1 text-[14px] text-hint">Выключены. Запустите бота в личных сообщениях, чтобы получать напоминания.</p>
            <button className="btn-primary mt-3" onClick={() => openBotChat(BOT)}>Открыть @{BOT}</button>
          </>
        )}
      </section>

      <nav className="divide-y divide-line card" aria-label="Разделы">
        <Link to="/my" className="flex items-center justify-between px-4 py-3 text-[15px] hover:bg-hover">🎯 Мои задачи <span className="text-hint" aria-hidden>›</span></Link>
        <Link to="/team" className="flex items-center justify-between px-4 py-3 text-[15px] hover:bg-hover">👥 Команда <span className="text-hint" aria-hidden>›</span></Link>
        <Link to="/repeats" className="flex items-center justify-between px-4 py-3 text-[15px] hover:bg-hover">🔁 Повторяющиеся задачи <span className="text-hint" aria-hidden>›</span></Link>
        <Link to="/stats" className="flex items-center justify-between px-4 py-3 text-[15px]">📈 Статистика и нагрузка <span className="text-hint" aria-hidden>›</span></Link>
      </nav>

      <section>
        <h2 className="mb-2 text-[15px] font-semibold">Рабочие пространства</h2>
        <ul className="divide-y divide-line card">
          {groups.map((g) => (
            <li key={g.id}>
              <button onClick={() => setGroupId(g.id)} className="flex w-full items-center justify-between px-4 py-3 text-left">
                <span>
                  <span className="block text-[15px]">{g.title ?? "Группа"}</span>
                  <span className="block text-[13px] text-hint">{ROLE[g.role] ?? g.role} · {g.timezone}</span>
                </span>
                {g.id === group?.id && <span className="text-accent" aria-label="Выбрано">✓</span>}
              </button>
            </li>
          ))}
        </ul>
        <p className="mt-2 text-[13px] text-hint">
          Часовой пояс группы меняют админы командой /timezone в чате группы.
        </p>
      </section>
    </div>
  );
}
