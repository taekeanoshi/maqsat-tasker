import { Outlet } from "react-router-dom";
import { BottomNavigation, Sidebar } from "./BottomNavigation";
import { WorkspaceSelector } from "./WorkspaceSelector";

export function Layout() {
  return (
    <div className="flex min-h-screen">
      <Sidebar />
      <div className="min-w-0 flex-1">
        <header className="sticky top-0 z-10 flex items-center justify-between border-b border-line bg-bg px-4 py-3">
          <WorkspaceSelector />
        </header>
        <main className="mx-auto max-w-2xl px-4 pb-28 pt-4 md:pb-10">
          <Outlet />
        </main>
      </div>
      <BottomNavigation />
    </div>
  );
}
