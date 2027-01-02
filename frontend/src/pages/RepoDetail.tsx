import { useCallback, useEffect, useState } from "react";
import {
  ArrowLeft,
  Bookmark,
  ExternalLink,
  Loader2,
  RefreshCw,
} from "lucide-react";
import { Link, useLocation, useParams } from "react-router-dom";
import {
  fetchCategories,
  fetchRepoDetail,
  fetchSimilarRepos,
  refreshCustomRepo,
  summarizeRepo,
  updateRepoNote,
} from "../api/client";
import { AISummaryCard } from "../components/AISummaryCard";
import { ReadmePreview } from "../components/ReadmePreview";
import { RepoMetaCard } from "../components/RepoMetaCard";
import { SimilarReposCard } from "../components/SimilarReposCard";
import { StatusBadge } from "../components/StatusBadge";
import { TrendChart } from "../components/TrendChart";
import { UserNotePanel } from "../components/UserNotePanel";
import type {
  CategoryDefinition,
  RepoDetailResponse,
  SimilarRepoItem,
  UpdateUserNoteRequest,
} from "../types";

export function RepoDetail() {
  const { owner = "", repo = "" } = useParams<{
    owner: string;
    repo: string;
  }>();
  const location = useLocation();
  const navState = location.state as {
    from?: string;
    fromSearch?: string;
  } | null;
  const fromPath = navState?.from;
  const fromSearch = navState?.fromSearch || "";

  const [detail, setDetail] = useState<RepoDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [summarizing, setSummarizing] = useState(false);
  const [summaryError, setSummaryError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState<string | null>(null);
  const [categories, setCategories] = useState<CategoryDefinition[]>([]);
  const [similarRepos, setSimilarRepos] = useState<SimilarRepoItem[]>([]);
  const [similarLoading, setSimilarLoading] = useState(false);

  const loadDetail = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const data = await fetchRepoDetail(owner, repo, signal);
        setDetail(data);
      } catch (err) {
        if (signal?.aborted) return;
        setError(err instanceof Error ? err.message : "加载项目详情失败");
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [owner, repo]
  );

  useEffect(() => {
    const controller = new AbortController();
    setSummaryError(null);
    void loadDetail(controller.signal);
    void fetchCategories(controller.signal)
      .then((list) => setCategories(list))
      .catch(() => setCategories([]));
    setSimilarLoading(true);
    void fetchSimilarRepos(owner, repo, 5, controller.signal)
      .then((list) => setSimilarRepos(list))
      .catch(() => setSimilarRepos([]))
      .finally(() => {
        if (!controller.signal.aborted) setSimilarLoading(false);
      });
    return () => controller.abort();
  }, [loadDetail, owner, repo]);

  async function handleGenerateSummary() {
    setSummarizing(true);
    setSummaryError(null);
    try {
      const summary = await summarizeRepo(owner, repo);
      setDetail((prev) => (prev ? { ...prev, ai_summary: summary } : prev));
    } catch (err) {
      setSummaryError(
        err instanceof Error ? err.message : "生成 AI 速览失败"
      );
    } finally {
      setSummarizing(false);
    }
  }

  async function handleSaveNote(payload: UpdateUserNoteRequest) {
    const saved = await updateRepoNote(owner, repo, payload);
    setDetail((prev) => (prev ? { ...prev, user_meta: saved } : prev));
    return saved;
  }

  async function handleRefreshCustom() {
    if (!detail) return;
    setRefreshing(true);
    setRefreshError(null);
    try {
      await refreshCustomRepo(detail.repo.owner, detail.repo.name);
      const updated = await fetchRepoDetail(
        detail.repo.owner,
        detail.repo.name
      );
      setDetail(updated);
    } catch (err) {
      setRefreshError(
        err instanceof Error ? err.message : "刷新仓库信息失败"
      );
    } finally {
      setRefreshing(false);
    }
  }

  const returnToCategories = fromPath === "/categories";
  const returnToCustom =
    fromPath === "/custom" ||
    (!fromPath && Boolean(detail?.is_custom) && detail?.snapshots.length === 0);
  const backHref = returnToCategories
    ? `/categories${fromSearch}`
    : returnToCustom
      ? `/custom${fromSearch}`
      : `/${fromSearch}`;
  const backLabel = returnToCategories
    ? "返回分类浏览"
    : returnToCustom
      ? "返回手动收藏"
      : "返回榜单列表";

  return (
    <div className="space-y-5">
      <div>
        <Link
          to={backHref}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-blue-700"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          {backLabel}
        </Link>
      </div>

      {loading && (
        <div
          role="status"
          className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-5 py-10 text-sm text-slate-600"
        >
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
          正在加载项目详情...
        </div>
      )}

      {error && !loading && (
        <div
          role="alert"
          className="rounded-xl border border-rose-200 bg-rose-50 px-5 py-4 text-sm text-rose-800"
        >
          {error}
        </div>
      )}

      {detail && !loading && (
        <>
          <header className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <h1 className="break-words text-2xl font-bold tracking-tight text-slate-900">
                <a
                  href={detail.repo.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex flex-wrap items-baseline gap-1.5 transition hover:text-blue-700 hover:underline"
                >
                  <span className="font-normal text-slate-500">
                    {detail.repo.owner} /
                  </span>
                  <span>{detail.repo.name}</span>
                  <ExternalLink
                    className="h-4 w-4 self-center text-slate-400"
                    aria-hidden="true"
                  />
                </a>
              </h1>
              {detail.repo.description && (
                <p className="mt-1.5 text-sm leading-relaxed text-slate-600">
                  {detail.repo.description}
                </p>
              )}
            </div>
            <div className="flex shrink-0 flex-wrap items-center gap-2">
              {detail.is_custom && (
                <span className="inline-flex items-center gap-1 rounded-md bg-violet-50 px-2.5 py-1 text-xs font-medium text-violet-700 ring-1 ring-inset ring-violet-200">
                  <Bookmark className="h-3.5 w-3.5" aria-hidden="true" />
                  手动收藏
                </span>
              )}
              {detail.repo.language && (
                <span className="inline-flex items-center rounded-md bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-700">
                  {detail.repo.language}
                </span>
              )}
              <StatusBadge status={detail.user_meta.status} />
              {detail.is_custom && (
                <button
                  type="button"
                  onClick={() => void handleRefreshCustom()}
                  disabled={refreshing}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  <RefreshCw
                    className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`}
                    aria-hidden="true"
                  />
                  {refreshing ? "刷新中..." : "刷新数据"}
                </button>
              )}
            </div>
          </header>

          {refreshError && (
            <div
              role="alert"
              className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-sm text-rose-800"
            >
              {refreshError}
            </div>
          )}

          {/* 1. AI 速览卡片 */}
          <AISummaryCard
            aiSummary={detail.ai_summary}
            loading={summarizing}
            error={summaryError}
            onGenerate={() => void handleGenerateSummary()}
          />

          {/* 2. 榜单与增长趋势（纯手动收藏且未上过榜的项目展示收藏概况） */}
          {detail.is_custom && detail.snapshots.length === 0 ? (
            <section
              aria-labelledby="custom-overview-heading"
              className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2
                  id="custom-overview-heading"
                  className="text-base font-semibold text-slate-900"
                >
                  手动收藏概况
                </h2>
                <span className="text-xs text-slate-500">
                  该项目不在历史 Trending 快照中
                </span>
              </div>
              <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div className="rounded-lg border border-slate-100 bg-slate-50 px-4 py-3">
                  <div className="text-xs text-slate-500">当前 Star 数</div>
                  <div className="mt-1 text-lg font-semibold tabular-nums text-slate-900">
                    {new Intl.NumberFormat("en-US").format(detail.repo.stars)}
                  </div>
                </div>
                <div className="rounded-lg border border-slate-100 bg-slate-50 px-4 py-3">
                  <div className="text-xs text-slate-500">手动收藏日期</div>
                  <div className="mt-1 text-lg font-semibold tabular-nums text-slate-900">
                    {(detail.added_at || detail.repo.first_seen_date).slice(
                      0,
                      10
                    )}
                  </div>
                </div>
                <div className="rounded-lg border border-slate-100 bg-slate-50 px-4 py-3">
                  <div className="text-xs text-slate-500">最近刷新日期</div>
                  <div className="mt-1 text-lg font-semibold tabular-nums text-slate-900">
                    {detail.repo.updated_at.slice(0, 10)}
                  </div>
                </div>
              </div>
            </section>
          ) : (
            <TrendChart stats={detail.stats} snapshots={detail.snapshots} />
          )}

          {/* 3. 项目基础元数据 */}
          <RepoMetaCard repo={detail.repo} />

          {/* 4. 个人笔记与状态管理 */}
          <UserNotePanel
            initialMeta={detail.user_meta}
            categories={categories}
            onSave={handleSaveNote}
          />

          {/* 5. 相似项目推荐 */}
          <SimilarReposCard
            items={similarRepos}
            loading={similarLoading}
            categories={categories}
          />

          {/* 6. README 实时预览 */}
          <ReadmePreview
            owner={detail.repo.owner}
            repo={detail.repo.name}
            defaultBranch={detail.repo.default_branch}
          />
        </>
      )}
    </div>
  );
}
