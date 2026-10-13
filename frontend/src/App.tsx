import { useEffect, useRef } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { ApiError } from "./api/client";
import { Layout } from "./components/Layout";
import { ErrorState, Loading } from "./components/States";
import { WorkspaceProvider, useWorkspace } from "./hooks/useWorkspace";
import CreateTask from "./pages/CreateTask";
import Dashboard from "./pages/Dashboard";
import MyTasks from "./pages/MyTasks";
import Profile from "./pages/Profile";
import Health from "./pages/Health";
import Personal from "./pages/Personal";
import Reminders from "./pages/Reminders";
import Repeats from "./pages/Repeats";
import Stats from "./pages/Stats";
import TaskDetails from "./pages/TaskDetails";
import Tasks from "./pages/Tasks";
import Team from "./pages/Team";
import { backButton, insideTelegram, openBotChat, startParam } from "./telegram/webapp";

const BOT = import.meta.env.VITE_BOT_USERNAME ?? "maksatasker_bot";
const ROOTS = new Set(["/", "/tasks", "/team", "/profile", "/my", "/reminders", "/personal"]);

/** Deep link: t.me/<bot>/app?startapp=task_<uuid> → /tasks/<uuid> (handled once per launch). */
function useDeepLink() {
  const navigate = useNavigate();
  const handled = useRef(false);
  useEffect(() => {
    if (handled.current) return;
    handled.current = true;
    const p = startParam();
    if (p?.startsWith("task_")) navigate(`/tasks/${p.slice(5)}`, { replace: true });
    else if (p === "stats") navigate("/stats", { replace: true });
    else if (p === "reminders") navigate("/reminders", { replace: true });
    else if (p === "personal") navigate("/personal", { replace: true });
  }, [navigate]);
}

function useTelegramBackButton() {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  useEffect(() => backButton(!ROOTS.has(pathname), () => navigate(-1)), [pathname, navigate]);
}

function Gate() {
  const { groups, isLoading, error } = useWorkspace();
  useDeepLink();
  useTelegramBackButton();
  if (isLoading) return <div className="mx-auto max-w-[720px] px-4 pt-6"><Loading /></div>;
  if (error) {
    const expired = error instanceof ApiError && error.status === 401;
    return (
      <div className="px-6"><ErrorState error={expired
        ? new ApiError(401, "Сессия устарела. Закройте и снова откройте приложение из Telegram.")
        : error} /></div>
    );
  }
  if (groups.length === 0 && !startParam()) {
    return (
      <div className="mx-auto max-w-sm px-6 py-16 text-center">
        <h1 className="text-[20px] font-bold">Пока нет рабочих пространств</h1>
        <p className="mt-2 text-[15px] text-hint">
          Добавьте @{BOT} в группу Telegram и напишите там любое сообщение. Группа появится здесь.
        </p>
        <button className="btn-primary mt-5" onClick={() => openBotChat(BOT)}>Открыть бота</button>
      </div>
    );
  }
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="tasks" element={<Tasks />} />
        <Route path="tasks/new" element={<CreateTask />} />
        <Route path="tasks/:id" element={<TaskDetails />} />
        <Route path="my" element={<MyTasks />} />
        <Route path="team" element={<Team />} />
        <Route path="profile" element={<Profile />} />
        <Route path="stats" element={<Stats />} />
        <Route path="repeats" element={<Repeats />} />
        <Route path="reminders" element={<Reminders />} />
        <Route path="personal" element={<Personal />} />
        <Route path="personal/health" element={<Health />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  if (!insideTelegram()) {
    return (
      <div className="mx-auto max-w-sm px-6 py-16 text-center">
        <h1 className="text-[20px] font-bold">Откройте Maqsat Tasker в Telegram</h1>
        <p className="mt-2 text-[15px] text-hint">Приложение работает внутри Telegram: так мы понимаем, кто вы, без паролей.</p>
        <a className="btn-primary mt-5" href={`https://t.me/${BOT}`}>Перейти к @{BOT}</a>
      </div>
    );
  }
  return <WorkspaceProvider><Gate /></WorkspaceProvider>;
}
