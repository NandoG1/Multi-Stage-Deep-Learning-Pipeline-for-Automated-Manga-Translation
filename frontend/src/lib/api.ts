import { clearAuthSession } from "@/lib/auth";

const API_BASE_URL = "/backend";

function clearInvalidAuthSession(response: Response, payload: unknown, init?: RequestInit) {
  if (!new Headers(init?.headers).has("Authorization")) return;

  const isUnauthorized = response.status === 401;
  const isInvalidToken =
    response.status === 422 &&
    typeof payload === "object" &&
    payload !== null &&
    "msg" in payload &&
    typeof payload.msg === "string";

  if (isUnauthorized || isInvalidToken) clearAuthSession();
}

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export async function apiRequest<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, init);
  const payload: unknown = await response.json().catch(() => null);

  if (!response.ok) {
    const message =
      typeof payload === "object" &&
      payload !== null &&
      "error" in payload &&
      typeof payload.error === "string"
        ? payload.error
        : `Request failed (${response.status} ${response.statusText})`;
    clearInvalidAuthSession(response, payload, init);
    throw new ApiError(message, response.status);
  }

  return payload as T;
}

export async function apiBlobRequest(
  path: string,
  init?: RequestInit,
): Promise<Blob> {
  const response = await fetch(`${API_BASE_URL}${path}`, init);

  if (!response.ok) {
    const payload: unknown = await response.json().catch(() => null);
    const message =
      typeof payload === "object" &&
      payload !== null &&
      "error" in payload &&
      typeof payload.error === "string"
        ? payload.error
        : `Request failed (${response.status} ${response.statusText})`;
    clearInvalidAuthSession(response, payload, init);
    throw new ApiError(message, response.status);
  }

  return response.blob();
}
