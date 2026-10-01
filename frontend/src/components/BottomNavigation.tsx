import { NavLink } from "react-router-dom";

const item = ({ isActive }: { isActive: boolean }) =>
  `flex flex-1 flex-col items-center gap-0.5 py-2 text-[11px] ${isActive ? "text-accent" : "text-hint"}`;

export function BottomNavigation() {
  return (
    <nav
      className="fixed inset-x-0 bottom-0 z-20 flex items-end border-t border-line bg-bg md:hidden"
      style={{ paddingBottom: "env(safe-area-inset-bottom)" }}
      aria-label="Основная навигация"
    >
      <NavLink to="/" end className={item}><span className="text-lg" aria-hidden>🏠</span>Главная</NavLink>
      <NavLink to="/tasks" end className={item}><span className="text-lg" aria-hidden>📋</span>Задачи</NavLink>
      <NavLink
        to="/tasks/new"
        aria-label="Создать задачу"
        className="mx-2 -mt-4 mb-1 flex h-12 w-12 items-center justify-center rounded-full bg-accent text-2xl text-accent-fg shadow-md"
      >
        +
      </NavLink>
      <NavLink to="/team" className={item}><span className="text-lg" aria-hidden>👥</span>Команда</NavLink>
      <NavLink to="/profile" className={item}><span className="text-lg" aria-hidden>👤</span>Профиль</NavLink>
    </nav>
  );
}

const side = ({ isActive }: { isActive: boolean }) =>
  `block rounded-lg px-3 py-2 text-[15px] ${isActive ? "bg-surface font-semibold" : "text-hint hover:text-fg"}`;

export function Sidebar() {
  return (
    <aside className="sticky top-0 hidden h-screen w-56 shrink-0 flex-col gap-1 border-r border-line p-4 md:flex">
      <div className="mb-4 px-3 text-[17px] font-bold">Maqsat Tasker</div>
      <NavLink to="/" end className={side}>Главная</NavLink>
      <NavLink to="/tasks" end className={side}>Задачи</NavLink>
      <NavLink to="/my" className={side}>Мои задачи</NavLink>
      <NavLink to="/team" className={side}>Команда</NavLink>
      <NavLink to="/stats" className={side}>Статистика</NavLink>
      <NavLink to="/repeats" className={side}>Повторы</NavLink>
      <NavLink to="/profile" className={side}>Настройки</NavLink>
      <NavLink to="/tasks/new" className="btn-primary mt-4">Новая задача</NavLink>
    </aside>
  );
}
