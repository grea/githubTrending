import { useCallback, useEffect, useRef, useState } from "react";
import { Loader2, RefreshCw, Sparkles } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import {
  fetchBatchSummarizeStatus,
  fetchDates,
  fetchLanguages,
  fetchTrending,
  startBatchSummarize,
  syncTrendingData,
} from "../api/client";
import { RepoCard } from "../components/RepoCard";
import type {
  BatchSummarizeStatusResponse,
  TrendingRepoItem,
} from "../types";

export function TrendingList() {
  const [searchParams, setSearchParams] = useSearchParams();

  const paramDate = searchParams.get("date") || "";
  const paramLanguage = searchParams.get("language") || "all";
  const paramStatus = searchParams.get("status") || "all";
  const paramOnlyNew = searchParams.get("only_new") === "true";
  const paramQ = searchParams.get("q") || "";

  const [queryInput, setQueryInput] = useState(paramQ);
  const [dates, setDates] = useState<string[]>([]);
  const [languages, setLanguages] = useState<string[]>([]);
  const [items, setItems] = useState<TrendingRepoItem[]>([]);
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
    const [dateList, langList] = await Promise.all([
      fetchDates(signal),
      fetchLanguages(signal),
    ]);
    setDates(dateList);
    setLanguages(langList);
  }, []);

  const loadTrendingList = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const res = await fetchTrending(
          {
            date: paramDate || undefined,
            language: paramLanguage,
            status: paramStatus,
            only_new: paramOnlyNew,
            q: paramQ,
          },
          signal
        );
        setItems(res.items);
        setActiveDate(res.date);
        setDbReady(res.db_ready);
      } catch (err) {
        if (signal?.aborted) return;
        setError(err instanceof Error ? err.message : "加载榜单失败");
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [paramDate, paramLanguage, paramStatus, paramOnlyNew, paramQ]
  );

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
            void loadTrendingList();
          }
        } catch {
          stopPolling();
        }
      })();
    }, 1500);
  }, [loadTrendingList, stopPolling]);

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
    return () => {
      controller.abort();
      stopPolling();
    };
  }, [startPolling, stopPolling]);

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
  const hasFilters =
    paramLanguage !== "all" ||
    paramStatus !== "all" ||
    paramOnlyNew ||
    Boolean(paramQ);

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

      <search className="block rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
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
      </search>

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

      {!loading && !error && items.length > 0 && (
        <div className="space-y-3">
          {items.map((item) => (
            <RepoCard
              key={item.repo_full_name}
              item={item}
              returnSearch={returnSearch}
            />
          ))}
        </div>
      )}
    </div>
  );
}
