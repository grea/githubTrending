export type UserStatus = "unread" | "read" | "to_try" | "archived";

export type BatchState = "idle" | "running" | "completed" | "error";

export type CategorySource = "manual" | "llm" | "embedding" | "rule";

export type GroupByOption = "none" | "category" | "status" | "language" | "star_bucket";

export interface CategoryDefinition {
  key: string;
  label: string;
  description: string;
}

export interface BatchClassifyRequest {
  scope?: "all" | "trending" | "custom";
  force?: boolean;
  llm_fallback?: boolean;
}

export interface BatchClassifyStatusResponse {
  state: BatchState;
  already_running: boolean;
  scope: string;
  total: number;
  completed: number;
  embedded: number;
  classified_embedding: number;
  classified_llm: number;
  classified_rule: number;
  skipped_manual: number;
  failed: number;
  current_repo: string | null;
  errors: BatchErrorItem[];
  started_at: string | null;
  finished_at: string | null;
  message: string | null;
}

export interface SimilarRepoItem {
  repo_full_name: string;
  owner: string;
  name: string;
  description: string | null;
  language: string | null;
  stars: number;
  category: string | null;
  status: UserStatus;
  ai_summary_zh: string | null;
  similarity: number;
}

export interface SemanticSearchResponse {
  query: string;
  total: number;
  items: SimilarRepoItem[];
}

export interface TrendingRepoItem {
  repo_full_name: string;
  name: string;
  owner: string;
  url: string;
  homepage: string | null;
  description: string | null;
  language: string | null;
  rank: number;
  stars_total: number;
  stars_today: number;
  forks: number;
  open_issues: number;
  license: string | null;
  topics: string[];
  default_branch: string;
  first_seen_date: string;
  last_seen_date: string;
  snapshot_date: string;
  is_new: boolean;
  status: UserStatus;
  custom_tags: string[];
  has_notes: boolean;
  ai_summary_zh: string | null;
  ai_summary_short: string | null;
  has_ai_summary: boolean;
  category?: string | null;
  category_source?: CategorySource | null;
  category_score?: number | null;
  relevance_score?: number | null;
}

export interface TrendingListResponse {
  date: string | null;
  db_ready: boolean;
  total: number;
  category_counts?: Record<string, number>;
  items: TrendingRepoItem[];
}

export interface RepoMetadata {
  repo_full_name: string;
  name: string;
  owner: string;
  url: string;
  homepage: string | null;
  description: string | null;
  language: string | null;
  stars: number;
  forks: number;
  open_issues: number;
  license: string | null;
  topics: string[];
  repo_created_at: string | null;
  last_pushed_at: string | null;
  latest_release: string | null;
  default_branch: string;
  first_seen_date: string;
  last_seen_date: string;
  updated_at: string;
}

export interface RepoRankingStats {
  first_seen_date: string;
  total_days: number;
  best_rank: number | null;
}

export interface DailySnapshotPoint {
  snapshot_date: string;
  rank: number;
  stars_total: number;
  stars_today: number;
  language_filter: string;
}

export interface UserRepoMeta {
  repo_full_name: string;
  status: UserStatus;
  custom_tags: string[];
  notes_markdown: string;
  category?: string | null;
  category_source?: CategorySource | null;
  category_score?: number | null;
  updated_at: string | null;
}

export interface RepoAISummary {
  repo_full_name: string;
  ai_summary_zh: string;
  ai_features: string[];
  ai_tech_stack: string | null;
  model_name: string | null;
  generated_at: string;
}

export interface RepoDetailResponse {
  repo: RepoMetadata;
  stats: RepoRankingStats;
  snapshots: DailySnapshotPoint[];
  user_meta: UserRepoMeta;
  ai_summary: RepoAISummary | null;
  is_custom?: boolean;
  added_at?: string | null;
}

export interface CustomRepoItem {
  repo_full_name: string;
  name: string;
  owner: string;
  url: string;
  homepage: string | null;
  description: string | null;
  language: string | null;
  stars: number;
  forks: number;
  open_issues: number;
  license: string | null;
  topics: string[];
  default_branch: string;
  last_pushed_at?: string | null;
  added_at: string;
  updated_at: string;
  status: UserStatus;
  custom_tags: string[];
  has_notes: boolean;
  ai_summary_zh: string | null;
  ai_summary_short: string | null;
  has_ai_summary: boolean;
  category?: string | null;
  category_source?: CategorySource | null;
  category_score?: number | null;
  relevance_score?: number | null;
}

export interface CustomRepoListResponse {
  total: number;
  languages: string[];
  category_counts?: Record<string, number>;
  items: CustomRepoItem[];
}

export interface AddCustomRepoRequest {
  repo_input: string;
  status?: UserStatus;
  custom_tags?: string[];
  notes_markdown?: string;
}

export interface AddCustomRepoResponse {
  created: boolean;
  message: string;
  item: CustomRepoItem;
}

export interface DeleteCustomRepoResponse {
  deleted: boolean;
  repo_full_name: string;
}

export interface CustomReposQueryParams {
  language?: string;
  status?: string;
  category?: string;
  star_range?: string;
  sort?: string;
  q?: string;
}

export type RepoSource = "all" | "trending" | "custom";

export interface CatalogRepoItem {
  repo_full_name: string;
  name: string;
  owner: string;
  url: string;
  homepage: string | null;
  description: string | null;
  language: string | null;
  stars: number;
  forks: number;
  open_issues: number;
  license: string | null;
  topics: string[];
  default_branch: string;
  first_seen_date: string | null;
  last_seen_date: string | null;
  last_pushed_at?: string | null;
  added_at: string | null;
  updated_at: string | null;
  is_trending: boolean;
  is_custom: boolean;
  status: UserStatus;
  custom_tags: string[];
  has_notes: boolean;
  ai_summary_zh: string | null;
  ai_summary_short: string | null;
  has_ai_summary: boolean;
  category?: string | null;
  category_source?: CategorySource | null;
  category_score?: number | null;
  relevance_score?: number | null;
}

export interface AllReposListResponse {
  total: number;
  db_ready: boolean;
  languages: string[];
  category_counts: Record<string, number>;
  items: CatalogRepoItem[];
}

export interface AllReposQueryParams {
  category?: string;
  source?: RepoSource;
  language?: string;
  status?: string;
  star_range?: string;
  sort?: string;
  q?: string;
}

export interface UpdateUserNoteRequest {
  status: UserStatus;
  custom_tags: string[];
  notes_markdown: string;
  category?: string | null;
}

export interface BatchSummarizeRequest {
  date?: string | null;
  only_new?: boolean;
}

export interface BatchErrorItem {
  repo_full_name: string;
  error: string;
}

export interface BatchSummarizeStatusResponse {
  state: BatchState;
  already_running: boolean;
  date: string | null;
  total: number;
  completed: number;
  succeeded: number;
  failed: number;
  current_repo: string | null;
  errors: BatchErrorItem[];
  started_at: string | null;
  finished_at: string | null;
  message: string | null;
}

export interface SyncResponse {
  success: boolean;
  updated: boolean;
  latest_date: string | null;
  available_dates: string[];
  message: string;
  git_output: string;
}

export interface TrendingQueryParams {
  date?: string;
  language?: string;
  status?: string;
  category?: string;
  star_range?: string;
  sort?: string;
  only_new?: boolean;
  q?: string;
}
