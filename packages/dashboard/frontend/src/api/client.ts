/** Typed fetch wrapper: every response is JSON; errors raise ApiError. */

export class ApiError extends Error {
  /** HTTP status code. */
  status: number;
  /** FastAPI's `detail` value: a string, or a validation error array. */
  detail: unknown;

  constructor(status: number, detail: unknown, url: string) {
    super(`${url} failed with status ${status}: ${describeDetail(detail)}`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function describeDetail(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (item && typeof item === "object" && "msg" in item) {
          return String(item.msg);
        }
        return JSON.stringify(item);
      })
      .join("; ");
  }
  if (detail && typeof detail === "object") return JSON.stringify(detail);
  return "unknown error";
}

/** Human sentence for any thrown error; used by error states. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return describeDetail(error.detail);
  if (error instanceof Error) return error.message;
  return String(error);
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const url = path.startsWith("/api/") ? path : `/api/${path}`;
  let response: Response;
  try {
    response = await fetch(url, {
      headers: init?.body === undefined ? undefined : { "Content-Type": "application/json" },
      ...init,
    });
  } catch {
    // Network failure: the backend is not running at all.
    throw new ApiError(
      0,
      "The dashboard server is not reachable. Start it with `uv run bibliofabric dashboard`.",
      url,
    );
  }
  if (!response.ok) {
    let detail: unknown = null;
    try {
      detail = ((await response.json()) as { detail?: unknown }).detail;
    } catch {
      // No JSON body: fall through with the status only.
    }
    throw new ApiError(response.status, detail, url);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function post<T>(path: string, body?: unknown): Promise<T> {
  return api<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
}

export function put<T>(path: string, body: unknown): Promise<T> {
  return api<T>(path, { method: "PUT", body: JSON.stringify(body) });
}

export function del<T>(path: string): Promise<T> {
  return api<T>(path, { method: "DELETE" });
}
