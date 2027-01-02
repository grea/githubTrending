"""Semantic embedding (bge-m3), hybrid auto-classification, and similarity search."""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable, Sequence
from zoneinfo import ZoneInfo

import openai

from backend import db as backend_db
from backend.ai_summarizer import AISummarizer
from backend.categories import (
    CATEGORY_DEFINITIONS,
    build_prototype_hash,
    build_repo_embedding_text,
    classify_by_embedding,
    classify_repo_by_rules,
    cosine_similarity,
    is_valid_category,
)

logger = logging.getLogger(__name__)

DEFAULT_EMBEDDING_MODEL = "bge-m3"
DEFAULT_EMBEDDING_TIMEOUT = 60.0
DEFAULT_TIMEZONE = "Asia/Shanghai"
EMBED_BATCH_SIZE = 16

EmbedFn = Callable[[list[str], str], Awaitable[list[list[float]]]]


def _now_iso() -> str:
    tz_name = os.getenv("TZ") or DEFAULT_TIMEZONE
    return datetime.now(ZoneInfo(tz_name)).isoformat(timespec="seconds")


class EmbeddingConfigError(RuntimeError):
    """Raised when embedding endpoint configuration is missing."""


class EmbeddingServiceError(RuntimeError):
    """Raised when embedding API fails."""


