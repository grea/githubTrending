import type {
  AddCustomRepoRequest,
  AddCustomRepoResponse,
  AllReposListResponse,
  AllReposQueryParams,
  BatchClassifyRequest,
  BatchClassifyStatusResponse,
  BatchSummarizeRequest,
  BatchSummarizeStatusResponse,
  CategoryDefinition,
  CustomRepoItem,
  CustomRepoListResponse,
  CustomReposQueryParams,
  DeleteCustomRepoResponse,
  RepoAISummary,
  RepoDetailResponse,
  SemanticSearchResponse,
  SimilarRepoItem,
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

export function fetchCategories(
  signal?: AbortSignal
): Promise<CategoryDefinition[]> {
  return requestJson<CategoryDefinition[]>("/api/categories", { signal });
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
  if (params.category && params.category !== "all") {
    search.set("category", params.category);
  }
  if (params.star_range && params.star_range !== "all") {
    search.set("star_range", params.star_range);
  }
  if (params.sort && params.sort !== "rank") {
    search.set("sort", params.sort);
  }
  if (params.only_new) search.set("only_new", "true");
  if (params.q && params.q.trim()) search.set("q", params.q.trim());

  const qs = search.toString();
  return requestJson<TrendingListResponse>(
    qs ? `/api/trending?${qs}` : "/api/trending",
    { signal }
  );
}

export function fetchAllRepos(
  params: AllReposQueryParams,
  signal?: AbortSignal
): Promise<AllReposListResponse> {
  const search = new URLSearchParams();
  if (params.category && params.category !== "all") {
    search.set("category", params.category);
  }
  if (params.source && params.source !== "all") {
    search.set("source", params.source);
  }
  if (params.language && params.language !== "all") {
    search.set("language", params.language);
  }
  if (params.status && params.status !== "all") {
    search.set("status", params.status);
  }
  if (params.star_range && params.star_range !== "all") {
    search.set("star_range", params.star_range);
  }
  if (params.sort && params.sort !== "stars") {
    search.set("sort", params.sort);
  }
  if (params.q && params.q.trim()) {
    search.set("q", params.q.trim());
  }

  const qs = search.toString();
  return requestJson<AllReposListResponse>(
    qs ? `/api/repos?${qs}` : "/api/repos",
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

export function updateRepoCategory(
  owner: string,
  repo: string,
  category: string
): Promise<UserRepoMeta> {
  return requestJson<UserRepoMeta>(
    `/api/repos/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/category`,
    {
      method: "PATCH",
      body: JSON.stringify({ category }),
    }
  );
}

export function fetchSimilarRepos(
  owner: string,
  repo: string,
  topK = 5,
  signal?: AbortSignal
): Promise<SimilarRepoItem[]> {
  return requestJson<SimilarRepoItem[]>(
    `/api/repos/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/similar?top_k=${topK}`,
    { signal }
  );
}

export function startBatchClassify(
  payload: BatchClassifyRequest
): Promise<BatchClassifyStatusResponse> {
  return requestJson<BatchClassifyStatusResponse>("/api/classify/batch", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchBatchClassifyStatus(
  signal?: AbortSignal
): Promise<BatchClassifyStatusResponse> {
  return requestJson<BatchClassifyStatusResponse>(
    "/api/classify/batch/status",
    { signal }
  );
}

export function semanticSearchRepos(
  q: string,
  scope: "all" | "trending" | "custom" = "all",
  topK = 20,
  signal?: AbortSignal
): Promise<SemanticSearchResponse> {
  const search = new URLSearchParams({
    q: q.trim(),
    scope,
    top_k: String(topK),
  });
  return requestJson<SemanticSearchResponse>(
    `/api/search/semantic?${search.toString()}`,
    { signal }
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

export function fetchCustomRepos(
  params: CustomReposQueryParams,
  signal?: AbortSignal
): Promise<CustomRepoListResponse> {
  const search = new URLSearchParams();
  if (params.language && params.language !== "all") {
    search.set("language", params.language);
  }
  if (params.status && params.status !== "all") {
    search.set("status", params.status);
  }
  if (params.category && params.category !== "all") {
    search.set("category", params.category);
  }
  if (params.star_range && params.star_range !== "all") {
    search.set("star_range", params.star_range);
  }
  if (params.sort && params.sort !== "added_at") {
    search.set("sort", params.sort);
  }
  if (params.q && params.q.trim()) {
    search.set("q", params.q.trim());
  }

  const qs = search.toString();
  return requestJson<CustomRepoListResponse>(
    qs ? `/api/custom-repos?${qs}` : "/api/custom-repos",
    { signal }
  );
}

export function addCustomRepo(
  payload: AddCustomRepoRequest
): Promise<AddCustomRepoResponse> {
  return requestJson<AddCustomRepoResponse>("/api/custom-repos", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function refreshCustomRepo(
  owner: string,
  repo: string
): Promise<CustomRepoItem> {
  return requestJson<CustomRepoItem>(
    `/api/custom-repos/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/refresh`,
    { method: "POST" }
  );
}

export function deleteCustomRepo(
  owner: string,
  repo: string
): Promise<DeleteCustomRepoResponse> {
  return requestJson<DeleteCustomRepoResponse>(
    `/api/custom-repos/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}`,
    { method: "DELETE" }
  );
}
