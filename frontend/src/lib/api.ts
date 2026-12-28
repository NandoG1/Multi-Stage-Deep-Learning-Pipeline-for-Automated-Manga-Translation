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

const TRANSLATE_JOBS = "/kai/manga/translate/jobs";
const POLL_INTERVAL = 3000;
const MAX_FAILED_POLLS = 20;

type TranslateJob = {
  status: "queued" | "running" | "done" | "error";
  error?: string;
  code?: number;
};

/** Translate as a background job: a hosted app's proxy may cut a request that stays open for minutes. */
export async function translateManga(body: FormData): Promise<Blob> {
  const { job_id: jobId } = await apiRequest<{ job_id: string }>(TRANSLATE_JOBS, {
    method: "POST",
    body,
  });

  let failedPolls = 0;
  while (true) {
    await new Promise((resolve) => setTimeout(resolve, POLL_INTERVAL));
    let job: TranslateJob;
    try {
      job = await apiRequest<TranslateJob>(`${TRANSLATE_JOBS}/${jobId}`);
      if (job.status === "done") return await apiBlobRequest(`${TRANSLATE_JOBS}/${jobId}/result`);
      failedPolls = 0;
    } catch (error) {
      // A dropped connection is tried again; a job the server no longer knows is not.
      failedPolls += 1;
      if ((error instanceof ApiError && error.status === 404) || failedPolls >= MAX_FAILED_POLLS) throw error;
      continue;
    }
    if (job.status === "error") throw new ApiError(job.error ?? "Translation failed.", job.code ?? 500);
  }
}
