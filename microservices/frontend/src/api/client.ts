import type { Citation, Grounding, Step } from "./types";

export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly code?: string) {
    super(message);
  }
}

const NO_REFRESH = /^\/api\/auth\/(login|register|refresh|logout)/;
let refreshing: Promise<boolean> | null = null;

/** Refresh tokens rotate and reuse revokes the session, so only one refresh may run. */
function refresh(): Promise<boolean> {
  refreshing ??= fetch("/api/auth/refresh", { method: "POST" })
    .then((r) => r.ok, () => false)
    .finally(() => { refreshing = null; });
  return refreshing;
}

function describe(status: number, body: unknown): ApiError {
  const { detail, code } = (body ?? {}) as { detail?: unknown; code?: string };
  if (typeof detail === "string") return new ApiError(detail, status, code);
  if (Array.isArray(detail) && detail[0]?.msg) {
    const field = String(detail[0].loc?.at(-1) ?? "").replaceAll("_", " ");
    return new ApiError(`${field}: ${detail[0].msg}`, status, "validation");
  }
  // from the gateway, which doesn't know our format
  if (status === 429) return new ApiError("Too many requests. Wait a minute and try again.", status, "rate_limited");
  if (status === 413) return new ApiError("The file is too large.", status);
  return new ApiError(
    status >= 500 ? "The server had a problem. Try again in a moment." : "The request failed.",
    status,
  );
}

async function request(path: string, init: RequestInit): Promise<Response> {
  const send = () =>
    fetch(path, init).catch((e: unknown) => {
      if (e instanceof DOMException && e.name === "AbortError") throw e;
      throw new ApiError("Can't reach the server. Check your connection.", 0);
    });
  let res = await send();
  if (res.status === 401 && !NO_REFRESH.test(path) && !path.includes("/public/")) {
    if (await refresh()) res = await send();
  }
  if (!res.ok) throw describe(res.status, await res.json().catch(() => null));
  return res;
}

export async function api<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await request(path, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return (res.status === 204 ? undefined : await res.json()) as T;
}

export async function upload<T>(path: string, file: File, fields: Record<string, string> = {}): Promise<T> {
  const form = new FormData();
  form.append("file", file);
  for (const [key, value] of Object.entries(fields)) form.append(key, value);
  return (await request(path, { method: "POST", body: form })).json() as Promise<T>;
}

export type ChatEvent =
  | { token: string }
  | { step: Step }
  | { error: string }
  /** The text is complete; its claims are being checked against the passages. */
  | { citations: Citation[] }
  | {
      done: true;
      citations: Citation[];
      grounding?: Grounding | null;
      conversation_id?: string;
      message_id?: string;
    };

/** Incremental SSE parser: feed it decoded text, get complete events back. */
export function createSseParser(): (chunk: string) => ChatEvent[] {
  let buffer = "";
  return (chunk) => {
    buffer += chunk;
    const frames = buffer.split("\n\n");
    buffer = frames.pop() ?? "";
    return frames
      .filter((f) => f.startsWith("data: "))
      .map((f) => JSON.parse(f.slice(6)) as ChatEvent);
  };
}

export async function* streamChat(
  path: string,
  body: unknown,
  signal: AbortSignal,
  headers: Record<string, string> = {},
): AsyncGenerator<ChatEvent> {
  const res = await request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body: JSON.stringify(body),
    signal,
  });
  if (!res.body) throw new ApiError("The server sent an empty reply.", res.status);
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  const parse = createSseParser();
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return;
      yield* parse(decoder.decode(value, { stream: true }));
    }
  } finally {
    reader.cancel().catch(() => undefined);
  }
}
