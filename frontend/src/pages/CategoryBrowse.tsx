import { useCallback, useEffect, useRef, useState } from "react";
import { LayoutGrid, Loader2, Tags } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import {
  fetchAllRepos,
  fetchBatchClassifyStatus,
  fetchCategories,
  startBatchClassify,
  updateRepoCategory,
} from "../api/client";
import { CatalogRepoCard } from "../components/CatalogRepoCard";
import { CATEGORY_STYLE_MAP } from "../components/CategoryBadge";
import type {
  BatchClassifyStatusResponse,
  CatalogRepoItem,
  CategoryDefinition,
  RepoSource,
} from "../types";

export function CategoryBrowse() {
  const [searchParams, setSearchParams] = useSearchParams();

  const rawParamCategory = searchParams.get("category");
  const paramSource = (searchParams.get("source") || "all") as RepoSource;
  const paramLanguage = searchParams.get("language") || "all";
  const paramStatus = searchParams.get("status") || "all";
  const paramStarRange = searchParams.get("star_range") || "all";
  const paramSort = searchParams.get("sort") || "stars";
  const paramQ = searchParams.get("q") || "";

  const [queryInput, setQueryInput] = useState(paramQ);
  const [categories, setCategories] = useState<CategoryDefinition[]>([]);
  const [categoriesLoaded, setCategoriesLoaded] = useState(false);
  const [languages, setLanguages] = useState<string[]>([]);
  const [categoryCounts, setCategoryCounts] = useState<Record<string, number>>(
    {}
  );
  const [items, setItems] = useState<CatalogRepoItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [classifyStatus, setClassifyStatus] =
    useState<BatchClassifyStatusResponse | null>(null);
  const [classifyError, setClassifyError] = useState<string | null>(null);
  const classifyPollRef = useRef<number | null>(null);
  const autoSelectedCategoryRef = useRef<string | null>(null);

  useEffect(() => {
    setQueryInput(paramQ);
  }, [paramQ]);

  const updateParams = useCallback(
    (patch: Record<string, string | null>) => {
      const next = new URLSearchParams(searchParams);
      for (const [key, val] of Object.entries(patch)) {
        if (!val || (key !== "category" && val === "all")) {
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

  useEffect(() => {
    const controller = new AbortController();
    void fetchCategories(controller.signal)
      .then((list) => setCategories(list))
      .catch(() => setCategories([]))
      .finally(() => {
        if (!controller.signal.aborted) {
          setCategoriesLoaded(true);
        }
      });
    return () => controller.abort();
  }, []);

  const loadRepos = useCallback(
    async (signal?: AbortSignal, silent = false) => {
      if (!categoriesLoaded) return;
      if (!silent) {
        setLoading(true);
      }
      setError(null);
      try {
        const res = await fetchAllRepos(
          {
            category: rawParamCategory || undefined,
            source: paramSource,
            language: paramLanguage,
            status: paramStatus,
            star_range: paramStarRange,
            sort: paramSort,
            q: paramQ,
          },
          signal
        );

        const counts = res.category_counts || {};
        setLanguages(res.languages);
        setCategoryCounts(counts);

        if (!rawParamCategory) {
          const firstNonEmpty = categories.find(
            (cat) => (counts[cat.key] || 0) > 0
          )?.key;
          const chosen =
            firstNonEmpty ||
            ((counts.unclassified || 0) > 0 ? "unclassified" : "all");

          const filtered =
            chosen === "all"
              ? res.items
              : chosen === "unclassified"
                ? res.items.filter((it) => !it.category)
                : res.items.filter((it) => it.category === chosen);

          setItems(filtered);
          autoSelectedCategoryRef.current = chosen;
          updateParams({ category: chosen });
        } else {
          setItems(res.items);
        }
      } catch (err) {
        if (signal?.aborted) return;
        setError(err instanceof Error ? err.message : "加载分类项目失败");
      } finally {
        if (!signal?.aborted && !silent) {
          setLoading(false);
        }
      }
    },
    [
      categoriesLoaded,
      categories,
      rawParamCategory,
      paramSource,
      paramLanguage,
      paramStatus,
      paramStarRange,
      paramSort,
      paramQ,
      updateParams,
    ]
  );

  const loadReposRef = useRef(loadRepos);
  useEffect(() => {
    loadReposRef.current = loadRepos;
  }, [loadRepos]);

  useEffect(() => {
    if (!categoriesLoaded) return;
    const isAutoSync =
      rawParamCategory !== null &&
      autoSelectedCategoryRef.current === rawParamCategory;
    if (isAutoSync) {
      autoSelectedCategoryRef.current = null;
    }
    const controller = new AbortController();
    void loadRepos(controller.signal, isAutoSync);
    return () => controller.abort();
  }, [categoriesLoaded, rawParamCategory, loadRepos]);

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
            void loadReposRef.current(undefined, true);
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
        void loadRepos(undefined, true);
      }
    } catch (err) {
      setClassifyError(
        err instanceof Error ? err.message : "触发自动分类失败"
      );
    }
  }

  async function handleCategoryChange(
    item: CatalogRepoItem,
    nextCategory: string
  ) {
    setClassifyError(null);
    try {
      const saved = await updateRepoCategory(item.owner, item.name, nextCategory);
      setItems((prev) => {
        const updated = prev.map((it) =>
          it.repo_full_name === item.repo_full_name
            ? {
                ...it,
                category: saved.category ?? nextCategory,
                category_source: saved.category_source ?? "manual",
                category_score: saved.category_score ?? null,
              }
            : it
        );
        if (
          activeCategory &&
          activeCategory !== "all" &&
          activeCategory !== nextCategory
        ) {
          return updated.filter(
            (it) => it.repo_full_name !== item.repo_full_name
          );
        }
        return updated;
      });
      void loadRepos(undefined, true);
    } catch {
      setClassifyError("修改项目分类失败");
    }
  }

  function handleResetFilters() {
    setQueryInput("");
    const next = new URLSearchParams();
    if (rawParamCategory) {
      next.set("category", rawParamCategory);
    }
    setSearchParams(next, { replace: true });
  }

  const activeCategory = rawParamCategory || "all";
  const totalAllCount = Object.values(categoryCounts).reduce(
    (sum, n) => sum + n,
    0
  );
  const unclassifiedCount = categoryCounts.unclassified || 0;
  const activeCatDef = categories.find((c) => c.key === activeCategory);
  const isClassifyRunning = classifyStatus?.state === "running";
  const hasSecondaryFilters =
    paramSource !== "all" ||
    paramLanguage !== "all" ||
    paramStatus !== "all" ||
    paramStarRange !== "all" ||
    Boolean(paramQ);
  const returnSearch = searchParams.toString()
    ? `?${searchParams.toString()}`
    : "";

  const activeSectionTitle =
    activeCategory === "all"
      ? "全部项目"
      : activeCategory === "unclassified"
        ? "未分类项目"
        : activeCatDef?.label || activeCategory;
  const activeSectionDesc =
    activeCategory === "all"
      ? "汇总全部历史 Trending 榜单与手动收藏项目"
      : activeCategory === "unclassified"
        ? "尚未归类的项目，可点击右上角「自动分类全部」或直接在卡片上指定分类"
        : activeCatDef?.description || "";

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">
            全部分类浏览
          </h1>
          <p className="mt-0.5 text-sm text-slate-500">
            按功能分类跨日期浏览全部历史 Trending 与手动收藏项目
            {!loading ? ` · 当前范围共 ${totalAllCount} 个项目` : ""}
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

      {/* 全部分类标签列：始终展示全部预定义分类 */}
      <section
        aria-label="全部分类标签"
        className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
      >
        <div className="mb-3 flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-700">
            <LayoutGrid className="h-3.5 w-3.5 text-indigo-600" aria-hidden="true" />
            <span>选择分类查看对应项目</span>
          </div>
          <span className="text-xs text-slate-400">
            共 {categories.length} 个分类
          </span>
        </div>

        <nav
          aria-label="项目分类切换"
          className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4"
        >
          {categories.map((cat) => {
            const count = categoryCounts[cat.key] || 0;
            const active = activeCategory === cat.key;
            const badgeTint =
              CATEGORY_STYLE_MAP[cat.key] || CATEGORY_STYLE_MAP.other;
            return (
              <button
                key={cat.key}
                type="button"
                aria-pressed={active}
                title={cat.description}
                onClick={() => updateParams({ category: cat.key })}
                className={`flex flex-col items-start gap-1 rounded-lg border px-3 py-2.5 text-left transition ${
                  active
                    ? "border-indigo-600 bg-indigo-600 text-white shadow-sm"
                    : count > 0
                      ? "border-slate-200 bg-white text-slate-800 hover:border-indigo-300 hover:bg-indigo-50/40"
                      : "border-slate-200/80 bg-slate-50/60 text-slate-500 hover:border-slate-300 hover:bg-slate-50"
                }`}
              >
                <div className="flex w-full items-center justify-between gap-2">
                  <span className="truncate text-xs font-semibold">
                    {cat.label}
                  </span>
                  <span
                    className={`shrink-0 rounded-full px-1.5 py-0.5 text-[11px] font-medium tabular-nums ${
                      active
                        ? "bg-white/20 text-white"
                        : count > 0
                          ? `ring-1 ring-inset ${badgeTint}`
                          : "bg-slate-200/70 text-slate-500"
                    }`}
                  >
                    {count}
                  </span>
                </div>
                <span
                  className={`line-clamp-1 text-[11px] ${
                    active ? "text-indigo-100" : "text-slate-400"
                  }`}
                >
                  {cat.description}
                </span>
              </button>
            );
          })}

          {(unclassifiedCount > 0 || activeCategory === "unclassified") && (
            <button
              type="button"
              aria-pressed={activeCategory === "unclassified"}
              onClick={() => updateParams({ category: "unclassified" })}
              className={`flex flex-col items-start gap-1 rounded-lg border px-3 py-2.5 text-left transition ${
                activeCategory === "unclassified"
                  ? "border-amber-600 bg-amber-600 text-white shadow-sm"
                  : "border-dashed border-amber-300 bg-amber-50/60 text-amber-900 hover:bg-amber-50"
              }`}
            >
              <div className="flex w-full items-center justify-between gap-2">
                <span className="truncate text-xs font-semibold">未分类</span>
                <span
                  className={`shrink-0 rounded-full px-1.5 py-0.5 text-[11px] font-medium tabular-nums ${
                    activeCategory === "unclassified"
                      ? "bg-white/20 text-white"
                      : "bg-amber-100 text-amber-800"
                  }`}
                >
                  {unclassifiedCount}
                </span>
              </div>
              <span
                className={`line-clamp-1 text-[11px] ${
                  activeCategory === "unclassified"
                    ? "text-amber-100"
                    : "text-amber-700/80"
                }`}
              >
                等待自动分类或手动指定
              </span>
            </button>
          )}

          <button
            type="button"
            aria-pressed={activeCategory === "all"}
            onClick={() => updateParams({ category: "all" })}
            className={`flex flex-col items-start gap-1 rounded-lg border px-3 py-2.5 text-left transition ${
              activeCategory === "all"
                ? "border-slate-900 bg-slate-900 text-white shadow-sm"
                : "border-slate-200 bg-white text-slate-700 hover:border-slate-300 hover:bg-slate-50"
            }`}
          >
            <div className="flex w-full items-center justify-between gap-2">
              <span className="truncate text-xs font-semibold">全部分类</span>
              <span
                className={`shrink-0 rounded-full px-1.5 py-0.5 text-[11px] font-medium tabular-nums ${
                  activeCategory === "all"
                    ? "bg-white/20 text-white"
                    : "bg-slate-100 text-slate-600"
                }`}
              >
                {totalAllCount}
              </span>
            </div>
            <span
              className={`line-clamp-1 text-[11px] ${
                activeCategory === "all" ? "text-slate-300" : "text-slate-400"
              }`}
            >
              查看全部类别的所有项目
            </span>
          </button>
        </nav>
      </section>

      {/* 筛选与排序栏 */}
      <div
        role="search"
        className="block rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            updateParams({ q: queryInput.trim() || null });
          }}
          className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4"
        >
          <div className="flex flex-col gap-1">
            <label
              htmlFor="cat-filter-source"
              className="text-xs font-medium text-slate-600"
            >
              项目来源
            </label>
            <select
              id="cat-filter-source"
              name="source"
              value={paramSource}
              onChange={(e) => updateParams({ source: e.target.value })}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900"
            >
              <option value="all">全部来源（榜单 + 收藏）</option>
              <option value="trending">仅历史 Trending 榜单</option>
              <option value="custom">仅手动收藏</option>
            </select>
          </div>

          <div className="flex flex-col gap-1">
            <label
              htmlFor="cat-filter-language"
              className="text-xs font-medium text-slate-600"
            >
              编程语言
            </label>
            <select
              id="cat-filter-language"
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
              htmlFor="cat-filter-status"
              className="text-xs font-medium text-slate-600"
            >
              个人状态
            </label>
            <select
              id="cat-filter-status"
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
              htmlFor="cat-filter-query"
              className="text-xs font-medium text-slate-600"
            >
              关键词搜索
            </label>
            <input
              id="cat-filter-query"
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
            <label htmlFor="cat-filter-sort" className="text-slate-500">
              排序
            </label>
            <select
              id="cat-filter-sort"
              value={paramSort}
              onChange={(e) =>
                updateParams({
                  sort: e.target.value === "stars" ? null : e.target.value,
                })
              }
              className="rounded-md border border-slate-200 bg-white px-2 py-1 text-xs text-slate-800"
            >
              <option value="stars">Star 最多</option>
              <option value="recent">最近上榜 / 收藏</option>
              <option value="last_pushed_at">最近活跃</option>
              <option value="relevance">与我相关</option>
            </select>
          </div>

          <div className="flex items-center gap-1.5">
            <label htmlFor="cat-filter-star-range" className="text-slate-500">
              Star 量级
            </label>
            <select
              id="cat-filter-star-range"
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

          {hasSecondaryFilters && (
            <button
              type="button"
              onClick={handleResetFilters}
              className="ml-auto text-xs font-medium text-blue-700 hover:underline"
            >
              重置筛选条件
            </button>
          )}
        </div>
      </div>

      {/* 当前分类标题栏 */}
      <div className="flex flex-wrap items-baseline justify-between gap-2 px-1">
        <div className="flex flex-wrap items-baseline gap-2">
          <h2 className="text-base font-semibold text-slate-900">
            {activeSectionTitle}
          </h2>
          {activeSectionDesc && (
            <span className="text-xs text-slate-500">{activeSectionDesc}</span>
          )}
        </div>
        {!loading && (
          <span className="text-xs tabular-nums text-slate-500">
            共 {items.length} 个项目
          </span>
        )}
      </div>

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
          aria-label="正在加载分类项目列表"
        >
          {[1, 2, 3].map((n) => (
            <div
              key={n}
              className="h-28 animate-pulse rounded-xl border border-slate-200 bg-white p-4"
            />
          ))}
        </div>
      )}

      {!loading && !error && items.length === 0 && (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white px-6 py-12 text-center">
          <p className="text-sm text-slate-600">
            {hasSecondaryFilters
              ? "当前筛选条件下该分类没有匹配的项目。"
              : `「${activeSectionTitle}」下暂时还没有项目。`}
          </p>
          <div className="mt-3 flex flex-wrap items-center justify-center gap-2">
            {hasSecondaryFilters && (
              <button
                type="button"
                onClick={handleResetFilters}
                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                重置筛选
              </button>
            )}
            {activeCategory !== "all" && totalAllCount > 0 && (
              <button
                type="button"
                onClick={() => updateParams({ category: "all" })}
                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                查看全部分类
              </button>
            )}
          </div>
        </div>
      )}

      {!loading && !error && items.length > 0 && (
        <div className="space-y-3">
          {items.map((item) => (
            <CatalogRepoCard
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
    </div>
  );
}
