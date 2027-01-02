"""Pydantic v2 request and response schemas for the FastAPI backend."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

UserStatus = Literal["unread", "read", "to_try", "archived"]
BatchState = Literal["idle", "running", "completed", "error"]
CategorySource = Literal["manual", "llm", "embedding", "rule"]


class CategoryDefinition(BaseModel):
    key: str
    label: str
    description: str


class UpdateCategoryRequest(BaseModel):
    category: str = Field(..., min_length=1)


class BatchClassifyRequest(BaseModel):
    scope: Literal["all", "trending", "custom"] = "all"
    force: bool = False
    llm_fallback: bool | None = None


class BatchErrorItem(BaseModel):
    repo_full_name: str
    error: str


class BatchClassifyStatusResponse(BaseModel):
    state: BatchState = "idle"
    already_running: bool = False
    scope: str = "all"
    total: int = 0
    completed: int = 0
    embedded: int = 0
    classified_embedding: int = 0
    classified_llm: int = 0
    classified_rule: int = 0
    skipped_manual: int = 0
    failed: int = 0
    current_repo: str | None = None
    errors: list[BatchErrorItem] = Field(default_factory=list)
    started_at: str | None = None
    finished_at: str | None = None
    message: str | None = None


class SimilarRepoItem(BaseModel):
    repo_full_name: str
    owner: str
    name: str
    description: str | None = None
    language: str | None = None
    stars: int = 0
    category: str | None = None
    status: UserStatus = "unread"
    ai_summary_zh: str | None = None
    similarity: float = 0.0


class SemanticSearchResponse(BaseModel):
    query: str
    total: int
    items: list[SimilarRepoItem] = Field(default_factory=list)


class TrendingRepoItem(BaseModel):
    repo_full_name: str
    name: str
    owner: str
    url: str
    homepage: str | None = None
    description: str | None = None
    language: str | None = None
    rank: int
    stars_total: int = 0
    stars_today: int = 0
    forks: int = 0
    open_issues: int = 0
    license: str | None = None
    topics: list[str] = Field(default_factory=list)
    default_branch: str = "main"
    first_seen_date: str
    last_seen_date: str
    snapshot_date: str
    is_new: bool
    status: UserStatus = "unread"
    custom_tags: list[str] = Field(default_factory=list)
    has_notes: bool = False
    ai_summary_zh: str | None = None
    ai_summary_short: str | None = None
    has_ai_summary: bool = False
    category: str | None = None
    category_source: CategorySource | None = None
    category_score: float | None = None
    relevance_score: float | None = None

    @field_validator("forks", "open_issues", "stars_total", "stars_today", mode="before")
    @classmethod
    def _none_to_zero(cls, value: object) -> object:
        return 0 if value is None else value


class TrendingListResponse(BaseModel):
    date: str | None = None
    db_ready: bool
    total: int
    category_counts: dict[str, int] = Field(default_factory=dict)
    items: list[TrendingRepoItem] = Field(default_factory=list)


class RepoMetadata(BaseModel):
    repo_full_name: str
    name: str
    owner: str
    url: str
    homepage: str | None = None
    description: str | None = None
    language: str | None = None
    stars: int = 0
    forks: int = 0
    open_issues: int = 0
    license: str | None = None
    topics: list[str] = Field(default_factory=list)
    repo_created_at: str | None = None
    last_pushed_at: str | None = None
    latest_release: str | None = None
    default_branch: str = "main"
    first_seen_date: str
    last_seen_date: str
    updated_at: str

    @field_validator("stars", "forks", "open_issues", mode="before")
    @classmethod
    def _none_to_zero(cls, value: object) -> object:
        return 0 if value is None else value


class RepoRankingStats(BaseModel):
    first_seen_date: str
    total_days: int
    best_rank: int | None = None


class DailySnapshotPoint(BaseModel):
    snapshot_date: str
    rank: int
    stars_total: int
    stars_today: int
    language_filter: str = "all"


class UserRepoMeta(BaseModel):
    repo_full_name: str
    status: UserStatus = "unread"
    custom_tags: list[str] = Field(default_factory=list)
    notes_markdown: str = ""
    category: str | None = None
    category_source: CategorySource | None = None
    category_score: float | None = None
    updated_at: str | None = None


class RepoAISummary(BaseModel):
    repo_full_name: str
    ai_summary_zh: str
    ai_features: list[str] = Field(default_factory=list)
    ai_tech_stack: str | None = None
    model_name: str | None = None
    generated_at: str


class RepoDetailResponse(BaseModel):
    repo: RepoMetadata
    stats: RepoRankingStats
    snapshots: list[DailySnapshotPoint] = Field(default_factory=list)
    user_meta: UserRepoMeta
    ai_summary: RepoAISummary | None = None
    is_custom: bool = False
    added_at: str | None = None


class CustomRepoItem(BaseModel):
    repo_full_name: str
    name: str
    owner: str
    url: str
    homepage: str | None = None
    description: str | None = None
    language: str | None = None
    stars: int = 0
    forks: int = 0
    open_issues: int = 0
    license: str | None = None
    topics: list[str] = Field(default_factory=list)
    default_branch: str = "main"
    last_pushed_at: str | None = None
    added_at: str
    updated_at: str
    status: UserStatus = "unread"
    custom_tags: list[str] = Field(default_factory=list)
    has_notes: bool = False
    ai_summary_zh: str | None = None
    ai_summary_short: str | None = None
    has_ai_summary: bool = False
    category: str | None = None
    category_source: CategorySource | None = None
    category_score: float | None = None
    relevance_score: float | None = None

    @field_validator("stars", "forks", "open_issues", mode="before")
    @classmethod
    def _none_to_zero(cls, value: object) -> object:
        return 0 if value is None else value


class CustomRepoListResponse(BaseModel):
    total: int
    languages: list[str] = Field(default_factory=list)
    category_counts: dict[str, int] = Field(default_factory=dict)
    items: list[CustomRepoItem] = Field(default_factory=list)


class CatalogRepoItem(BaseModel):
    repo_full_name: str
    name: str
    owner: str
    url: str
    homepage: str | None = None
    description: str | None = None
    language: str | None = None
    stars: int = 0
    forks: int = 0
    open_issues: int = 0
    license: str | None = None
    topics: list[str] = Field(default_factory=list)
    default_branch: str = "main"
    first_seen_date: str | None = None
    last_seen_date: str | None = None
    last_pushed_at: str | None = None
    added_at: str | None = None
    updated_at: str | None = None
    is_trending: bool = False
    is_custom: bool = False
    status: UserStatus = "unread"
    custom_tags: list[str] = Field(default_factory=list)
    has_notes: bool = False
    ai_summary_zh: str | None = None
    ai_summary_short: str | None = None
    has_ai_summary: bool = False
    category: str | None = None
    category_source: CategorySource | None = None
    category_score: float | None = None
    relevance_score: float | None = None

    @field_validator("stars", "forks", "open_issues", mode="before")
    @classmethod
    def _none_to_zero(cls, value: object) -> object:
        return 0 if value is None else value


class AllReposListResponse(BaseModel):
    total: int
    db_ready: bool
    languages: list[str] = Field(default_factory=list)
    category_counts: dict[str, int] = Field(default_factory=dict)
    items: list[CatalogRepoItem] = Field(default_factory=list)


class AddCustomRepoRequest(BaseModel):
    repo_input: str = Field(..., min_length=1)
    status: UserStatus | None = None
    custom_tags: list[str] | None = None
    notes_markdown: str | None = None


class AddCustomRepoResponse(BaseModel):
    created: bool
    message: str
    item: CustomRepoItem


class DeleteCustomRepoResponse(BaseModel):
    deleted: bool
    repo_full_name: str


class UpdateUserNoteRequest(BaseModel):
    status: UserStatus = "unread"
    custom_tags: list[str] = Field(default_factory=list)
    notes_markdown: str = ""
    category: str | None = None


class BatchSummarizeRequest(BaseModel):
    date: str | None = None
    only_new: bool = True


class BatchSummarizeStatusResponse(BaseModel):
    state: BatchState = "idle"
    already_running: bool = False
    date: str | None = None
    total: int = 0
    completed: int = 0
    succeeded: int = 0
    failed: int = 0
    current_repo: str | None = None
    errors: list[BatchErrorItem] = Field(default_factory=list)
    started_at: str | None = None
    finished_at: str | None = None
    message: str | None = None


class SyncResponse(BaseModel):
    success: bool
    updated: bool
    latest_date: str | None = None
    available_dates: list[str] = Field(default_factory=list)
    message: str
    git_output: str = ""


class HealthResponse(BaseModel):
    status: str = "ok"
    trending_db_ready: bool
