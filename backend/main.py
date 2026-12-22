"""FastAPI application entry point for the local GitHub Trending tracker."""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Awaitable, Callable

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from backend import db as backend_db
from backend.ai_summarizer import (
    AISummarizer,
    AISummarizerConfigError,
    AISummarizerServiceError,
    BatchSummarizeManager,
)
from backend.schemas import (
    BatchSummarizeRequest,
    BatchSummarizeStatusResponse,
    HealthResponse,
    RepoAISummary,
    RepoDetailResponse,
    SyncResponse,
    TrendingListResponse,
    UpdateUserNoteRequest,
    UserRepoMeta,
)

load_dotenv(backend_db.PROJECT_ROOT / ".env", override=False)

DEFAULT_CORS_ORIGINS = [
    "http://localhost:15173",
    "http://127.0.0.1:15173",
    "http://localhost:14173",
    "http://127.0.0.1:14173",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]

GitPullRunner = Callable[[], Awaitable[tuple[int, str, str]]]


def _get_cors_origins() -> list[str]:
    extra = os.getenv("CORS_ORIGINS", "")
    origins = list(DEFAULT_CORS_ORIGINS)
    for item in extra.split(","):
        cleaned = item.strip()
        if cleaned and cleaned not in origins:
            origins.append(cleaned)
    return origins


