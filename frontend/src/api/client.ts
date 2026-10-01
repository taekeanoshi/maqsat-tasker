import { initData } from "../telegram/webapp";

const BASE = `${(import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "")}/api/v1`;

export class ApiError extends Error {
  constructor(public status: number, message: string, public code?: string) {
    super(message);
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(BASE + path, {
      ...init,
      headers: { "Content-Type": "application/json", Authorization: `tma ${initData()}`, ...(init.headers ?? {}) },
    });
  } catch {
    throw new ApiError(0, "Нет соединения с сервером. Проверьте интернет и попробуйте ещё раз.");
  }
  if (!res.ok) {
    let message = "Не удалось выполнить запрос.";
    let code: string | undefined;
    try {
      const body = await res.json();
      code = body.code;
      message = typeof body.detail === "string" ? body.detail : "Проверьте заполненные поля.";
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, message, code);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export function qs(params: Record<string, string | string[] | undefined>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === "") continue;
    for (const item of Array.isArray(v) ? v : [v]) sp.append(k, item);
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}
