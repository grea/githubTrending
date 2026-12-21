export type UserStatus = "unread" | "read" | "to_try" | "archived";

export type BatchState = "idle" | "running" | "completed" | "error";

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
}

export interface TrendingListResponse {
  date: string | null;
  db_ready: boolean;
  total: number;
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
}

export interface UpdateUserNoteRequest {
  status: UserStatus;
  custom_tags: string[];
  notes_markdown: string;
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
  only_new?: boolean;
  q?: string;
}
