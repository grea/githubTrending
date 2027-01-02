import { useCallback, useEffect, useRef, useState } from "react";
import { BookmarkPlus, Loader2, Plus, Tags } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import {
  addCustomRepo,
  deleteCustomRepo,
  fetchBatchClassifyStatus,
  fetchCategories,
  fetchCustomRepos,
  refreshCustomRepo,
  semanticSearchRepos,
  startBatchClassify,
  updateRepoCategory,
} from "../api/client";
import { CategoryBadge } from "../components/CategoryBadge";
import { CategoryChips } from "../components/CategoryChips";
import { CustomRepoCard } from "../components/CustomRepoCard";
import type {
  BatchClassifyStatusResponse,
  CategoryDefinition,
  CustomRepoItem,
  GroupByOption,
  SimilarRepoItem,
  UserStatus,
} from "../types";
import { groupRepos } from "../utils/grouping";

export function CustomRepos() {
  const [searchParams, setSearchParams] = useSearchParams();

  const paramLanguage = searchParams.get("language") || "all";
  const paramStatus = searchParams.get("status") || "all";
  const paramCategory = searchParams.get("category") || "all";
  const paramStarRange = searchParams.get("star_range") || "all";
  const paramSort = searchParams.get("sort") || "added_at";
  const paramGroupBy = (searchParams.get("group_by") || "none") as GroupByOption;
  const paramSemantic = searchParams.get("semantic") === "true";
  const paramQ = searchParams.get("q") || "";

  const [queryInput, setQueryInput] = useState(paramQ);
  const [languages, setLanguages] = useState<string[]>([]);
  const [categories, setCategories] = useState<CategoryDefinition[]>([]);
  const [categoryCounts, setCategoryCounts] = useState<Record<string, number>>(
    {}
  );
  const [items, setItems] = useState<CustomRepoItem[]>([]);
  const [semanticResults, setSemanticResults] = useState<SimilarRepoItem[]>([]);
  const [semanticLoading, setSemanticLoading] = useState(false);
  const [semanticError, setSemanticError] = useState<string | null>(null);
  const [classifyStatus, setClassifyStatus] =
    useState<BatchClassifyStatusResponse | null>(null);
  const [classifyError, setClassifyError] = useState<string | null>(null);
  const classifyPollRef = useRef<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [repoInput, setRepoInput] = useState("");
  const [initialStatus, setInitialStatus] = useState<UserStatus>("unread");
  const [adding, setAdding] = useState(false);
  const [addError, setAddError] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<{
    ok: boolean;
    message: string;
    addedRepo?: { owner: string; name: string; fullName: string };
  } | null>(null);
  const [refreshingRepo, setRefreshingRepo] = useState<string | null>(null);

  const [pendingDelete, setPendingDelete] = useState<CustomRepoItem | null>(
    null
  );
  const [deleting, setDeleting] = useState(false);

  const repoInputRef = useRef<HTMLInputElement | null>(null);
  const deleteDialogRef = useRef<HTMLDialogElement | null>(null);

  useEffect(() => {
    setQueryInput(paramQ);
  }, [paramQ]);

  const updateParams = useCallback(
    (patch: Record<string, string | null>) => {
      const next = new URLSearchParams(searchParams);
      for (const [key, val] of Object.entries(patch)) {
        if (!val || val === "all") {
          next.delete(key);
        } else {
          next.set(key, val);
        }
      }
      setSearchParams(next, { replace: true });
    },
    [searchParams, setSearchParams]
  );

  useEffect(() => {
    if (queryInput === paramQ) return;
    const timer = window.setTimeout(() => {
      updateParams({ q: queryInput.trim() || null });
    }, 200);
    return () => window.clearTimeout(timer);
  }, [queryInput, paramQ, updateParams]);

  const loadCustomRepos = useCallback(
    async (signal?: AbortSignal, silent = false) => {
      if (!silent) {
        setLoading(true);
      }
      setError(null);
      try {
        const res = await fetchCustomRepos(
          {
            language: paramLanguage,
            status: paramStatus,
            category: paramCategory,
            star_range: paramStarRange,
            sort: paramSort,
            q: paramSemantic ? undefined : paramQ,
          },
          signal
        );
        setItems(res.items);
        setLanguages(res.languages);
        setCategoryCounts(res.category_counts || {});
      } catch (err) {
        if (signal?.aborted) return;
        setError(err instanceof Error ? err.message : "加载手动收藏列表失败");
      } finally {
        if (!signal?.aborted && !silent) {
          setLoading(false);
        }
      }
    },
    [
      paramLanguage,
      paramStatus,
      paramCategory,
      paramStarRange,
      paramSort,
      paramSemantic,
      paramQ,
    ]
  );

  const loadCustomReposRef = useRef(loadCustomRepos);
  useEffect(() => {
    loadCustomReposRef.current = loadCustomRepos;
  }, [loadCustomRepos]);

  useEffect(() => {
    const controller = new AbortController();
    void fetchCategories(controller.signal)
      .then((list) => setCategories(list))
      .catch(() => setCategories([]));
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!paramSemantic || !paramQ.trim()) {
      setSemanticResults([]);
      setSemanticError(null);
      return;
    }
    const controller = new AbortController();
    setSemanticLoading(true);
    setSemanticError(null);
    void semanticSearchRepos(paramQ, "custom", 20, controller.signal)
      .then((res) => setSemanticResults(res.items))
      .catch((err) => {
        if (controller.signal.aborted) return;
        setSemanticError(err instanceof Error ? err.message : "语义搜索失败");
      })
      .finally(() => {
        if (!controller.signal.aborted) setSemanticLoading(false);
      });
    return () => controller.abort();
  }, [paramSemantic, paramQ]);

  const stopClassifyPolling = useCallback(() => {
    if (classifyPollRef.current !== null) {
      window.clearInterval(classifyPollRef.current);
      classifyPollRef.current = null;
    }
  }, []);

  const startClassifyPolling = useCallback(() => {
    if (classifyPollRef.current !== null) return;
    classifyPollRef.current = window.setInterval(() => {
      void (async () => {
        try {
          const st = await fetchBatchClassifyStatus();
          setClassifyStatus(st);
          if (st.state !== "running") {
            stopClassifyPolling();
            void loadCustomReposRef.current(undefined, true);
          }
        } catch {
          stopClassifyPolling();
        }
      })();
    }, 1500);
  }, [stopClassifyPolling]);

  useEffect(() => {
    const controller = new AbortController();
    void fetchBatchClassifyStatus(controller.signal)
      .then((st) => {
        if (st.state === "running") {
          setClassifyStatus(st);
          startClassifyPolling();
        }
      })
      .catch(() => {});
    return () => {
      controller.abort();
      stopClassifyPolling();
    };
  }, [startClassifyPolling, stopClassifyPolling]);

  async function handleBatchClassify() {
    setClassifyError(null);
    try {
      const st = await startBatchClassify({ scope: "all" });
      setClassifyStatus(st);
      if (st.state === "running") {
        startClassifyPolling();
      } else {
        void loadCustomRepos();
      }
    } catch (err) {
      setClassifyError(
        err instanceof Error ? err.message : "触发自动分类失败"
      );
    }
  }

  async function handleCategoryChange(
    item: CustomRepoItem,
    nextCategory: string
  ) {
    setClassifyError(null);
    try {
      const saved = await updateRepoCategory(item.owner, item.name, nextCategory);
      setItems((prev) =>
        prev.map((it) =>
          it.repo_full_name === item.repo_full_name
            ? {
                ...it,
                category: saved.category ?? nextCategory,
                category_source: saved.category_source ?? "manual",
                category_score: saved.category_score ?? null,
              }
            : it
        )
      );
      void loadCustomRepos(undefined, true);
    } catch {
      setClassifyError("修改项目分类失败");
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    void loadCustomRepos(controller.signal);
    return () => controller.abort();
  }, [loadCustomRepos]);

  // Open/close native <dialog> when pendingDelete changes
  useEffect(() => {
    const dialog = deleteDialogRef.current;
    if (!dialog) return;

    if (pendingDelete && !dialog.open) {
      if (typeof dialog.showModal === "function") {
        dialog.showModal();
      } else {
        dialog.setAttribute("open", "");
      }
    } else if (!pendingDelete && dialog.open) {
      if (typeof dialog.close === "function") {
        dialog.close();
      } else {
        dialog.removeAttribute("open");
      }
    }
  }, [pendingDelete]);

  // Light-dismiss fallback for browsers without native dialog closedby support
  useEffect(() => {
    const dialog = deleteDialogRef.current;
    if (!dialog) return;
    if ("closedBy" in HTMLDialogElement.prototype) return;

    const isOutside = (e: PointerEvent) => {
      const r = dialog.getBoundingClientRect();
      return (
        e.clientX < r.left ||
        e.clientX > r.right ||
        e.clientY < r.top ||
        e.clientY > r.bottom
      );
    };

    let pressedOutside = false;
    const onPointerDown = (e: PointerEvent) => {
      pressedOutside = isOutside(e);
    };
    const onPointerUp = (e: PointerEvent) => {
      if (pressedOutside && isOutside(e) && dialog.open) {
        dialog.close("");
      }
    };

    dialog.addEventListener("pointerdown", onPointerDown);
    dialog.addEventListener("pointerup", onPointerUp);
    return () => {
      dialog.removeEventListener("pointerdown", onPointerDown);
      dialog.removeEventListener("pointerup", onPointerUp);
    };
  }, []);

  async function handleAddSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const trimmed = repoInput.trim();
    if (!trimmed) {
      setAddError("请输入 GitHub 仓库链接或 owner/repo。");
      repoInputRef.current?.focus();
      return;
    }

    setAdding(true);
    setAddError(null);
    setActionNotice(null);
    try {
      const res = await addCustomRepo({
        repo_input: trimmed,
        status: initialStatus,
      });
      setRepoInput("");
      setActionNotice({
        ok: true,
        message: res.message,
        addedRepo: {
          owner: res.item.owner,
          name: res.item.name,
          fullName: res.item.repo_full_name,
        },
      });
      await loadCustomRepos();
    } catch (err) {
      setAddError(
        err instanceof Error ? err.message : "添加项目失败，请检查仓库地址"
      );
      repoInputRef.current?.focus();
    } finally {
      setAdding(false);
    }
  }

  async function handleRefresh(item: CustomRepoItem) {
    setRefreshingRepo(item.repo_full_name);
    setActionNotice(null);
    try {
      const updated = await refreshCustomRepo(item.owner, item.name);
      setItems((prev) =>
        prev.map((it) =>
          it.repo_full_name === updated.repo_full_name ? updated : it
        )
      );
      setActionNotice({
        ok: true,
        message: `已刷新 ${updated.repo_full_name} 的最新 GitHub 数据`,
      });
    } catch (err) {
      setActionNotice({
        ok: false,
        message: err instanceof Error ? err.message : "刷新仓库信息失败",
      });
    } finally {
      setRefreshingRepo(null);
    }
  }

  async function confirmRemove(item: CustomRepoItem) {
    setDeleting(true);
    setActionNotice(null);
    try {
      await deleteCustomRepo(item.owner, item.name);
      setActionNotice({
        ok: true,
        message: `已将 ${item.repo_full_name} 从手动收藏移除`,
      });
      await loadCustomRepos();
    } catch (err) {
      setActionNotice({
        ok: false,
        message: err instanceof Error ? err.message : "移除项目失败",
      });
    } finally {
      setDeleting(false);
    }
  }

  function handleDialogClose() {
    const dialog = deleteDialogRef.current;
    const result = dialog?.returnValue || "";
    if (dialog) {
      dialog.returnValue = "";
    }
    const target = pendingDelete;
    setPendingDelete(null);

    if (result === "confirm" && target) {
      void confirmRemove(target);
    }
  }

  function handleResetFilters() {
    setQueryInput("");
    setSearchParams(new URLSearchParams(), { replace: true });
  }

  const returnSearch = searchParams.toString()
    ? `?${searchParams.toString()}`
    : "";
  const isClassifyRunning = classifyStatus?.state === "running";
  const hasFilters =
    paramLanguage !== "all" ||
    paramStatus !== "all" ||
    paramCategory !== "all" ||
    paramStarRange !== "all" ||
    Boolean(paramQ);
  const groupedItems = groupRepos(
    items,
    paramGroupBy,
    categories,
    (it) => it.stars
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">
            手动收藏项目
          </h1>
          <p className="mt-0.5 text-sm text-slate-500">
            收集不在 Trending 榜单中的 GitHub 项目，支持 AI 速览、标签与个人笔记
            {!loading ? ` · 共 ${items.length} 个项目` : ""}
          </p>
        </div>

        <button
          type="button"
          onClick={() => void handleBatchClassify()}
          disabled={isClassifyRunning}
          className="inline-flex items-center gap-1.5 rounded-lg border border-fuchsia-300 bg-fuchsia-50 px-3.5 py-2 text-sm font-medium text-fuchsia-800 shadow-sm transition hover:bg-fuchsia-100 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {isClassifyRunning ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              自动分类中 ({classifyStatus?.completed}/{classifyStatus?.total})
            </>
          ) : (
            <>
              <Tags className="h-4 w-4" aria-hidden="true" />
              自动分类全部
            </>
          )}
        </button>
      </div>

      {classifyError && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-sm text-rose-800"
        >
          {classifyError}
        </div>
      )}

      {classifyStatus && classifyStatus.state !== "idle" && (
        <div
          role="status"
          aria-live="polite"
          className="rounded-xl border border-fuchsia-200 bg-fuchsia-50/60 px-4 py-3 text-sm text-fuchsia-950"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-medium">
              {classifyStatus.message || "自动分类任务状态更新"}
              {classifyStatus.already_running ? "（已有任务在运行中）" : ""}
            </span>
            {classifyStatus.total > 0 && (
              <span className="text-xs tabular-nums text-fuchsia-800">
                进度 {classifyStatus.completed}/{classifyStatus.total} · 语义{" "}
                {classifyStatus.classified_embedding} · LLM{" "}
                {classifyStatus.classified_llm} · 规则{" "}
                {classifyStatus.classified_rule}
              </span>
            )}
          </div>
          {classifyStatus.total > 0 && classifyStatus.state === "running" && (
            <progress
              className="mt-2 h-2 w-full overflow-hidden rounded"
              value={classifyStatus.completed}
              max={classifyStatus.total}
            />
          )}
        </div>
      )}

      {/* 手动添加表单 */}
      <section
        aria-labelledby="add-custom-repo-heading"
        className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5"
      >
        <div className="flex items-center gap-2">
          <BookmarkPlus
            className="h-4 w-4 text-violet-600"
            aria-hidden="true"
          />
          <h2
            id="add-custom-repo-heading"
            className="text-sm font-semibold text-slate-900"
          >
            添加 GitHub 项目
          </h2>
        </div>

        <form
          onSubmit={(e) => void handleAddSubmit(e)}
          aria-labelledby="add-custom-repo-heading"
          noValidate
          className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-[1fr_auto_auto]"
        >
          <div className="flex flex-col gap-1">
            <label
              htmlFor="custom-repo-input"
              className="text-xs font-medium text-slate-600"
            >
              仓库链接或 owner/repo <span aria-hidden="true">*</span>
            </label>
            <input
              ref={repoInputRef}
              id="custom-repo-input"
              name="repo_input"
              type="text"
              required
              value={repoInput}
              onChange={(e) => {
                setRepoInput(e.target.value);
                if (addError) setAddError(null);
              }}
              placeholder="例如：https://github.com/facebook/react 或 facebook/react"
              autoCorrect="off"
              autoCapitalize="none"
              spellCheck={false}
              enterKeyHint="done"
              aria-invalid={addError ? "true" : undefined}
              aria-describedby={
                addError
                  ? "custom-repo-error custom-repo-help"
                  : "custom-repo-help"
              }
              className={`rounded-lg border px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 ${
                addError
                  ? "border-rose-400 bg-rose-50/40"
                  : "border-slate-300 bg-white"
              }`}
            />
            <span id="custom-repo-help" className="text-xs text-slate-500">
              将自动从 GitHub 获取简介、Star、语言、Topics 与默认分支，保存在本地数据库。
            </span>
          </div>

          <div className="flex flex-col gap-1">
            <label
              htmlFor="custom-repo-status"
              className="text-xs font-medium text-slate-600"
            >
              初始状态
            </label>
            <select
              id="custom-repo-status"
              name="status"
              value={initialStatus}
              onChange={(e) => setInitialStatus(e.target.value as UserStatus)}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-sm text-slate-900"
            >
              <option value="unread">未读</option>
              <option value="to_try">待试用</option>
              <option value="read">已阅</option>
              <option value="archived">已归档</option>
            </select>
          </div>

          <div className="flex items-start sm:pt-5">
            <button
              type="submit"
              disabled={adding}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-violet-600 px-4 py-2 text-sm font-medium text-white shadow-sm transition hover:bg-violet-700 disabled:cursor-not-allowed disabled:opacity-60 sm:w-auto"
            >
              {adding ? (
                <>
                  <Loader2
                    className="h-4 w-4 animate-spin"
                    aria-hidden="true"
                  />
                  添加中...
                </>
              ) : (
                <>
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  添加项目
                </>
              )}
            </button>
          </div>
        </form>

        {addError && (
          <div
            id="custom-repo-error"
            role="alert"
            className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2 text-sm text-rose-800"
          >
            {addError}
          </div>
        )}
      </section>

      {actionNotice && (
        <div
          role="status"
          aria-live="polite"
          className={`flex flex-wrap items-center justify-between gap-2 rounded-lg border px-4 py-2.5 text-sm ${
            actionNotice.ok
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-amber-200 bg-amber-50 text-amber-900"
          }`}
        >
          <span>{actionNotice.message}</span>
          {actionNotice.addedRepo && (
            <Link
              to={`/repos/${encodeURIComponent(actionNotice.addedRepo.owner)}/${encodeURIComponent(actionNotice.addedRepo.name)}`}
              state={{ from: "/custom", fromSearch: returnSearch }}
              className="font-medium text-emerald-900 underline hover:text-emerald-700"
            >
              查看详情 →
            </Link>
          )}
        </div>
      )}

      {/* 筛选与搜索栏 */}
      <div
        role="search"
        className="block rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            updateParams({ q: queryInput.trim() || null });
          }}
          className="grid grid-cols-1 gap-3 sm:grid-cols-3"
        >
          <div className="flex flex-col gap-1">
            <label
              htmlFor="custom-filter-language"
              className="text-xs font-medium text-slate-600"
            >
              编程语言
            </label>
            <select
              id="custom-filter-language"
              name="language"
              value={paramLanguage}
              onChange={(e) => updateParams({ language: e.target.value })}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900"
            >
              <option value="all">全部语言</option>
              {languages.map((lang) => (
                <option key={lang} value={lang}>
                  {lang}
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-col gap-1">
            <label
              htmlFor="custom-filter-status"
              className="text-xs font-medium text-slate-600"
            >
              个人状态
            </label>
            <select
              id="custom-filter-status"
              name="status"
              value={paramStatus}
              onChange={(e) => updateParams({ status: e.target.value })}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900"
            >
              <option value="all">全部状态</option>
              <option value="unread">未读</option>
              <option value="read">已阅</option>
              <option value="to_try">待试用</option>
              <option value="archived">已归档</option>
            </select>
          </div>

          <div className="flex flex-col gap-1">
            <label
              htmlFor="custom-filter-query"
              className="text-xs font-medium text-slate-600"
            >
              关键词搜索
            </label>
            <input
              id="custom-filter-query"
              name="q"
              type="search"
              value={queryInput}
              onChange={(e) => setQueryInput(e.target.value)}
              placeholder="仓库名、简介、标签或中文摘要"
              autoCorrect="off"
              autoCapitalize="none"
              spellCheck={false}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-900 placeholder:text-slate-400"
            />
          </div>
        </form>

        <div className="mt-3 flex flex-wrap items-center gap-3 border-t border-slate-100 pt-3 text-xs">
          <div className="flex items-center gap-1.5">
            <label htmlFor="custom-filter-sort" className="text-slate-500">
              排序
            </label>
            <select
              id="custom-filter-sort"
              value={paramSort}
              onChange={(e) =>
                updateParams({
                  sort: e.target.value === "added_at" ? null : e.target.value,
                })
              }
              className="rounded-md border border-slate-200 bg-white px-2 py-1 text-xs text-slate-800"
            >
              <option value="added_at">最近收藏</option>
              <option value="stars">Star 最多</option>
              <option value="last_pushed_at">最近活跃</option>
              <option value="forks">Fork 最多</option>
              <option value="relevance">与我相关</option>
            </select>
          </div>

          <div className="flex items-center gap-1.5">
            <label htmlFor="custom-filter-star-range" className="text-slate-500">
              Star 量级
            </label>
            <select
              id="custom-filter-star-range"
              value={paramStarRange}
              onChange={(e) => updateParams({ star_range: e.target.value })}
              className="rounded-md border border-slate-200 bg-white px-2 py-1 text-xs text-slate-800"
            >
              <option value="all">全部</option>
              <option value="under_1k">&lt; 1k</option>
              <option value="1k_10k">1k – 10k</option>
              <option value="10k_50k">10k – 50k</option>
              <option value="50k_plus">50k+</option>
            </select>
          </div>

          <div className="flex items-center gap-1.5">
            <label htmlFor="custom-filter-group-by" className="text-slate-500">
              分组视图
            </label>
            <select
              id="custom-filter-group-by"
              value={paramGroupBy}
              onChange={(e) =>
                updateParams({
                  group_by: e.target.value === "none" ? null : e.target.value,
                })
              }
              className="rounded-md border border-slate-200 bg-white px-2 py-1 text-xs text-slate-800"
            >
              <option value="none">不分组（平铺）</option>
              <option value="category">按功能分类</option>
              <option value="status">按评估状态</option>
              <option value="language">按编程语言</option>
              <option value="star_bucket">按 Star 量级</option>
            </select>
          </div>

          <label className="inline-flex cursor-pointer items-center gap-1.5 font-medium text-fuchsia-700">
            <input
              type="checkbox"
              checked={paramSemantic}
              onChange={(e) =>
                updateParams({
                  semantic: e.target.checked ? "true" : null,
                })
              }
              className="h-3.5 w-3.5 rounded border-slate-300"
            />
            <span>语义搜索 (bge-m3)</span>
          </label>
        </div>
      </div>

      {categories.length > 0 && (
        <CategoryChips
          categories={categories}
          counts={categoryCounts}
          activeCategory={paramCategory}
          onSelect={(cat) => updateParams({ category: cat })}
        />
      )}

      {paramSemantic && paramQ.trim() && (
        <section className="rounded-xl border border-fuchsia-200 bg-white p-4 shadow-sm">
          <h2 className="text-sm font-semibold text-fuchsia-900">
            语义搜索结果（手动收藏库）：{paramQ}
          </h2>
          {semanticLoading && (
            <p className="mt-2 text-xs text-slate-500">正在通过 bge-m3 检索...</p>
          )}
          {semanticError && (
            <p className="mt-2 text-xs text-rose-700">{semanticError}</p>
          )}
          {!semanticLoading && !semanticError && semanticResults.length === 0 && (
            <p className="mt-2 text-xs text-slate-500">
              未找到匹配的语义向量结果，请先点击「自动分类全部」建立项目向量。
            </p>
          )}
          {!semanticLoading && !semanticError && semanticResults.length > 0 && (
            <ul className="mt-2 divide-y divide-slate-100">
              {semanticResults.map((hit) => (
                <li
                  key={hit.repo_full_name}
                  className="flex flex-wrap items-start justify-between gap-2 py-2"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Link
                        to={`/repos/${encodeURIComponent(hit.owner)}/${encodeURIComponent(hit.name)}`}
                        state={{ from: "/custom", fromSearch: returnSearch }}
                        className="text-sm font-semibold text-slate-900 hover:text-blue-700 hover:underline"
                      >
                        {hit.repo_full_name}
                      </Link>
                      <CategoryBadge
                        category={hit.category}
                        categories={categories}
                      />
                    </div>
                    <p className="mt-0.5 line-clamp-1 text-xs text-slate-600">
                      {hit.ai_summary_zh || hit.description || "暂无简介"}
                    </p>
                  </div>
                  <span className="rounded-full bg-fuchsia-50 px-2 py-0.5 text-xs font-medium tabular-nums text-fuchsia-700">
                    匹配 {Math.round(hit.similarity * 100)}%
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {error && (
        <div
          role="alert"
          className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
        >
          {error}
        </div>
      )}

      {loading && (
        <div
          className="space-y-3"
          aria-busy="true"
          aria-label="正在加载手动收藏列表"
        >
          {[1, 2].map((n) => (
            <div
              key={n}
              className="h-28 animate-pulse rounded-xl border border-slate-200 bg-white p-4"
            />
          ))}
        </div>
      )}

      {!loading && !error && items.length === 0 && (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white px-6 py-12 text-center">
          {hasFilters ? (
            <>
              <p className="text-sm text-slate-600">
                当前筛选条件下没有匹配的手动收藏项目。
              </p>
              <button
                type="button"
                onClick={handleResetFilters}
                className="mt-3 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                重置筛选
              </button>
            </>
          ) : (
            <>
              <p className="text-base font-medium text-slate-900">
                还没有手动收藏的项目
              </p>
              <p className="mt-1.5 text-sm text-slate-500">
                在上方输入任意 GitHub 仓库链接或 <code>owner/repo</code> 即可加入收藏，之后可以生成 AI 速览并记录笔记。
              </p>
            </>
          )}
        </div>
      )}

      {!loading && !error && items.length > 0 && paramGroupBy === "none" && (
        <div className="space-y-3">
          {items.map((item) => (
            <CustomRepoCard
              key={item.repo_full_name}
              item={item}
              returnSearch={returnSearch}
              refreshing={refreshingRepo === item.repo_full_name}
              categories={categories}
              onRefresh={(target) => void handleRefresh(target)}
              onRequestRemove={(target) => setPendingDelete(target)}
              onCategoryChange={(it, next) =>
                void handleCategoryChange(it, next)
              }
            />
          ))}
        </div>
      )}

      {!loading && !error && items.length > 0 && paramGroupBy !== "none" && (
        <div className="space-y-4">
          {groupedItems.map((group) => (
            <details
              key={group.key}
              open
              className="rounded-xl border border-slate-200 bg-slate-100/60 p-3"
            >
              <summary className="cursor-pointer select-none px-1 py-0.5 text-sm font-semibold text-slate-800">
                <span>{group.label}</span>
                <span className="ml-2 rounded-full bg-white px-2 py-0.5 text-xs font-medium tabular-nums text-slate-600 ring-1 ring-inset ring-slate-200">
                  {group.items.length}
                </span>
              </summary>
              <div className="mt-3 space-y-3">
                {group.items.map((item) => (
                  <CustomRepoCard
                    key={item.repo_full_name}
                    item={item}
                    returnSearch={returnSearch}
                    refreshing={refreshingRepo === item.repo_full_name}
                    categories={categories}
                    onRefresh={(target) => void handleRefresh(target)}
                    onRequestRemove={(target) => setPendingDelete(target)}
                    onCategoryChange={(it, next) =>
                      void handleCategoryChange(it, next)
                    }
                  />
                ))}
              </div>
            </details>
          ))}
        </div>
      )}

      {/* 原生模态确认对话框：移除手动收藏项目 */}
      <dialog
        ref={deleteDialogRef}
        aria-labelledby="remove-custom-repo-title"
        onClose={handleDialogClose}
        {...({ closedby: "any" } as Record<string, string>)}
        className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-6 text-slate-900 shadow-xl"
      >
        <h2
          id="remove-custom-repo-title"
          className="text-base font-semibold text-slate-900"
        >
          确认移除该项目？
        </h2>
        <p className="mt-2 text-sm leading-relaxed text-slate-600">
          将从「手动收藏」列表中移除{" "}
          <span className="font-mono font-medium text-slate-900">
            {pendingDelete?.repo_full_name}
          </span>
          。你之前保存的个人笔记、标签和 AI 速览缓存仍会保留在本地数据库中。
        </p>
        <form
          method="dialog"
          className="mt-5 flex items-center justify-end gap-2"
        >
          <button
            type="submit"
            value="cancel"
            autoFocus
            disabled={deleting}
            className="rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            取消
          </button>
          <button
            type="submit"
            value="confirm"
            disabled={deleting}
            className="rounded-lg bg-rose-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-rose-700 disabled:opacity-60"
          >
            确认移除
          </button>
        </form>
      </dialog>
    </div>
  );
}
