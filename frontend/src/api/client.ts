import type {
  BatchSummarizeRequest,
  BatchSummarizeStatusResponse,
  RepoAISummary,
  RepoDetailResponse,
  SyncResponse,
  TrendingListResponse,
  TrendingQueryParams,
  UpdateUserNoteRequest,
  UserRepoMeta,
} from "../types";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetch(path, {
    ...init,
    headers,
  });

  if (!resp.ok) {
    let message = `请求失败（HTTP ${resp.status}）`;
    try {
      const payload = (await resp.json()) as { detail?: unknown };
      if (typeof payload?.detail === "string" && payload.detail.trim()) {
        message = payload.detail;
      }
    } catch {
      // Fallback to generic HTTP status message
    }
    throw new ApiError(message, resp.status);
  }

  return (await resp.json()) as T;
}

export function fetchDates(signal?: AbortSignal): Promise<string[]> {
  return requestJson<string[]>("/api/dates", { signal });
}

export function fetchLanguages(signal?: AbortSignal): Promise<string[]> {
  return requestJson<string[]>("/api/languages", { signal });
}

export function fetchTrending(
  params: TrendingQueryParams,
  signal?: AbortSignal
): Promise<TrendingListResponse> {
  const search = new URLSearchParams();
  if (params.date) search.set("date", params.date);
  if (params.language && params.language !== "all") {
    search.set("language", params.language);
  }
  if (params.status && params.status !== "all") {
    search.set("status", params.status);
  }
  if (params.only_new) search.set("only_new", "true");
  if (params.q && params.q.trim()) search.set("q", params.q.trim());

  const qs = search.toString();
  return requestJson<TrendingListResponse>(
    qs ? `/api/trending?${qs}` : "/api/trending",
    { signal }
  );
}

export function fetchRepoDetail(
  owner: string,
  repo: string,
  signal?: AbortSignal
): Promise<RepoDetailResponse> {
  return requestJson<RepoDetailResponse>(
    `/api/repos/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}`,
    { signal }
  );
}

export function updateRepoNote(
  owner: string,
  repo: string,
  payload: UpdateUserNoteRequest
): Promise<UserRepoMeta> {
  return requestJson<UserRepoMeta>(
    `/api/repos/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/note`,
    {
      method: "PUT",
      body: JSON.stringify(payload),
    }
  );
}

export function summarizeRepo(
  owner: string,
  repo: string
): Promise<RepoAISummary> {
  return requestJson<RepoAISummary>(
    `/api/repos/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/summarize`,
    {
      method: "POST",
    }
  );
}

export function startBatchSummarize(
  payload: BatchSummarizeRequest
): Promise<BatchSummarizeStatusResponse> {
  return requestJson<BatchSummarizeStatusResponse>(
    "/api/trending/summarize-batch",
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

export function fetchBatchSummarizeStatus(
  signal?: AbortSignal
): Promise<BatchSummarizeStatusResponse> {
  return requestJson<BatchSummarizeStatusResponse>(
    "/api/trending/summarize-batch/status",
    { signal }
  );
}

export function syncTrendingData(): Promise<SyncResponse> {
  return requestJson<SyncResponse>("/api/sync", { method: "POST" });
}
