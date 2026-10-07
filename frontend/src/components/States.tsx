import type { ReactNode } from "react";
import { ApiError } from "../api/client";
import { m } from "./motion";

export function Loading() {
  return (
    <div className="space-y-3 py-2" role="status" aria-label="Загружаем">
      <div className="skeleton h-10 w-10" />
      <div className="skeleton h-8 w-2/3" />
      <div className="mt-6 space-y-2.5">
        {[0.9, 0.75, 0.82, 0.6].map((w, i) => <div key={i} className="skeleton h-5" style={{ width: `${w * 100}%` }} />)}
      </div>
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const message = error instanceof ApiError ? error.message : "Что-то пошло не так.";
  return (
    <div className="callout mt-4" role="alert">
      <span aria-hidden>⚠️</span>
      <div>
        <p>{message}</p>
        {onRetry && <button className="btn-quiet mt-3" onClick={onRetry}>Повторить</button>}
      </div>
    </div>
  );
}

export function Empty({ children, action, icon = "🌿" }: { children: ReactNode; action?: ReactNode; icon?: string }) {
  return (
    <m.div className="py-10 text-center" initial={{ opacity: 0, scale: 0.97 }} animate={{ opacity: 1, scale: 1 }}>
      <div className="text-[32px]" aria-hidden>{icon}</div>
      <p className="mx-auto mt-2 max-w-xs text-[14px] text-hint">{children}</p>
      {action && <div className="mt-4">{action}</div>}
    </m.div>
  );
}

export function PageHeader({ icon, title, subtitle, right }: { icon: string; title: string; subtitle?: ReactNode; right?: ReactNode }) {
  return (
    <header className="mb-6">
      <m.span className="page-icon" aria-hidden initial={{ scale: 0.6, rotate: -8, opacity: 0 }}
        animate={{ scale: 1, rotate: 0, opacity: 1 }} transition={{ type: "spring", stiffness: 380, damping: 18 }}>
        {icon}
      </m.span>
      <div className="flex items-end justify-between gap-3">
        <h1 className="page-title">{title}</h1>
        {right}
      </div>
      {subtitle && <p className="mt-1 text-[14px] text-hint">{subtitle}</p>}
    </header>
  );
}
