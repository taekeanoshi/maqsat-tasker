import { useEffect, useState } from "react";
import { useLocation, useNavigate, useOutlet } from "react-router-dom";
import { BottomNavigation, Sidebar } from "./BottomNavigation";
import { AnimatePresence, Page } from "./motion";
import { WorkspaceSelector } from "./WorkspaceSelector";

const WIDE = new Set(["/", "/tasks", "/my", "/team", "/stats", "/personal", "/personal/health"]);

/** Keeps the leaving page on screen while its exit animation runs. */
function Frozen() {
  const outlet = useOutlet();
  const [frozen] = useState(outlet);
  return frozen;
}

/** Desktop shortcuts: N — new task, / — search, Esc — back. */
function useShortcuts() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      const typing = el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName);
      if (e.key === "Escape" && typing) { el.blur(); return; }
      if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "n" || e.key === "т") { e.preventDefault(); navigate("/tasks/new"); }
      else if (e.key === "/") {
        e.preventDefault();
        if (pathname !== "/tasks") navigate("/tasks");
        setTimeout(() => document.getElementById("task-search")?.focus(), 350);
      } else if (e.key === "Escape" && pathname !== "/") navigate(-1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navigate, pathname]);
}

export function Layout() {
  const { pathname } = useLocation();
  useShortcuts();
  return (
    <div className="flex min-h-screen">
      <Sidebar />
      <div className="min-w-0 flex-1">
        <header className="sticky top-0 z-10 flex h-11 items-center border-b border-line bg-bg/90 px-3 backdrop-blur-md md:hidden">
          <WorkspaceSelector />
        </header>
        <main className={`mx-auto px-4 pb-28 pt-6 md:px-12 md:pb-12 md:pt-12 ${WIDE.has(pathname) ? "max-w-[720px] lg:max-w-[1040px]" : "max-w-[720px] lg:max-w-[820px]"}`}>
          <AnimatePresence mode="wait" initial={false}>
            <Page key={pathname}><Frozen /></Page>
          </AnimatePresence>
        </main>
      </div>
      <BottomNavigation />
    </div>
  );
}
