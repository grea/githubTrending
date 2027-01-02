"""README fetching, local OpenAI-compatible AI summarization, and batch queue manager."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable
from zoneinfo import ZoneInfo

import httpx
import openai

from backend import db as backend_db

logger = logging.getLogger(__name__)

DEFAULT_LLM_TIMEOUT = 90.0
DEFAULT_README_MAX_CHARS = 5000
DEFAULT_TIMEZONE = "Asia/Shanghai"

_SYSTEM_PROMPT = """你是一位资深的开源技术分析师。请阅读提供的 GitHub 仓库信息与 README 摘要，仅输出一个合法的 JSON 对象，不要附加任何解释或 Markdown 代码块。

JSON 字段规范如下：
{
  "ai_summary_zh": "2~3 句简洁中文，清晰说明项目的核心定位与解决的问题",
  "ai_features": ["核心特性或适用场景 1", "核心特性或适用场景 2", "核心特性或适用场景 3"],
  "ai_tech_stack": "主要技术栈与部署/使用方式简述"
}

要求：
1. 全部使用简体中文。
2. ai_features 保持 3~5 条简短要点，每条不超过 40 字。
3. 信息不足时基于给定元信息客观描述，不要臆造不存在的功能。"""

_THINK_PAIR_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)
_TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")
_BULLET_PREFIX_RE = re.compile(r"^(?:[-*•]+|\d+[.)、])\s*")


class AISummarizerConfigError(RuntimeError):
    """Raised when required local LLM configuration is missing."""


class AISummarizerServiceError(RuntimeError):
    """Raised when the local LLM service fails or returns unusable output."""


def _now_iso() -> str:
    tz_name = os.getenv("TZ") or DEFAULT_TIMEZONE
    return datetime.now(ZoneInfo(tz_name)).isoformat(timespec="seconds")


def _clean_readme_text(text: str, max_chars: int) -> str | None:
    cleaned = text.replace("\x00", "").strip()
    if not cleaned:
        return None
    if max_chars > 0 and len(cleaned) > max_chars:
        return cleaned[:max_chars].rstrip()
    return cleaned


async def fetch_repo_readme(
    repo_full_name: str,
    default_branch: str = "main",
    github_token: str | None = None,
    http_client: httpx.AsyncClient | None = None,
    max_chars: int = DEFAULT_README_MAX_CHARS,
    timeout: float = 15.0,
) -> str | None:
    """Fetch repository README using Raw CDN first, falling back to GitHub REST API on 404."""
    branch = (default_branch or "main").strip() or "main"
    token_raw = github_token if github_token is not None else os.getenv("GITHUB_TOKEN")
    token = token_raw.strip() if token_raw and token_raw.strip() else None

    raw_urls = (
        f"https://raw.githubusercontent.com/{repo_full_name}/{branch}/README.md",
        f"https://raw.githubusercontent.com/{repo_full_name}/{branch}/readme.md",
    )
    raw_headers = {"User-Agent": "github-trending-tracker/1.0"}
    api_url = f"https://api.github.com/repos/{repo_full_name}/readme"
    api_headers = {
        "Accept": "application/vnd.github.raw+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "github-trending-tracker/1.0",
    }
    if token:
        api_headers["Authorization"] = f"Bearer {token}"

    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=timeout, follow_redirects=True)
    try:
        all_404 = True
        for url in raw_urls:
            try:
                resp = await client.get(url, headers=raw_headers, follow_redirects=True)
            except httpx.TransportError as exc:
                logger.warning("Transport error fetching %s: %s", url, exc)
                all_404 = False
                continue

            if resp.status_code == 200:
                cleaned = _clean_readme_text(resp.text, max_chars=max_chars)
                if cleaned:
                    return cleaned
                all_404 = False
                break
            if resp.status_code != 404:
                all_404 = False
                logger.warning("Unexpected HTTP %s fetching %s", resp.status_code, url)

        if all_404:
            try:
                resp = await client.get(
                    api_url, headers=api_headers, follow_redirects=True
                )
            except httpx.TransportError as exc:
                logger.warning("Transport error fetching %s: %s", api_url, exc)
                return None

            if resp.status_code == 200:
                return _clean_readme_text(resp.text, max_chars=max_chars)
            logger.warning(
                "GitHub API README fallback returned HTTP %s for %s",
                resp.status_code,
                repo_full_name,
            )
        return None
    finally:
        if owns_client:
            await client.aclose()


def _strip_reasoning_and_fences(raw_text: str) -> str:
    text = _THINK_PAIR_RE.sub("", raw_text)
    if "</think>" in text.lower():
        parts = re.split(r"</think>", text, flags=re.IGNORECASE)
        if parts and parts[-1].strip():
            text = parts[-1]
    elif "<think>" in text.lower():
        head = re.split(r"<think>", text, maxsplit=1, flags=re.IGNORECASE)[0]
        if head.strip():
            text = head

    text = text.strip()
    if text.startswith("```"):
        text = _CODE_FENCE_RE.sub("", text).strip()
    return text


def _normalize_features(raw_features: Any) -> list[str]:
    if isinstance(raw_features, list):
        items = [
            _BULLET_PREFIX_RE.sub("", str(item).strip()).strip()
            for item in raw_features
        ]
        return [item for item in items if item][:5]
    if isinstance(raw_features, str):
        lines = [
            _BULLET_PREFIX_RE.sub("", line.strip()).strip()
            for line in raw_features.splitlines()
        ]
        return [line for line in lines if line][:5]
    return []


def _normalize_tech_stack(raw_stack: Any) -> str | None:
    if isinstance(raw_stack, list):
        parts = [str(x).strip() for x in raw_stack if str(x).strip()]
        return ", ".join(parts) or None
    if isinstance(raw_stack, str):
        return raw_stack.strip() or None
    return None


def parse_llm_summary_output(raw_text: str) -> dict[str, Any]:
    """Parse structured JSON summary from LLM output with plain-text fallback."""
    if not raw_text or not raw_text.strip():
        raise AISummarizerServiceError("本地大模型返回了空内容")

    cleaned = _strip_reasoning_and_fences(raw_text)
    if not cleaned:
        raise AISummarizerServiceError("本地大模型返回了空内容（仅包含推理标签）")

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if 0 <= start < end:
        candidate = cleaned[start : end + 1]
        parsed: Any = None
        for attempt_text in (candidate, _TRAILING_COMMA_RE.sub(r"\1", candidate)):
            try:
                parsed = json.loads(attempt_text)
                break
            except json.JSONDecodeError:
                continue

        if isinstance(parsed, dict):
            summary_raw = parsed.get("ai_summary_zh") or parsed.get("summary")
            if isinstance(summary_raw, str) and summary_raw.strip():
                return {
                    "ai_summary_zh": summary_raw.strip(),
                    "ai_features": _normalize_features(
                        parsed.get("ai_features") or parsed.get("features")
                    ),
                    "ai_tech_stack": _normalize_tech_stack(
                        parsed.get("ai_tech_stack") or parsed.get("tech_stack")
                    ),
                }

    # Plain-text fallback when a small local model fails to produce valid JSON.
    fallback = re.sub(r"```[a-zA-Z]*", "", cleaned)
    fallback = re.sub(r"\n{3,}", "\n\n", fallback).strip()
    if len(fallback) > 600:
        fallback = fallback[:600].rstrip()
    if not fallback:
        raise AISummarizerServiceError("本地大模型输出无法解析为有效摘要")
    return {
        "ai_summary_zh": fallback,
        "ai_features": [],
        "ai_tech_stack": None,
    }


def _build_user_prompt(repo: dict[str, Any], readme_text: str | None) -> str:
    topics = repo.get("topics") or []
    topics_str = ", ".join(str(t) for t in topics) if topics else "无"
    readme_section = (
        readme_text
        if readme_text
        else "（未能获取 README，请基于上述项目元信息合理归纳）"
    )
    return (
        f"仓库名称: {repo['repo_full_name']}\n"
        f"主要语言: {repo.get('language') or '未知'}\n"
        f"官方简介: {repo.get('description') or '无'}\n"
        f"Topics: {topics_str}\n\n"
        f"README 内容（已截断）:\n{readme_section}"
    )


CompletionFn = Callable[[list[dict[str, str]], str], Awaitable[str]]


class AISummarizer:
    """Summarize GitHub repositories using a local OpenAI-compatible LLM endpoint."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
        github_token: str | None = None,
        http_client: httpx.AsyncClient | None = None,
        completion_fn: CompletionFn | None = None,
    ) -> None:
        self._base_url = base_url
        self._api_key = api_key
        self._model = model
        self._timeout = timeout
        self._github_token = github_token
        self._http_client = http_client
        self._completion_fn = completion_fn

    def validate_config(self) -> tuple[str, str, str, float]:
        """Validate and return (base_url, api_key, model, timeout)."""
        raw_base = (
            self._base_url
            if self._base_url is not None
            else os.getenv("LLM_BASE_URL", "")
        )
        raw_model = (
            self._model if self._model is not None else os.getenv("LLM_MODEL", "")
        )
        raw_key = (
            self._api_key
            if self._api_key is not None
            else os.getenv("LLM_API_KEY", "local")
        )

        base_url = raw_base.strip()
        model = raw_model.strip()
        api_key = raw_key.strip() or "local"

        if self._timeout is not None:
            timeout = float(self._timeout)
        else:
            raw_timeout = os.getenv("LLM_TIMEOUT", str(DEFAULT_LLM_TIMEOUT)).strip()
            try:
                timeout = float(raw_timeout)
            except ValueError:
                timeout = DEFAULT_LLM_TIMEOUT

        if not base_url or not model:
            raise AISummarizerConfigError(
                "尚未配置本地大模型参数，请在 .env 中设置 LLM_BASE_URL 与 LLM_MODEL（可选 LLM_API_KEY、LLM_TIMEOUT）。"
            )
        return base_url, api_key, model, timeout

    async def _call_openai_chat(
        self,
        messages: list[dict[str, str]],
        model: str,
        base_url: str,
        api_key: str,
        timeout: float,
    ) -> str:
        # Deliberately omit response_format for broader Ollama/vLLM/LM Studio compatibility.
        async with openai.AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout,
            max_retries=1,
        ) as client:
            resp = await client.chat.completions.create(
                model=model,
                messages=messages,  # type: ignore[arg-type]
                temperature=0.2,
            )
        if not resp.choices or resp.choices[0].message is None:
            raise AISummarizerServiceError("本地大模型未返回有效 choices")
        return resp.choices[0].message.content or ""

    async def summarize_repo(
        self,
        repo: dict[str, Any],
        notes_db_path: Path | str | None = None,
    ) -> dict[str, Any]:
        """Fetch README, invoke local LLM, parse summary, and cache in user_notes.db."""
        base_url, api_key, model, timeout = self.validate_config()
        repo_full_name = repo["repo_full_name"]
        readme_text = await fetch_repo_readme(
            repo_full_name=repo_full_name,
            default_branch=repo.get("default_branch") or "main",
            github_token=self._github_token,
            http_client=self._http_client,
        )
        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": _build_user_prompt(repo, readme_text)},
        ]

        try:
            if self._completion_fn is not None:
                raw_output = await self._completion_fn(messages, model)
            else:
                raw_output = await self._call_openai_chat(
                    messages=messages,
                    model=model,
                    base_url=base_url,
                    api_key=api_key,
                    timeout=timeout,
                )
        except (AISummarizerConfigError, AISummarizerServiceError):
            raise
        except Exception as exc:
            raise AISummarizerServiceError(
                f"调用本地大模型服务失败（model={model}）: {exc}"
            ) from exc

        parsed = parse_llm_summary_output(raw_output)
        return backend_db.upsert_ai_summary(
            repo_full_name=repo_full_name,
            ai_summary_zh=parsed["ai_summary_zh"],
            ai_features=parsed["ai_features"],
            ai_tech_stack=parsed["ai_tech_stack"],
            model_name=model,
            notes_db_path=notes_db_path,
        )

    async def classify_repo(
        self,
        repo: dict[str, Any],
        ai_summary: dict[str, Any] | None = None,
        categories: list[dict[str, str]] | None = None,
    ) -> str | None:
        """Ask the configured LLM to pick the single best category key for a repo."""
        from backend.categories import CATEGORY_DEFINITIONS

        cat_list = categories or [
            {"key": c["key"], "label": c["label"], "description": c["description"]}
            for c in CATEGORY_DEFINITIONS
        ]
        valid_keys = {c["key"] for c in cat_list}
        options_text = "\n".join(
            f"- {c['key']}: {c['label']}（{c['description']}）" for c in cat_list
        )
        zh_summary = (ai_summary or {}).get("ai_summary_zh") or "无"
        features = (ai_summary or {}).get("ai_features") or []
        feat_str = "；".join(str(f) for f in features[:5]) if features else "无"
        topics = ", ".join(str(t) for t in (repo.get("topics") or [])) or "无"

        system_prompt = (
            "你是一个开源项目分类助手。请从给定候选分类中选出最贴切的一个分类 key。"
            '仅输出合法 JSON，格式为：{"category": "<key>"}，不要附加任何解释或 Markdown。'
        )
        user_prompt = (
            f"候选分类：\n{options_text}\n\n"
            f"仓库：{repo.get('repo_full_name')}\n"
            f"语言：{repo.get('language') or '未知'}\n"
            f"简介：{repo.get('description') or '无'}\n"
            f"Topics：{topics}\n"
            f"中文摘要：{zh_summary}\n"
            f"核心特性：{feat_str}\n"
        )
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        try:
            base_url, api_key, model, timeout = self.validate_config()
            if self._completion_fn is not None:
                raw_output = await self._completion_fn(messages, model)
            else:
                raw_output = await self._call_openai_chat(
                    messages=messages,
                    model=model,
                    base_url=base_url,
                    api_key=api_key,
                    timeout=timeout,
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM category review failed for %s: %s", repo.get("repo_full_name"), exc)
            return None

        cleaned = _strip_reasoning_and_fences(raw_output)
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if 0 <= start < end:
            candidate = cleaned[start : end + 1]
            for attempt_text in (candidate, _TRAILING_COMMA_RE.sub(r"\1", candidate)):
                try:
                    parsed = json.loads(attempt_text)
                    if isinstance(parsed, dict):
                        cat = str(parsed.get("category") or "").strip()
                        if cat in valid_keys:
                            return cat
                except json.JSONDecodeError:
                    continue
        # Fallback: word-boundary key match (check specific categories before "other")
        low = cleaned.lower()
        ordered_keys = [c["key"] for c in cat_list if c["key"] != "other"] + [
            c["key"] for c in cat_list if c["key"] == "other"
        ]
        for key in ordered_keys:
            if re.search(rf"(?<![a-z0-9_]){re.escape(key.lower())}(?![a-z0-9_])", low):
                return key
        return None


class BatchSummarizeManager:
    """In-memory single-task mutex queue for sequential local batch summarization."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None
        self._state: str = "idle"
        self._date: str | None = None
        self._total: int = 0
        self._completed: int = 0
        self._succeeded: int = 0
        self._failed: int = 0
        self._current_repo: str | None = None
        self._errors: list[dict[str, str]] = []
        self._started_at: str | None = None
        self._finished_at: str | None = None
        self._message: str | None = None

    def get_status(self, already_running: bool = False) -> dict[str, Any]:
        return {
            "state": self._state,
            "already_running": already_running,
            "date": self._date,
            "total": self._total,
            "completed": self._completed,
            "succeeded": self._succeeded,
            "failed": self._failed,
            "current_repo": self._current_repo,
            "errors": list(self._errors),
            "started_at": self._started_at,
            "finished_at": self._finished_at,
            "message": self._message,
        }

    async def start_batch(
        self,
        summarizer: AISummarizer,
        snapshot_date: str | None = None,
        only_new: bool = True,
        trending_db_path: Path | str | None = None,
        notes_db_path: Path | str | None = None,
    ) -> dict[str, Any]:
        async with self._lock:
            if self._state == "running" and self._task is not None and not self._task.done():
                return self.get_status(already_running=True)

            summarizer.validate_config()
            merged = backend_db.get_merged_trending_list(
                snapshot_date=snapshot_date,
                only_new=only_new,
                trending_db_path=trending_db_path,
                notes_db_path=notes_db_path,
            )
            target_date = merged.get("date")
            candidates = [
                item for item in merged.get("items", []) if not item["has_ai_summary"]
            ]

            self._date = target_date
            self._errors = []
            self._completed = 0
            self._succeeded = 0
            self._failed = 0
            self._current_repo = None
            now = _now_iso()

            if not candidates:
                self._state = "completed"
                self._total = 0
                self._started_at = now
                self._finished_at = now
                self._message = "当前筛选条件下没有待生成摘要的项目"
                return self.get_status(already_running=False)

            self._state = "running"
            self._total = len(candidates)
            self._started_at = now
            self._finished_at = None
            self._message = f"正在批量生成 {len(candidates)} 个项目的中文摘要"
            self._task = asyncio.create_task(
                self._worker(summarizer, candidates, notes_db_path)
            )
            return self.get_status(already_running=False)

    async def _worker(
        self,
        summarizer: AISummarizer,
        candidates: list[dict[str, Any]],
        notes_db_path: Path | str | None,
    ) -> None:
        for item in candidates:
            repo_full_name = item["repo_full_name"]
            self._current_repo = repo_full_name
            try:
                await summarizer.summarize_repo(item, notes_db_path=notes_db_path)
                self._succeeded += 1
            except Exception as exc:  # noqa: BLE001 - continue remaining repos in batch
                logger.warning("Batch summarize failed for %s: %s", repo_full_name, exc)
                self._failed += 1
                self._errors.append(
                    {"repo_full_name": repo_full_name, "error": str(exc)}
                )
            finally:
                self._completed += 1

        self._current_repo = None
        self._finished_at = _now_iso()
        if self._succeeded == 0 and self._failed > 0:
            self._state = "error"
            self._message = f"批量生成失败：共 {self._failed} 个项目出错"
        else:
            self._state = "completed"
            self._message = (
                f"批量生成完成：成功 {self._succeeded} 个，失败 {self._failed} 个"
            )