class EmbeddingClient:
    """OpenAI-compatible embeddings client reusing LLM_BASE_URL and LLM_API_KEY."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
        embed_fn: EmbedFn | None = None,
    ) -> None:
        self._base_url = base_url
        self._api_key = api_key
        self._model = model
        self._timeout = timeout
        self._embed_fn = embed_fn

    def resolve_config(self) -> tuple[str, str, str, float]:
        raw_base = (
            self._base_url
            if self._base_url is not None
            else (os.getenv("LLM_EMBEDDING_BASE_URL") or os.getenv("LLM_BASE_URL", ""))
        )
        raw_key = (
            self._api_key
            if self._api_key is not None
            else (os.getenv("LLM_EMBEDDING_API_KEY") or os.getenv("LLM_API_KEY", "local"))
        )
        raw_model = (
            self._model
            if self._model is not None
            else os.getenv("LLM_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)
        )
        base_url = raw_base.strip()
        api_key = raw_key.strip() or "local"
        model = raw_model.strip() or DEFAULT_EMBEDDING_MODEL
        timeout = float(self._timeout or DEFAULT_EMBEDDING_TIMEOUT)
        if not base_url and self._embed_fn is None:
            raise EmbeddingConfigError(
                "尚未配置 LLM_BASE_URL（或 LLM_EMBEDDING_BASE_URL），无法调用 bge-m3 向量服务。"
            )
        return base_url, api_key, model, timeout

    async def embed_texts(self, texts: Sequence[str]) -> tuple[list[list[float]], str]:
        """Compute embeddings for a batch of texts, returning (vectors, model_name)."""
        if not texts:
            return [], self.resolve_config()[2]
        base_url, api_key, model, timeout = self.resolve_config()
        cleaned = [t.strip() or "empty" for t in texts]

        try:
            if self._embed_fn is not None:
                vecs = await self._embed_fn(cleaned, model)
            else:
                async with openai.AsyncOpenAI(
                    api_key=api_key,
                    base_url=base_url,
                    timeout=timeout,
                    max_retries=1,
                ) as client:
                    resp = await client.embeddings.create(
                        model=model,
                        input=cleaned,
                    )
                ordered = sorted(resp.data, key=lambda item: item.index)
                vecs = [list(item.embedding) for item in ordered]
        except EmbeddingConfigError:
            raise
        except Exception as exc:
            raise EmbeddingServiceError(
                f"调用向量模型失败（model={model}）: {exc}"
            ) from exc

        if len(vecs) != len(cleaned):
            raise EmbeddingServiceError(
                f"向量返回数量不匹配：期望 {len(cleaned)}，实际 {len(vecs)}"
            )
        return vecs, model

    async def ensure_category_prototypes(
        self,
        notes_db_path: Path | str | None = None,
    ) -> dict[str, list[float]]:
        """Ensure category prototype embeddings are computed and cached in SQLite."""
        _, _, model, _ = self.resolve_config()
        cached = backend_db.get_category_prototypes_map(notes_db_path=notes_db_path)

        to_embed: list[tuple[dict[str, Any], str]] = []
        result: dict[str, list[float]] = {}
        for cat_def in CATEGORY_DEFINITIONS:
            key = cat_def["key"]
            h = build_prototype_hash(cat_def)
            rec = cached.get(key)
            if rec and rec["model_name"] == model and rec["text_hash"] == h and rec["vector"]:
                result[key] = rec["vector"]
            else:
                to_embed.append((cat_def, h))

        if to_embed:
            texts = [
                f"{cat['label']}：{cat['description']}。{cat['prototype_text']}"
                for cat, _ in to_embed
            ]
            vecs, used_model = await self.embed_texts(texts)
            for (cat, h), vec in zip(to_embed, vecs):
                backend_db.upsert_category_prototype(
                    category_key=cat["key"],
                    model_name=used_model,
                    text_hash=h,
                    vector=vec,
                    notes_db_path=notes_db_path,
                )
                result[cat["key"]] = vec

        return result


def _llm_fallback_enabled() -> bool:
    raw = os.getenv("CLASSIFY_LLM_FALLBACK", "true").strip().lower()
    return raw not in ("0", "false", "no", "off")


class BatchClassifyManager:
    """In-memory single-task mutex manager for incremental bge-m3 + LLM classification."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None
        self._state: str = "idle"
        self._scope: str = "all"
        self._total: int = 0
        self._completed: int = 0
        self._embedded: int = 0
        self._classified_embedding: int = 0
        self._classified_llm: int = 0
        self._classified_rule: int = 0
        self._skipped_manual: int = 0
        self._failed: int = 0
        self._current_repo: str | None = None
        self._errors: list[dict[str, str]] = []
        self._started_at: str | None = None
        self._finished_at: str | None = None
        self._message: str | None = None
        self._pending_jobs: list[dict[str, Any]] = []

    def get_status(self, already_running: bool = False) -> dict[str, Any]:
        return {
            "state": self._state,
            "already_running": already_running,
            "scope": self._scope,
            "total": self._total,
            "completed": self._completed,
            "embedded": self._embedded,
            "classified_embedding": self._classified_embedding,
            "classified_llm": self._classified_llm,
            "classified_rule": self._classified_rule,
            "skipped_manual": self._skipped_manual,
            "failed": self._failed,
            "current_repo": self._current_repo,
            "errors": list(self._errors),
            "started_at": self._started_at,
            "finished_at": self._finished_at,
            "message": self._message,
        }

    async def start_batch(
        self,
        embedding_client: EmbeddingClient,
        summarizer: AISummarizer | None = None,
        scope: str = "all",
        force: bool = False,
        llm_fallback: bool | None = None,
        repo_names: Sequence[str] | None = None,
        trending_db_path: Path | str | None = None,
        notes_db_path: Path | str | None = None,
        queue_if_running: bool = False,
    ) -> dict[str, Any]:
        async with self._lock:
            if self._state == "running" and self._task is not None and not self._task.done():
                if queue_if_running:
                    self._pending_jobs.append(
                        {
                            "embedding_client": embedding_client,
                            "summarizer": summarizer,
                            "scope": scope,
                            "force": force,
                            "llm_fallback": llm_fallback,
                            "repo_names": list(repo_names) if repo_names is not None else None,
                            "trending_db_path": trending_db_path,
                            "notes_db_path": notes_db_path,
                        }
                    )
                return self.get_status(already_running=True)

            repos = backend_db.list_all_known_repos(
                scope=scope,
                trending_db_path=trending_db_path,
                notes_db_path=notes_db_path,
            )
            if repo_names is not None:
                wanted = {r.lower() for r in repo_names}
                repos = [r for r in repos if r["repo_full_name"].lower() in wanted]

            now = _now_iso()
            self._scope = scope
            self._total = len(repos)
            self._completed = 0
            self._embedded = 0
            self._classified_embedding = 0
            self._classified_llm = 0
            self._classified_rule = 0
            self._skipped_manual = 0
            self._failed = 0
            self._current_repo = None
            self._errors = []
            self._started_at = now
            self._finished_at = None

            if not repos:
                self._state = "completed"
                self._finished_at = now
                self._message = "没有需要分类的项目"
                return self.get_status(already_running=False)

            use_llm = _llm_fallback_enabled() if llm_fallback is None else llm_fallback
            self._state = "running"
            self._message = f"正在自动分类 {len(repos)} 个项目..."
            self._task = asyncio.create_task(
                self._worker(
                    embedding_client=embedding_client,
                    summarizer=summarizer,
                    repos=repos,
                    force=force,
                    use_llm=use_llm,
                    notes_db_path=notes_db_path,
                )
            )
            return self.get_status(already_running=False)

    async def _worker(
        self,
        embedding_client: EmbeddingClient,
        summarizer: AISummarizer | None,
        repos: list[dict[str, Any]],
        force: bool,
        use_llm: bool,
        notes_db_path: Path | str | None,
    ) -> None:
        all_names = [r["repo_full_name"] for r in repos]
        existing_embeddings = backend_db.get_repo_embeddings_map(
            all_names, notes_db_path=notes_db_path
        )

        # 1. Try initializing prototypes via bge-m3; gracefully fall back to rules if unavailable.
        prototypes: dict[str, list[float]] = {}
        embed_model = DEFAULT_EMBEDDING_MODEL
        embed_available = False
        try:
            _, _, embed_model, _ = embedding_client.resolve_config()
            prototypes = await embedding_client.ensure_category_prototypes(
                notes_db_path=notes_db_path
            )
            embed_available = bool(prototypes)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Embedding service unavailable, falling back to rules: %s", exc)
            self._errors.append({"repo_full_name": "__prototypes__", "error": str(exc)})

        # 2. Compute missing or stale repo embeddings in batches.
        repo_vectors: dict[str, list[float]] = {}
        to_embed: list[tuple[dict[str, Any], str, str]] = []
        for repo in repos:
            name = repo["repo_full_name"]
            text, text_hash = build_repo_embedding_text(repo, repo.get("ai_summary"))
            rec = existing_embeddings.get(name)
            if (
                not force
                and rec
                and rec["model_name"] == embed_model
                and rec["text_hash"] == text_hash
                and rec["vector"]
            ):
                repo_vectors[name] = rec["vector"]
            elif embed_available:
                to_embed.append((repo, text, text_hash))

        if embed_available and to_embed:
            for idx in range(0, len(to_embed), EMBED_BATCH_SIZE):
                chunk = to_embed[idx : idx + EMBED_BATCH_SIZE]
                self._current_repo = chunk[0][0]["repo_full_name"]
                try:
                    vecs, used_model = await embedding_client.embed_texts(
                        [item[1] for item in chunk]
                    )
                    for (repo, _text, text_hash), vec in zip(chunk, vecs):
                        name = repo["repo_full_name"]
                        backend_db.upsert_repo_embedding(
                            repo_full_name=name,
                            model_name=used_model,
                            text_hash=text_hash,
                            vector=vec,
                            notes_db_path=notes_db_path,
                        )
                        repo_vectors[name] = vec
                        self._embedded += 1
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Batch embedding chunk failed: %s", exc)
                    self._errors.append(
                        {"repo_full_name": chunk[0][0]["repo_full_name"], "error": str(exc)}
                    )

        # 3. Classify each repo (bge-m3 -> optional LLM review -> rule fallback).
        skipped_up_to_date = 0
        for repo in repos:
            name = repo["repo_full_name"]
            self._current_repo = name
            meta = repo.get("user_meta") or {}
            try:
                if meta.get("category_source") == "manual":
                    self._skipped_manual += 1
                    continue

                if (
                    not force
                    and meta.get("category")
                    and meta.get("category_source") in ("embedding", "llm")
                    and name in existing_embeddings
                    and existing_embeddings[name]["model_name"] == embed_model
                    and existing_embeddings[name]["text_hash"]
                    == build_repo_embedding_text(repo, repo.get("ai_summary"))[1]
                ):
                    skipped_up_to_date += 1
                    continue

                vec = repo_vectors.get(name)
                if embed_available and vec:
                    best_key, best_score, _margin, is_ambiguous = classify_by_embedding(
                        vec, prototypes
                    )
                    if not is_ambiguous:
                        backend_db.upsert_repo_category(
                            repo_full_name=name,
                            category=best_key,
                            category_source="embedding",
                            category_score=best_score,
                            notes_db_path=notes_db_path,
                        )
                        self._classified_embedding += 1
                    elif use_llm and summarizer is not None:
                        llm_cat = await summarizer.classify_repo(
                            repo, ai_summary=repo.get("ai_summary")
                        )
                        if llm_cat and is_valid_category(llm_cat):
                            backend_db.upsert_repo_category(
                                repo_full_name=name,
                                category=llm_cat,
                                category_source="llm",
                                category_score=best_score,
                                notes_db_path=notes_db_path,
                            )
                            self._classified_llm += 1
                        else:
                            backend_db.upsert_repo_category(
                                repo_full_name=name,
                                category=best_key,
                                category_source="embedding",
                                category_score=best_score,
                                notes_db_path=notes_db_path,
                            )
                            self._classified_embedding += 1
                    else:
                        backend_db.upsert_repo_category(
                            repo_full_name=name,
                            category=best_key,
                            category_source="embedding",
                            category_score=best_score,
                            notes_db_path=notes_db_path,
                        )
                        self._classified_embedding += 1
                else:
                    rule_cat = classify_repo_by_rules(repo, repo.get("ai_summary"))
                    if use_llm and summarizer is not None and rule_cat == "other":
                        llm_cat = await summarizer.classify_repo(
                            repo, ai_summary=repo.get("ai_summary")
                        )
                        if llm_cat and is_valid_category(llm_cat):
                            backend_db.upsert_repo_category(
                                repo_full_name=name,
                                category=llm_cat,
                                category_source="llm",
                                category_score=None,
                                notes_db_path=notes_db_path,
                            )
                            self._classified_llm += 1
                            continue
                    backend_db.upsert_repo_category(
                        repo_full_name=name,
                        category=rule_cat,
                        category_source="rule",
                        category_score=None,
                        notes_db_path=notes_db_path,
                    )
                    self._classified_rule += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed classifying %s: %s", name, exc)
                self._failed += 1
                self._errors.append({"repo_full_name": name, "error": str(exc)})
            finally:
                self._completed += 1

        self._current_repo = None
        self._finished_at = _now_iso()
        non_failed = (
            self._classified_embedding
            + self._classified_llm
            + self._classified_rule
            + self._skipped_manual
            + skipped_up_to_date
        )
        if self._failed > 0 and non_failed == 0:
            self._state = "error"
            self._message = f"自动分类失败：共 {self._failed} 个项目出错"
        else:
            self._state = "completed"
            parts = [
                f"语义 {self._classified_embedding} 个",
                f"LLM 复核 {self._classified_llm} 个",
                f"规则兜底 {self._classified_rule} 个",
                f"保留手动 {self._skipped_manual} 个",
            ]
            if skipped_up_to_date > 0:
                parts.append(f"已最新 {skipped_up_to_date} 个")
            self._message = "分类完成：" + "、".join(parts)

        # Drain any queued background triggers coalesced while this batch was running.
        next_job: dict[str, Any] | None = None
        async with self._lock:
            if self._pending_jobs:
                queued = self._pending_jobs
                self._pending_jobs = []
                last = queued[-1]
                has_full = any(job["repo_names"] is None for job in queued)
                if has_full:
                    merged_scope = (
                        "all"
                        if any(job["scope"] == "all" for job in queued)
                        or len({job["scope"] for job in queued}) > 1
                        else last["scope"]
                    )
                    merged_names = None
                else:
                    merged_scope = (
                        "all"
                        if len({job["scope"] for job in queued}) > 1
                        else last["scope"]
                    )
                    seen_names: list[str] = []
                    seen_low: set[str] = set()
                    for job in queued:
                        for n in job["repo_names"] or []:
                            if n.lower() not in seen_low:
                                seen_low.add(n.lower())
                                seen_names.append(n)
                    merged_names = seen_names
                next_job = {
                    **last,
                    "scope": merged_scope,
                    "repo_names": merged_names,
                    "force": any(job["force"] for job in queued),
                }
        if next_job is not None:
            await self.start_batch(
                embedding_client=next_job["embedding_client"],
                summarizer=next_job["summarizer"],
                scope=next_job["scope"],
                force=next_job["force"],
                llm_fallback=next_job["llm_fallback"],
                repo_names=next_job["repo_names"],
                trending_db_path=next_job["trending_db_path"],
                notes_db_path=next_job["notes_db_path"],
            )


