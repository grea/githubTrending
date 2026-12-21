"""Pydantic v2 request and response schemas for the FastAPI backend."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

UserStatus = Literal["unread", "read", "to_try", "archived"]
BatchState = Literal["idle", "running", "completed", "error"]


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

    @field_validator("forks", "open_issues", "stars_total", "stars_today", mode="before")
    @classmethod
    def _none_to_zero(cls, value: object) -> object:
        return 0 if value is None else value


class TrendingListResponse(BaseModel):
    date: str | None = None
    db_ready: bool
    total: int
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


class UpdateUserNoteRequest(BaseModel):
    status: UserStatus = "unread"
    custom_tags: list[str] = Field(default_factory=list)
    notes_markdown: str = ""


class BatchSummarizeRequest(BaseModel):
    date: str | None = None
    only_new: bool = True


class BatchErrorItem(BaseModel):
    repo_full_name: str
    error: str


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
