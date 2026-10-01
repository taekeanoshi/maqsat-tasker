import type { ReactNode } from "react";
import { ApiError } from "../api/client";

export function Loading() {
  return <div className="py-16 text-center text-hint" role="status">Загружаем…</div>;
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const message = error instanceof ApiError ? error.message : "Что-то пошло не так.";
  return (
    <div className="py-12 text-center">
      <p className="mx-auto max-w-xs text-[15px]">{message}</p>
      {onRetry && <button className="btn-quiet mt-4" onClick={onRetry}>Повторить</button>}
    </div>
  );
}

export function Empty({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="py-12 text-center">
      <p className="mx-auto max-w-xs text-[15px] text-hint">{children}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
