/**
 * Small API client. All calls go to /api (same origin, proxied to FastAPI).
 * The session lives in an httpOnly cookie that JavaScript cannot read.
 */

export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: string,
  ) {
    super(detail);
  }
}

type Options = {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  body?: unknown;
  orgId?: string;
  signal?: AbortSignal;
};

export async function api<T = unknown>(path: string, opts: Options = {}): Promise<T> {
  const headers: Record<string, string> = {
    Accept: "application/json",
    // Required by the backend for every write (CSRF protection).
    "X-Requested-With": "vereins-web",
  };
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  if (opts.orgId) headers["X-Org-Id"] = opts.orgId;

  const res = await fetch(`/api${path}`, {
    method: opts.method ?? "GET",
    headers,
    body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
    credentials: "same-origin",
    cache: "no-store",
    signal: opts.signal,
  });

  if (res.status === 204) return undefined as T;
  let data: unknown = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }
  if (!res.ok) {
    throw new ApiError(res.status, extractDetail(data));
  }
  return data as T;
}

function extractDetail(data: unknown): string {
  if (data && typeof data === "object" && "detail" in data) {
    const d = (data as { detail: unknown }).detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d)) return "validation_error";
  }
  return "unknown_error";
}
