import { apiCall } from "@/lib/api";

export type RunResult<T> = { ok: true; status: number; data: T } | { ok: false; status: number; detail: string; data: Record<string, unknown> };
/** A settings call: the parsed answer, or the server's `detail` as one readable sentence. */
export type Run = <T = Record<string, unknown>>(path: string, body?: object, method?: "POST" | "PATCH" | "DELETE") => Promise<RunResult<T>>;

/** The server's `detail` (a sentence, or FastAPI's validation list) as one sentence. */
export function detailText(detail: unknown, fallback = "That didn't work. Try again."): string {
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail) && detail[0] && typeof detail[0] === "object") {
    const msg = (detail[0] as { msg?: unknown }).msg;
    if (typeof msg === "string") return msg.replace(/^Value error, /, "");
  }
  if (detail && typeof detail === "object" && typeof (detail as { message?: unknown }).message === "string") return (detail as { message: string }).message;
  return fallback;
}

export const run: Run = async <T,>(path: string, body: object = {}, method: "POST" | "PATCH" | "DELETE" = "POST") => {
  const res = await apiCall<T & { detail?: unknown }>(path, body, method);
  if (!res) return { ok: false, status: 0, detail: "Can't reach the server. Nothing was changed.", data: {} };
  if (res.status >= 400) return { ok: false, status: res.status, detail: detailText(res.data?.detail), data: (res.data ?? {}) as Record<string, unknown> };
  return { ok: true, status: res.status, data: res.data as T };
};
