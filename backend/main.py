"""FastAPI application entry point for the local GitHub Trending tracker."""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Awaitable, Callable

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
from backend.categories import (
    PUBLIC_CATEGORY_DEFINITIONS,
    is_valid_category,
)
from backend.embeddings import (
    BatchClassifyManager,
    EmbeddingClient,
    EmbeddingConfigError,
    EmbeddingServiceError,
    find_similar_repos,
    semantic_search_repos,
)
from backend.github_repo import (
    GitHubRepoFetcher,
    GitHubRepoNotFoundError,
    GitHubRepoRateLimitError,
    GitHubRepoServiceError,
    parse_github_repo_input,
)
from backend.schemas import (
    AddCustomRepoRequest,
    AddCustomRepoResponse,
    AllReposListResponse,
    BatchClassifyRequest,
    BatchClassifyStatusResponse,
    BatchSummarizeRequest,
    BatchSummarizeStatusResponse,
    CategoryDefinition,
    CustomRepoItem,
    CustomRepoListResponse,
    DeleteCustomRepoResponse,
    HealthResponse,
    RepoAISummary,
    RepoDetailResponse,
    SemanticSearchResponse,
    SimilarRepoItem,
    SyncResponse,
    TrendingListResponse,
    UpdateCategoryRequest,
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
    github_fetcher: GitHubRepoFetcher | None = None,
    embedding_client: EmbeddingClient | None = None,
) -> FastAPI:
    """Build and configure the FastAPI application instance."""
    ai_summarizer = summarizer or AISummarizer()
    batch_manager = BatchSummarizeManager()
    classify_manager = BatchClassifyManager()
    embed_client = embedding_client or EmbeddingClient()
    pull_runner = git_pull_runner or default_git_pull_runner
    repo_fetcher = github_fetcher or GitHubRepoFetcher()
    background_tasks: set[asyncio.Task[Any]] = set()

    def _spawn_background(coro: Awaitable[Any]) -> None:
        task = asyncio.create_task(coro)
        background_tasks.add(task)
        task.add_done_callback(background_tasks.discard)

    async def _trigger_background_classify(
        scope: str = "all",
        repo_names: list[str] | None = None,
    ) -> None:
        try:
            await classify_manager.start_batch(
                embedding_client=embed_client,
                summarizer=ai_summarizer,
                scope=scope,
                force=False,
                repo_names=repo_names,
                trending_db_path=trending_db_path,
                notes_db_path=notes_db_path,
                queue_if_running=True,
            )
        except Exception:  # noqa: BLE001 - best-effort auto trigger
            pass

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

    @application.get("/api/categories", response_model=list[CategoryDefinition])
    async def get_categories() -> list[CategoryDefinition]:
        return [CategoryDefinition(**c) for c in PUBLIC_CATEGORY_DEFINITIONS]

    @application.get("/api/trending", response_model=TrendingListResponse)
    async def get_trending(
        date: str | None = Query(default=None),
        language: str | None = Query(default=None),
        status: str | None = Query(default=None),
        category: str | None = Query(default=None),
        star_range: str | None = Query(default=None),
        sort: str = Query(default="rank"),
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
            category=category,
            star_range=star_range,
            sort_by=sort,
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
            category_counts=merged.get("category_counts", {}),
            items=items,
        )

    @application.get("/api/repos", response_model=AllReposListResponse)
    async def list_all_repos(
        category: str | None = Query(default=None),
        source: str = Query(default="all"),
        language: str | None = Query(default=None),
        status: str | None = Query(default=None),
        star_range: str | None = Query(default=None),
        sort: str = Query(default="stars"),
        q: str | None = Query(default=None),
    ) -> AllReposListResponse:
        norm_source = (source or "all").strip().lower()
        if norm_source not in ("all", "trending", "custom"):
            raise HTTPException(
                status_code=422,
                detail=f"无效的 source 参数: {source}，可选值为 all, trending, custom",
            )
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

        merged = backend_db.get_merged_all_repos_list(
            category=category,
            source=norm_source,
            language=norm_language,
            status=norm_status,
            star_range=star_range,
            sort_by=sort,
            q=q,
            trending_db_path=trending_db_path,
            notes_db_path=notes_db_path,
        )
        items = merged["items"]
        return AllReposListResponse(
            total=len(items),
            db_ready=merged["db_ready"],
            languages=merged["languages"],
            category_counts=merged.get("category_counts", {}),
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
        repo_full_name = backend_db.resolve_canonical_repo_name(
            f"{owner}/{repo}",
            trending_db_path=trending_db_path,
            notes_db_path=notes_db_path,
        )
        category_arg: Any = backend_db.UNSET
        category_source_arg: str | None = None
        if "category" in payload.model_fields_set:
            if payload.category is None or not payload.category.strip():
                category_arg = None
                category_source_arg = None
            else:
                cleaned_cat = payload.category.strip()
                if not is_valid_category(cleaned_cat):
                    raise HTTPException(
                        status_code=422, detail=f"无效的分类 key: {payload.category}"
                    )
                category_arg = cleaned_cat
                category_source_arg = "manual"
        saved = backend_db.upsert_user_meta(
            repo_full_name=repo_full_name,
            status=payload.status,
            custom_tags=payload.custom_tags,
            notes_markdown=payload.notes_markdown,
            category=category_arg,
            category_source=category_source_arg,
            notes_db_path=notes_db_path,
        )
        return UserRepoMeta(**saved)

    @application.patch("/api/repos/{owner}/{repo}/category", response_model=UserRepoMeta)
    async def update_repo_category(
        owner: str, repo: str, payload: UpdateCategoryRequest
    ) -> UserRepoMeta:
        if not is_valid_category(payload.category):
            raise HTTPException(
                status_code=422, detail=f"无效的分类 key: {payload.category}"
            )
        repo_full_name = backend_db.resolve_canonical_repo_name(
            f"{owner}/{repo}",
            trending_db_path=trending_db_path,
            notes_db_path=notes_db_path,
        )
        saved = backend_db.upsert_repo_category(
            repo_full_name=repo_full_name,
            category=payload.category,
            category_source="manual",
            category_score=None,
            force=True,
            notes_db_path=notes_db_path,
        )
        return UserRepoMeta(**saved)

    @application.get("/api/repos/{owner}/{repo}/similar", response_model=list[SimilarRepoItem])
    async def get_similar_repos(
        owner: str,
        repo: str,
        top_k: int = Query(default=5, ge=1, le=20),
    ) -> list[SimilarRepoItem]:
        repo_full_name = f"{owner}/{repo}"
        items = find_similar_repos(
            repo_full_name=repo_full_name,
            top_k=top_k,
            trending_db_path=trending_db_path,
            notes_db_path=notes_db_path,
        )
        return [SimilarRepoItem(**it) for it in items]

    @application.post("/api/classify/batch", response_model=BatchClassifyStatusResponse)
    async def start_batch_classify(
        payload: BatchClassifyRequest | None = None,
    ) -> BatchClassifyStatusResponse:
        req = payload or BatchClassifyRequest()
        status = await classify_manager.start_batch(
            embedding_client=embed_client,
            summarizer=ai_summarizer,
            scope=req.scope,
            force=req.force,
            llm_fallback=req.llm_fallback,
            trending_db_path=trending_db_path,
            notes_db_path=notes_db_path,
        )
        return BatchClassifyStatusResponse(**status)

    @application.get(
        "/api/classify/batch/status", response_model=BatchClassifyStatusResponse
    )
    async def get_batch_classify_status() -> BatchClassifyStatusResponse:
        return BatchClassifyStatusResponse(**classify_manager.get_status())

    @application.get("/api/search/semantic", response_model=SemanticSearchResponse)
    async def semantic_search(
        q: str = Query(..., min_length=1),
        scope: str = Query(default="all"),
        top_k: int = Query(default=20, ge=1, le=50),
    ) -> SemanticSearchResponse:
        norm_scope = scope if scope in ("all", "trending", "custom") else "all"
        try:
            items = await semantic_search_repos(
                query=q,
                embedding_client=embed_client,
                scope=norm_scope,
                top_k=top_k,
                trending_db_path=trending_db_path,
                notes_db_path=notes_db_path,
            )
        except EmbeddingConfigError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except EmbeddingServiceError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return SemanticSearchResponse(
            query=q.strip(),
            total=len(items),
            items=[SimilarRepoItem(**it) for it in items],
        )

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
        _spawn_background(
            _trigger_background_classify(
                scope="all", repo_names=[detail["repo"]["repo_full_name"]]
            )
        )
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
        if updated:
            _spawn_background(_trigger_background_classify(scope="all"))
        return SyncResponse(
            success=True,
            updated=updated,
            latest_date=latest_date,
            available_dates=dates,
            message=message,
            git_output=combined,
        )

    @application.get("/api/custom-repos", response_model=CustomRepoListResponse)
    async def list_custom_repos(
        language: str | None = Query(default=None),
        status: str | None = Query(default=None),
        category: str | None = Query(default=None),
        star_range: str | None = Query(default=None),
        sort: str = Query(default="added_at"),
        q: str | None = Query(default=None),
    ) -> CustomRepoListResponse:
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

        merged = backend_db.get_merged_custom_repos_list(
            language=norm_language,
            status=norm_status,
            category=category,
            star_range=star_range,
            sort_by=sort,
            q=q,
            notes_db_path=notes_db_path,
        )
        items = merged["items"]
        return CustomRepoListResponse(
            total=len(items),
            languages=merged["languages"],
            category_counts=merged.get("category_counts", {}),
            items=items,
        )

    @application.post("/api/custom-repos", response_model=AddCustomRepoResponse)
    async def add_custom_repo(
        payload: AddCustomRepoRequest,
    ) -> AddCustomRepoResponse:
        try:
            owner, repo = parse_github_repo_input(payload.repo_input)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        try:
            repo_meta = await repo_fetcher.fetch_repo(owner, repo)
        except GitHubRepoNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except GitHubRepoRateLimitError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except GitHubRepoServiceError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        saved_repo, created = backend_db.upsert_custom_repo(
            repo_meta, notes_db_path=notes_db_path
        )
        canonical_name = saved_repo["repo_full_name"]

        if (
            payload.status is not None
            or payload.custom_tags is not None
            or payload.notes_markdown is not None
        ):
            existing_meta = backend_db.get_user_meta(
                canonical_name, notes_db_path=notes_db_path
            )
            backend_db.upsert_user_meta(
                repo_full_name=canonical_name,
                status=payload.status or existing_meta["status"],
                custom_tags=(
                    payload.custom_tags
                    if payload.custom_tags is not None
                    else existing_meta["custom_tags"]
                ),
                notes_markdown=(
                    payload.notes_markdown
                    if payload.notes_markdown is not None
                    else existing_meta["notes_markdown"]
                ),
                notes_db_path=notes_db_path,
            )

        merged_item = backend_db.get_merged_custom_repo_item(
            canonical_name, notes_db_path=notes_db_path
        )
        assert merged_item is not None
        message = (
            f"已添加 {canonical_name} 到手动收藏"
            if created
            else f"{canonical_name} 已在手动收藏中，已刷新最新仓库信息"
        )
        _spawn_background(
            _trigger_background_classify(scope="custom", repo_names=[canonical_name])
        )
        return AddCustomRepoResponse(
            created=created,
            message=message,
            item=CustomRepoItem(**merged_item),
        )

    @application.post(
        "/api/custom-repos/{owner}/{repo}/refresh", response_model=CustomRepoItem
    )
    async def refresh_custom_repo(owner: str, repo: str) -> CustomRepoItem:
        repo_full_name = f"{owner}/{repo}"
        existing = backend_db.get_custom_repo(
            repo_full_name, notes_db_path=notes_db_path
        )
        if existing is None:
            raise HTTPException(
                status_code=404, detail=f"手动收藏中未找到仓库: {repo_full_name}"
            )

        try:
            repo_meta = await repo_fetcher.fetch_repo(
                existing["owner"], existing["name"]
            )
        except GitHubRepoNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except GitHubRepoRateLimitError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except GitHubRepoServiceError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        saved_repo, _ = backend_db.upsert_custom_repo(
            repo_meta, notes_db_path=notes_db_path
        )
        merged_item = backend_db.get_merged_custom_repo_item(
            saved_repo["repo_full_name"], notes_db_path=notes_db_path
        )
        assert merged_item is not None
        return CustomRepoItem(**merged_item)

    @application.delete(
        "/api/custom-repos/{owner}/{repo}", response_model=DeleteCustomRepoResponse
    )
    async def remove_custom_repo(
        owner: str, repo: str
    ) -> DeleteCustomRepoResponse:
        repo_full_name = f"{owner}/{repo}"
        existing = backend_db.get_custom_repo(
            repo_full_name, notes_db_path=notes_db_path
        )
        if existing is None:
            raise HTTPException(
                status_code=404, detail=f"手动收藏中未找到仓库: {repo_full_name}"
            )
        canonical_name = existing["repo_full_name"]
        deleted = backend_db.delete_custom_repo(
            canonical_name, notes_db_path=notes_db_path
        )
        return DeleteCustomRepoResponse(
            deleted=deleted, repo_full_name=canonical_name
        )

    return application


app = create_app()
