import { useCallback, useEffect, useRef, useState } from "react";
import { Loader2, RefreshCw, Sparkles, Tags } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import {
  fetchBatchClassifyStatus,
  fetchBatchSummarizeStatus,
  fetchCategories,
  fetchDates,
  fetchLanguages,
  fetchTrending,
  semanticSearchRepos,
  startBatchClassify,
  startBatchSummarize,
  syncTrendingData,
  updateRepoCategory,
} from "../api/client";
import { CategoryBadge } from "../components/CategoryBadge";
import { CategoryChips } from "../components/CategoryChips";
import { RepoCard } from "../components/RepoCard";
import type {
  BatchClassifyStatusResponse,
  BatchSummarizeStatusResponse,
  CategoryDefinition,
  GroupByOption,
  SimilarRepoItem,
  TrendingRepoItem,
} from "../types";
import { groupRepos } from "../utils/grouping";

export function TrendingList() {
  const [searchParams, setSearchParams] = useSearchParams();

  const paramDate = searchParams.get("date") || "";
  const paramLanguage = searchParams.get("language") || "all";
  const paramStatus = searchParams.get("status") || "all";
  const paramCategory = searchParams.get("category") || "all";
  const paramStarRange = searchParams.get("star_range") || "all";
  const paramSort = searchParams.get("sort") || "rank";
  const paramGroupBy = (searchParams.get("group_by") || "none") as GroupByOption;
  const paramSemantic = searchParams.get("semantic") === "true";
  const paramOnlyNew = searchParams.get("only_new") === "true";
  const paramQ = searchParams.get("q") || "";

  const [queryInput, setQueryInput] = useState(paramQ);
  const [dates, setDates] = useState<string[]>([]);
  const [languages, setLanguages] = useState<string[]>([]);
  const [categories, setCategories] = useState<CategoryDefinition[]>([]);
  const [categoryCounts, setCategoryCounts] = useState<Record<string, number>>(
    {}
  );
  const [items, setItems] = useState<TrendingRepoItem[]>([]);
  const [semanticResults, setSemanticResults] = useState<SimilarRepoItem[]>([]);
  const [semanticLoading, setSemanticLoading] = useState(false);
  const [semanticError, setSemanticError] = useState<string | null>(null);
  const [activeDate, setActiveDate] = useState<string | null>(null);
  const [dbReady, setDbReady] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [syncing, setSyncing] = useState(false);
  const [syncNotice, setSyncNotice] = useState<{
    ok: boolean;
    message: string;
  } | null>(null);

  const [batchStatus, setBatchStatus] =
    useState<BatchSummarizeStatusResponse | null>(null);
  const [batchError, setBatchError] = useState<string | null>(null);
  const pollTimerRef = useRef<number | null>(null);

  const [classifyStatus, setClassifyStatus] =
    useState<BatchClassifyStatusResponse | null>(null);
  const [classifyError, setClassifyError] = useState<string | null>(null);
  const classifyPollRef = useRef<number | null>(null);

  useEffect(() => {
    setQueryInput(paramQ);
  }, [paramQ]);

  const updateParams = useCallback(
    (patch: Record<string, string | null>) => {
      const next = new URLSearchParams(searchParams);
      for (const [key, val] of Object.entries(patch)) {
        if (!val || val === "all" || val === "false") {
          next.delete(key);
        } else {
          next.set(key, val);
        }
      }
      setSearchParams(next, { replace: true });
    },
    [searchParams, setSearchParams]
  );

  // Debounce search input updates into URL params.
  useEffect(() => {
    if (queryInput === paramQ) return;
    const timer = window.setTimeout(() => {
      updateParams({ q: queryInput.trim() || null });
    }, 200);
    return () => window.clearTimeout(timer);
  }, [queryInput, paramQ, updateParams]);

  const loadMetadata = useCallback(async (signal?: AbortSignal) => {
    const [dateList, langList, catList] = await Promise.all([
      fetchDates(signal),
      fetchLanguages(signal),
      fetchCategories(signal).catch(() => [] as CategoryDefinition[]),
    ]);
    setDates(dateList);
    setLanguages(langList);
    setCategories(catList);
  }, []);

  const loadTrendingList = useCallback(
    async (signal?: AbortSignal, silent = false) => {
      if (!silent) {
        setLoading(true);
      }
      setError(null);
      try {
        const res = await fetchTrending(
          {
            date: paramDate || undefined,
            language: paramLanguage,
            status: paramStatus,
            category: paramCategory,
            star_range: paramStarRange,
            sort: paramSort,
            only_new: paramOnlyNew,
            q: paramSemantic ? undefined : paramQ,
          },
          signal
        );
        setItems(res.items);
        setCategoryCounts(res.category_counts || {});
        setActiveDate(res.date);
        setDbReady(res.db_ready);
      } catch (err) {
        if (signal?.aborted) return;
        setError(err instanceof Error ? err.message : "加载榜单失败");
      } finally {
        if (!signal?.aborted && !silent) {
          setLoading(false);
        }
      }
    },
    [
      paramDate,
      paramLanguage,
      paramStatus,
      paramCategory,
      paramStarRange,
      paramSort,
      paramOnlyNew,
      paramSemantic,
      paramQ,
    ]
  );

  const loadTrendingListRef = useRef(loadTrendingList);
  useEffect(() => {
    loadTrendingListRef.current = loadTrendingList;
  }, [loadTrendingList]);

  useEffect(() => {
    if (!paramSemantic || !paramQ.trim()) {
      setSemanticResults([]);
      setSemanticError(null);
      return;
    }
    const controller = new AbortController();
    setSemanticLoading(true);
    setSemanticError(null);
    void semanticSearchRepos(paramQ, "trending", 20, controller.signal)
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

  useEffect(() => {
    const controller = new AbortController();
    void loadMetadata(controller.signal).catch(() => {
      // Errors surface in the main list fetch
    });
    return () => controller.abort();
  }, [loadMetadata]);

  useEffect(() => {
    const controller = new AbortController();
    void loadTrendingList(controller.signal);
    return () => controller.abort();
  }, [loadTrendingList]);

  const stopPolling = useCallback(() => {
    if (pollTimerRef.current !== null) {
      window.clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  const startPolling = useCallback(() => {
    if (pollTimerRef.current !== null) return;
    pollTimerRef.current = window.setInterval(() => {
      void (async () => {
        try {
          const st = await fetchBatchSummarizeStatus();
          setBatchStatus(st);
          if (st.state !== "running") {
            stopPolling();
            void loadTrendingListRef.current(undefined, true);
          }
        } catch {
          stopPolling();
        }
      })();
    }, 1500);
  }, [stopPolling]);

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
            void loadTrendingListRef.current(undefined, true);
          }
        } catch {
          stopClassifyPolling();
        }
      })();
    }, 1500);
  }, [stopClassifyPolling]);

  useEffect(() => {
    const controller = new AbortController();
    void fetchBatchSummarizeStatus(controller.signal)
      .then((st) => {
        if (st.state === "running") {
          setBatchStatus(st);
          startPolling();
        }
      })
      .catch(() => {
        // Ignore initial status poll errors
      });
    void fetchBatchClassifyStatus(controller.signal)
      .then((st) => {
        if (st.state === "running") {
          setClassifyStatus(st);
          startClassifyPolling();
        }
      })
      .catch(() => {
        // Ignore initial classify poll errors
      });
    return () => {
      controller.abort();
      stopPolling();
      stopClassifyPolling();
    };
  }, [startPolling, stopPolling, startClassifyPolling, stopClassifyPolling]);

  async function handleBatchClassify() {
    setClassifyError(null);
    try {
      const st = await startBatchClassify({ scope: "all" });
      setClassifyStatus(st);
      if (st.state === "running") {
        startClassifyPolling();
      } else {
        void loadTrendingList();
      }
    } catch (err) {
      setClassifyError(
        err instanceof Error ? err.message : "触发自动分类失败"
      );
    }
  }

  async function handleCategoryChange(
    item: TrendingRepoItem,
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
      void loadTrendingList(undefined, true);
    } catch {
      setClassifyError("修改项目分类失败");
    }
  }

  async function handleSync() {
    setSyncing(true);
    setSyncNotice(null);
    try {
      const res = await syncTrendingData();
      setSyncNotice({ ok: res.success, message: res.message });
      if (res.success) {
        await Promise.all([loadMetadata(), loadTrendingList()]);
      }
    } catch (err) {
      setSyncNotice({
        ok: false,
        message: err instanceof Error ? err.message : "同步失败",
      });
    } finally {
      setSyncing(false);
    }
  }

  async function handleBatchSummarize() {
    setBatchError(null);
    try {
      const st = await startBatchSummarize({
        date: paramDate || activeDate || undefined,
        only_new: true,
      });
      setBatchStatus(st);
      if (st.state === "running") {
        startPolling();
      } else {
        void loadTrendingList();
      }
    } catch (err) {
      setBatchError(
        err instanceof Error ? err.message : "触发批量生成摘要失败"
      );
    }
  }

  function handleResetFilters() {
    setQueryInput("");
    setSearchParams(new URLSearchParams(), { replace: true });
  }

  const returnSearch = searchParams.toString()
    ? `?${searchParams.toString()}`
    : "";
  const isBatchRunning = batchStatus?.state === "running";
  const isClassifyRunning = classifyStatus?.state === "running";
  const hasFilters =
    paramLanguage !== "all" ||
    paramStatus !== "all" ||
    paramCategory !== "all" ||
    paramStarRange !== "all" ||
    paramOnlyNew ||
    Boolean(paramQ);
  const groupedItems = groupRepos(
    items,
    paramGroupBy,
    categories,
    (it) => it.stars_total
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">
            每日 GitHub Trending 榜单
          </h1>
          <p className="mt-0.5 text-sm text-slate-500">
            {activeDate ? `当前快照日期：${activeDate}` : "等待同步快照数据"}
            {dbReady && !loading ? ` · 共 ${items.length} 个项目` : ""}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void handleBatchClassify()}
            disabled={isClassifyRunning || !dbReady}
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

          <button
            type="button"
            onClick={() => void handleBatchSummarize()}
            disabled={isBatchRunning || !dbReady || !activeDate}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-sm font-medium text-white shadow-sm transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {isBatchRunning ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                批量生成中 ({batchStatus?.completed}/{batchStatus?.total})
              </>
            ) : (
              <>
                <Sparkles className="h-4 w-4" aria-hidden="true" />
                批量生成今日摘要
              </>
            )}
          </button>

          <button
            type="button"
            onClick={() => void handleSync()}
            disabled={syncing}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 shadow-sm transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <RefreshCw
              className={`h-4 w-4 ${syncing ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            {syncing ? "同步中..." : "同步最新数据"}
          </button>
        </div>
      </div>

      {syncNotice && (
        <div
          role="status"
          aria-live="polite"
          className={`rounded-lg border px-4 py-2.5 text-sm ${
            syncNotice.ok
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-amber-200 bg-amber-50 text-amber-900"
          }`}
        >
          {syncNotice.message}
        </div>
      )}

      {batchError && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-sm text-rose-800"
        >
          {batchError}
        </div>
      )}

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

      {batchStatus && batchStatus.state !== "idle" && (
        <div
          role="status"
          aria-live="polite"
          className="rounded-xl border border-indigo-200 bg-indigo-50/60 px-4 py-3 text-sm text-indigo-950"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-medium">
              {batchStatus.message || "批量摘要任务状态更新"}
              {batchStatus.already_running ? "（已有任务在运行中）" : ""}
            </span>
            {batchStatus.total > 0 && (
              <span className="text-xs tabular-nums text-indigo-800">
                进度 {batchStatus.completed}/{batchStatus.total} · 成功{" "}
                {batchStatus.succeeded} · 失败 {batchStatus.failed}
              </span>
            )}
          </div>
          {batchStatus.total > 0 && (
            <progress
              className="mt-2 h-2 w-full overflow-hidden rounded"
              value={batchStatus.completed}
              max={batchStatus.total}
            />
          )}
          {batchStatus.current_repo && (
            <p className="mt-1 text-xs text-indigo-700">
              正在处理：{batchStatus.current_repo}
            </p>
          )}
        </div>
      )}

      <div
        role="search"
        className="block rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            updateParams({ q: queryInput.trim() || null });
          }}
          className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5"
        >
          <div className="flex flex-col gap-1">
            <label
              htmlFor="filter-date"
              className="text-xs font-medium text-slate-600"
            >
              榜单日期
            </label>
            <select
              id="filter-date"
              name="date"
              value={paramDate || activeDate || ""}
              onChange={(e) => updateParams({ date: e.target.value || null })}
              disabled={dates.length === 0}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900"
            >
              {dates.length === 0 ? (
                <option value="">暂无日期</option>
              ) : (
                dates.map((d) => (
                  <option key={d} value={d}>
                    {d}
                  </option>
                ))
              )}
            </select>
          </div>

          <div className="flex flex-col gap-1">
            <label
              htmlFor="filter-language"
              className="text-xs font-medium text-slate-600"
            >
              编程语言
            </label>
            <select
              id="filter-language"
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
              htmlFor="filter-status"
              className="text-xs font-medium text-slate-600"
            >
              个人状态
            </label>
            <select
              id="filter-status"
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
              htmlFor="filter-query"
              className="text-xs font-medium text-slate-600"
            >
              关键词搜索
            </label>
            <input
              id="filter-query"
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

          <div className="flex items-end pb-1.5">
            <label
              htmlFor="filter-only-new"
              className="inline-flex cursor-pointer items-center gap-2 text-sm font-medium text-slate-700"
            >
              <input
                id="filter-only-new"
                type="checkbox"
                checked={paramOnlyNew}
                onChange={(e) =>
                  updateParams({
                    only_new: e.target.checked ? "true" : null,
                  })
                }
                className="h-4 w-4 rounded border-slate-300"
              />
              <span>仅看今日新上榜</span>
            </label>
          </div>
        </form>

        <div className="mt-3 flex flex-wrap items-center gap-3 border-t border-slate-100 pt-3 text-xs">
          <div className="flex items-center gap-1.5">
            <label htmlFor="filter-sort" className="text-slate-500">
              排序
            </label>
            <select
              id="filter-sort"
              value={paramSort}
              onChange={(e) =>
                updateParams({
                  sort: e.target.value === "rank" ? null : e.target.value,
                })
              }
              className="rounded-md border border-slate-200 bg-white px-2 py-1 text-xs text-slate-800"
            >
              <option value="rank">榜单排名</option>
              <option value="relevance">与我相关</option>
              <option value="stars_today">今日新增 Star</option>
              <option value="stars_total">总 Star</option>
            </select>
          </div>

          <div className="flex items-center gap-1.5">
            <label htmlFor="filter-star-range" className="text-slate-500">
              Star 量级
            </label>
            <select
              id="filter-star-range"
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
            <label htmlFor="filter-group-by" className="text-slate-500">
              分组视图
            </label>
            <select
              id="filter-group-by"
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

      {dbReady && categories.length > 0 && (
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
            语义搜索结果（跨全部历史榜单）：{paramQ}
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
                        state={{ fromSearch: returnSearch }}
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
        <div className="space-y-3" aria-busy="true" aria-label="正在加载榜单">
          {[1, 2, 3].map((n) => (
            <div
              key={n}
              className="h-28 animate-pulse rounded-xl border border-slate-200 bg-white p-4"
            />
          ))}
        </div>
      )}

      {!loading && !error && !dbReady && (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white px-6 py-12 text-center">
          <p className="text-base font-medium text-slate-900">
            尚未检测到本地主数据库 <code>data/trending.db</code>
          </p>
          <p className="mt-2 text-sm text-slate-500">
            请先运行 <code>python -m scraper.main</code> 或点击右上角「同步最新数据」拉取云端抓取结果。
          </p>
        </div>
      )}

      {!loading && !error && dbReady && items.length === 0 && (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white px-6 py-12 text-center">
          <p className="text-sm text-slate-600">当前筛选条件下没有匹配的仓库。</p>
          {hasFilters && (
            <button
              type="button"
              onClick={handleResetFilters}
              className="mt-3 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              重置筛选
            </button>
          )}
        </div>
      )}

      {!loading && !error && items.length > 0 && paramGroupBy === "none" && (
        <div className="space-y-3">
          {items.map((item) => (
            <RepoCard
              key={item.repo_full_name}
              item={item}
              returnSearch={returnSearch}
              categories={categories}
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
                  <RepoCard
                    key={item.repo_full_name}
                    item={item}
                    returnSearch={returnSearch}
                    categories={categories}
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
    </div>
  );
}
