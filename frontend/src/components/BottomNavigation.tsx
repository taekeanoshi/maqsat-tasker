import { NavLink, useLocation } from "react-router-dom";
import { haptic } from "../telegram/webapp";
import { IconBell, IconChart, IconHome, IconInbox, IconPlus, IconRepeat, IconTasks, IconUser, IconUsers } from "./Icons";
import { m } from "./motion";
import { WorkspaceSelector } from "./WorkspaceSelector";

const TABS = [
  { to: "/", label: "Главная", Icon: IconHome, end: true },
  { to: "/tasks", label: "Задачи", Icon: IconTasks, end: true },
  { to: "/personal", label: "Личное", Icon: IconInbox, end: false },
  { to: "/profile", label: "Профиль", Icon: IconUser, end: false },
];

export function BottomNavigation() {
  const { pathname } = useLocation();
  const active = TABS.find((t) => (t.end ? pathname === t.to : pathname.startsWith(t.to)))?.to;
  const left = TABS.slice(0, 2), right = TABS.slice(2);
  const tab = ({ to, label, Icon, end }: (typeof TABS)[number]) => (
    <NavLink key={to} to={to} end={end} onClick={() => haptic.tap()}
      className={`relative flex flex-1 flex-col items-center gap-0.5 pb-1.5 pt-2 text-[10.5px] font-medium ${active === to ? "text-fg" : "text-hint"}`}>
      {active === to && (
        <m.span layoutId="tab-pill" className="absolute inset-x-3 top-1 h-[30px] rounded-md bg-hover" aria-hidden />
      )}
      <Icon size={21} className="relative" />
      <span className="relative">{label}</span>
    </NavLink>
  );
  return (
    <nav className="fixed inset-x-0 bottom-0 z-20 flex items-end border-t border-line bg-bg/90 backdrop-blur-md md:hidden"
      style={{ paddingBottom: "env(safe-area-inset-bottom)" }} aria-label="Основная навигация">
      {left.map(tab)}
      <NavLink to="/tasks/new" aria-label="Создать задачу" onClick={() => haptic.tap()} className="mx-1 mb-2 flex flex-col items-center">
        <m.span whileTap={{ scale: 0.88 }} whileHover={{ scale: 1.05 }}
          className="flex h-11 w-11 items-center justify-center rounded-xl bg-fg text-bg shadow-pop">
          <IconPlus size={22} strokeWidth={2.2} />
        </m.span>
      </NavLink>
      {right.map(tab)}
    </nav>
  );
}

const SIDE = [
  { to: "/", label: "Главная", Icon: IconHome, end: true },
  { to: "/tasks", label: "Задачи", Icon: IconTasks, end: true },
  { to: "/my", label: "Мои задачи", Icon: IconUser, end: false },
  { to: "/personal", label: "Личное", Icon: IconInbox, end: false },
  { to: "/reminders", label: "Напоминания", Icon: IconBell, end: false },
  { to: "/team", label: "Команда", Icon: IconUsers, end: false },
  { to: "/stats", label: "Статистика", Icon: IconChart, end: false },
  { to: "/repeats", label: "Повторы", Icon: IconRepeat, end: false },
];

export function Sidebar() {
  return (
    <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col gap-0.5 border-r border-line bg-surface px-2 py-3 md:flex">
      <div className="mb-1 flex items-center gap-2 px-2 py-1 text-[12px] font-medium text-hint">
        <span className="flex h-5 w-5 items-center justify-center rounded bg-fg text-[11px] text-bg">M</span>
        Maqsat Tasker
      </div>
      <div className="mb-3"><WorkspaceSelector /></div>
      {SIDE.map(({ to, label, Icon, end }) => (
        <NavLink key={to} to={to} end={end}
          className={({ isActive }) => `row text-[14px] ${isActive ? "bg-hover font-medium text-fg" : "text-hint"}`}>
          <Icon size={18} />{label}
        </NavLink>
      ))}
      <NavLink to="/tasks/new" className="row mt-2 text-[14px] text-hint"><IconPlus size={18} />Новая задача</NavLink>
    </aside>
  );
}