def find_similar_repos(
    repo_full_name: str,
    top_k: int = 5,
    trending_db_path: Path | str | None = None,
    notes_db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Return top_k semantically similar repos using cached bge-m3 embeddings."""
    all_embeddings = backend_db.get_repo_embeddings_map(notes_db_path=notes_db_path)
    if not all_embeddings:
        return []

    target_rec = all_embeddings.get(repo_full_name)
    if target_rec is None:
        lower = repo_full_name.lower()
        for k, v in all_embeddings.items():
            if k.lower() == lower:
                target_rec = v
                repo_full_name = k
                break
    if target_rec is None or not target_rec["vector"]:
        return []

    target_vec = target_rec["vector"]
    scored: list[tuple[str, float]] = []
    for name, rec in all_embeddings.items():
        if name == repo_full_name or not rec["vector"]:
            continue
        sim = cosine_similarity(target_vec, rec["vector"])
        if sim > 0.0:
            scored.append((name, sim))
    scored.sort(key=lambda pair: pair[1], reverse=True)
    top = scored[: max(1, min(top_k, 20))]
    if not top:
        return []

    all_repos = {
        r["repo_full_name"]: r
        for r in backend_db.list_all_known_repos(
            scope="all",
            trending_db_path=trending_db_path,
            notes_db_path=notes_db_path,
        )
    }
    results: list[dict[str, Any]] = []
    for name, sim in top:
        repo = all_repos.get(name)
        if repo is None:
            continue
        summary = repo.get("ai_summary")
        meta = repo.get("user_meta") or {}
        results.append(
            {
                "repo_full_name": name,
                "owner": repo["owner"],
                "name": repo["name"],
                "description": repo.get("description"),
                "language": repo.get("language"),
                "stars": int(repo.get("stars") or 0),
                "category": meta.get("category"),
                "status": meta.get("status") or "unread",
                "ai_summary_zh": summary["ai_summary_zh"] if summary else None,
                "similarity": round(sim, 4),
            }
        )
    return results


async def semantic_search_repos(
    query: str,
    embedding_client: EmbeddingClient,
    scope: str = "all",
    top_k: int = 20,
    trending_db_path: Path | str | None = None,
    notes_db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Rank repos semantically against a natural-language query using bge-m3."""
    cleaned = query.strip()
    if not cleaned:
        return []

    vecs, _ = await embedding_client.embed_texts([cleaned])
    q_vec = vecs[0]

    all_repos = backend_db.list_all_known_repos(
        scope=scope,
        trending_db_path=trending_db_path,
        notes_db_path=notes_db_path,
    )
    if not all_repos:
        return []

    repo_names = [r["repo_full_name"] for r in all_repos]
    emb_map = backend_db.get_repo_embeddings_map(
        repo_names, notes_db_path=notes_db_path
    )
    by_name = {r["repo_full_name"]: r for r in all_repos}

    scored: list[tuple[str, float]] = []
    for name, rec in emb_map.items():
        if not rec["vector"] or name not in by_name:
            continue
        sim = cosine_similarity(q_vec, rec["vector"])
        scored.append((name, sim))
    scored.sort(key=lambda pair: pair[1], reverse=True)

    results: list[dict[str, Any]] = []
    for name, sim in scored[: max(1, min(top_k, 50))]:
        repo = by_name[name]
        summary = repo.get("ai_summary")
        meta = repo.get("user_meta") or {}
        results.append(
            {
                "repo_full_name": name,
                "owner": repo["owner"],
                "name": repo["name"],
                "description": repo.get("description"),
                "language": repo.get("language"),
                "stars": int(repo.get("stars") or 0),
                "category": meta.get("category"),
                "status": meta.get("status") or "unread",
                "ai_summary_zh": summary["ai_summary_zh"] if summary else None,
                "similarity": round(sim, 4),
            }
        )
    return results
