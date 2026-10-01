interface TgWebApp {
  initData: string;
  initDataUnsafe: { start_param?: string };
  colorScheme: "light" | "dark";
  version: string;
  ready(): void;
  expand(): void;
  isVersionAtLeast?(v: string): boolean;
  onEvent(event: string, cb: () => void): void;
  BackButton: { show(): void; hide(): void; onClick(cb: () => void): void; offClick(cb: () => void): void };
  HapticFeedback?: {
    notificationOccurred(t: "success" | "error" | "warning"): void;
    impactOccurred(s: "light" | "medium"): void;
  };
  showConfirm?(message: string, cb: (ok: boolean) => void): void;
  openTelegramLink?(url: string): void;
}

declare global {
  interface Window { Telegram?: { WebApp: TgWebApp } }
}

export const tg: TgWebApp | undefined = window.Telegram?.WebApp;
export const insideTelegram = () => Boolean(tg?.initData);
export const initData = () => tg?.initData ?? "";
export const startParam = () => tg?.initDataUnsafe?.start_param;
const atLeast = (v: string) => Boolean(tg?.isVersionAtLeast?.(v));

function applyScheme() {
  document.documentElement.dataset.scheme = tg?.colorScheme ?? "light";
}

export function initTelegram() {
  if (!tg) return;
  tg.ready();
  tg.expand();
  applyScheme();
  tg.onEvent("themeChanged", applyScheme);
}

export const haptic = {
  success: () => atLeast("6.1") && tg?.HapticFeedback?.notificationOccurred("success"),
  error: () => atLeast("6.1") && tg?.HapticFeedback?.notificationOccurred("error"),
  tap: () => atLeast("6.1") && tg?.HapticFeedback?.impactOccurred("light"),
};

export function confirmAction(message: string): Promise<boolean> {
  if (tg?.showConfirm && atLeast("6.2")) return new Promise((resolve) => tg!.showConfirm!(message, resolve));
  return Promise.resolve(window.confirm(message));
}

export function backButton(visible: boolean, onClick: () => void): () => void {
  if (!tg || !atLeast("6.1")) return () => {};
  if (!visible) { tg.BackButton.hide(); return () => {}; }
  tg.BackButton.show();
  tg.BackButton.onClick(onClick);
  return () => tg.BackButton.offClick(onClick);
}

export function openBotChat(username: string) {
  const url = `https://t.me/${username}?start=app`;
  if (tg?.openTelegramLink) tg.openTelegramLink(url);
  else window.open(url, "_blank");
}
