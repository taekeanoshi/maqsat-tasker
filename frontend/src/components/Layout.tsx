import { useState } from "react";
import { useLocation, useOutlet } from "react-router-dom";
import { BottomNavigation, Sidebar } from "./BottomNavigation";
import { AnimatePresence, Page } from "./motion";
import { WorkspaceSelector } from "./WorkspaceSelector";

/** Keeps the leaving page on screen while its exit animation runs. */
function Frozen() {
  const outlet = useOutlet();
  const [frozen] = useState(outlet);
  return frozen;
}

export function Layout() {
  const { pathname } = useLocation();
  return (
    <div className="flex min-h-screen">
      <Sidebar />
      <div className="min-w-0 flex-1">
        <header className="sticky top-0 z-10 flex h-11 items-center border-b border-line bg-bg/90 px-3 backdrop-blur-md">
          <WorkspaceSelector />
        </header>
        <main className="mx-auto max-w-[720px] px-4 pb-28 pt-6 md:px-10 md:pb-12 md:pt-10">
          <AnimatePresence mode="wait" initial={false}>
            <Page key={pathname}><Frozen /></Page>
          </AnimatePresence>
        </main>
      </div>
      <BottomNavigation />
    </div>
  );
}