async def default_git_pull_runner() -> tuple[int, str, str]:
    """Run `git pull --ff-only` in repository root with a 30-second timeout."""
    proc = await asyncio.create_subprocess_exec(
        "git",
        "pull",
        "--ff-only",
        cwd=str(backend_db.PROJECT_ROOT),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(
            proc.communicate(), timeout=30.0
        )
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return -1, "", "git pull timed out after 30s"
    return (
        proc.returncode or 0,
        stdout_bytes.decode("utf-8", errors="replace").strip(),
        stderr_bytes.decode("utf-8", errors="replace").strip(),
    )


def classify_git_sync_error(output: str) -> str:
    """Translate raw git pull --ff-only errors into actionable Chinese messages."""
    lower = output.lower()
    if (
        "not possible to fast-forward" in lower
        or "diverging branches" in lower
        or "cannot fast-forward" in lower
    ):
        return "本地与远端分支已分叉，无法快进合并（--ff-only），请手动检查并处理 Git 状态。"
    if "local changes" in lower or "overwritten by merge" in lower:
        return "本地存在未提交修改导致无法同步，请先提交或暂存修改后再试。"
    if (
        "could not resolve host" in lower
        or "unable to access" in lower
        or "timed out" in lower
        or "connection refused" in lower
    ):
        return "网络连接或远端仓库访问失败，请检查网络及 SSH/HTTPS 凭据。"
    if "no remote" in lower or "no tracking information" in lower:
        return "当前分支尚未关联远端仓库或上游分支，请先配置 origin 与 tracking branch。"
    return f"Git 同步失败：{output or '未知错误'}"


def create_app(
    trending_db_path: Path | str | None = None,
    notes_db_path: Path | str | None = None,
    summarizer: AISummarizer | None = None,
    git_pull_runner: GitPullRunner | None = None,
) -> FastAPI:
    """Build and configure the FastAPI application instance."""
    ai_summarizer = summarizer or AISummarizer()
    batch_manager = BatchSummarizeManager()
    pull_runner = git_pull_runner or default_git_pull_runner

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        backend_db.init_user_notes_db(notes_db_path)
        yield

    application = FastAPI(
        title="GitHub Trending Tracker API",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=_get_cors_origins(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/api/health", response_model=HealthResponse)
    async def health_check() -> HealthResponse:
        return HealthResponse(
            status="ok",
            trending_db_ready=backend_db.trending_db_exists(trending_db_path),
        )

    @application.get("/api/dates", response_model=list[str])
    async def get_dates() -> list[str]:
        return backend_db.list_snapshot_dates(trending_db_path=trending_db_path)

    @application.get("/api/languages", response_model=list[str])
    async def get_languages() -> list[str]:
        return backend_db.list_languages(trending_db_path=trending_db_path)

    @application.get("/api/trending", response_model=TrendingListResponse)
    async def get_trending(
        date: str | None = Query(default=None),
        language: str | None = Query(default=None),
        status: str | None = Query(default=None),
        only_new: bool = Query(default=False),
        q: str | None = Query(default=None),
    ) -> TrendingListResponse:
        norm_language = (
            None
            if not language or not language.strip() or language.strip().lower() == "all"
            else language.strip()
        )
        norm_status: str | None = None
        if status and status.strip():
            candidate = status.strip().lower()
            if candidate != "all" and candidate not in backend_db.VALID_STATUSES:
                raise HTTPException(
                    status_code=422,
                    detail=f"无效的 status 参数: {status}，可选值为 all, {', '.join(backend_db.VALID_STATUSES)}",
                )
            norm_status = candidate

        merged = backend_db.get_merged_trending_list(
            snapshot_date=date,
            language=norm_language,
            status=norm_status,
            only_new=only_new,
            q=q,
            trending_db_path=trending_db_path,
            notes_db_path=notes_db_path,
        )
        items = merged["items"]
        return TrendingListResponse(
            date=merged["date"],
            db_ready=merged["db_ready"],
            total=len(items),
            items=items,
        )

    @application.get("/api/repos/{owner}/{repo}", response_model=RepoDetailResponse)
    async def get_repo_detail(owner: str, repo: str) -> RepoDetailResponse:
        repo_full_name = f"{owner}/{repo}"
        detail = backend_db.get_merged_repo_detail(
            repo_full_name,
            trending_db_path=trending_db_path,
            notes_db_path=notes_db_path,
        )
        if detail is None:
            raise HTTPException(status_code=404, detail=f"未找到仓库: {repo_full_name}")
        return RepoDetailResponse(**detail)

    @application.put("/api/repos/{owner}/{repo}/note", response_model=UserRepoMeta)
    async def update_repo_note(
        owner: str, repo: str, payload: UpdateUserNoteRequest
    ) -> UserRepoMeta:
        repo_full_name = f"{owner}/{repo}"
        saved = backend_db.upsert_user_meta(
            repo_full_name=repo_full_name,
            status=payload.status,
            custom_tags=payload.custom_tags,
            notes_markdown=payload.notes_markdown,
            notes_db_path=notes_db_path,
        )
        return UserRepoMeta(**saved)

    @application.post(
        "/api/repos/{owner}/{repo}/summarize", response_model=RepoAISummary
    )
    async def summarize_single_repo(owner: str, repo: str) -> RepoAISummary:
        repo_full_name = f"{owner}/{repo}"
        detail = backend_db.get_merged_repo_detail(
            repo_full_name,
            trending_db_path=trending_db_path,
            notes_db_path=notes_db_path,
        )
        if detail is None:
            raise HTTPException(status_code=404, detail=f"未找到仓库: {repo_full_name}")

        try:
            summary = await ai_summarizer.summarize_repo(
                detail["repo"], notes_db_path=notes_db_path
            )
        except AISummarizerConfigError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except AISummarizerServiceError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return RepoAISummary(**summary)

    @application.post(
        "/api/trending/summarize-batch",
        response_model=BatchSummarizeStatusResponse,
    )
    async def start_batch_summarize(
        payload: BatchSummarizeRequest | None = None,
    ) -> BatchSummarizeStatusResponse:
        req = payload or BatchSummarizeRequest()
        try:
            status = await batch_manager.start_batch(
                summarizer=ai_summarizer,
                snapshot_date=req.date,
                only_new=req.only_new,
                trending_db_path=trending_db_path,
                notes_db_path=notes_db_path,
            )
        except AISummarizerConfigError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return BatchSummarizeStatusResponse(**status)

    @application.get(
        "/api/trending/summarize-batch/status",
        response_model=BatchSummarizeStatusResponse,
    )
    async def get_batch_summarize_status() -> BatchSummarizeStatusResponse:
        return BatchSummarizeStatusResponse(**batch_manager.get_status())

    @application.post("/api/sync", response_model=SyncResponse)
    async def sync_trending_data() -> SyncResponse:
        returncode, stdout, stderr = await pull_runner()
        combined = "\n".join(part for part in (stdout, stderr) if part).strip()
        dates = backend_db.list_snapshot_dates(trending_db_path=trending_db_path)
        latest_date = dates[0] if dates else None

        if returncode != 0:
            return SyncResponse(
                success=False,
                updated=False,
                latest_date=latest_date,
                available_dates=dates,
                message=classify_git_sync_error(combined),
                git_output=combined,
            )

        lower = combined.lower()
        updated = "already up to date" not in lower and "already up-to-date" not in lower
        message = "已同步最新数据" if updated else "当前已是最新版本，无需更新"
        return SyncResponse(
            success=True,
            updated=updated,
            latest_date=latest_date,
            available_dates=dates,
            message=message,
            git_output=combined,
        )

    return application


app = create_app()
