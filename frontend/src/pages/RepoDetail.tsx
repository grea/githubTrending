import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, Loader2 } from "lucide-react";
import { Link, useLocation, useParams } from "react-router-dom";
import {
  fetchRepoDetail,
  summarizeRepo,
  updateRepoNote,
} from "../api/client";
import { AISummaryCard } from "../components/AISummaryCard";
import { ReadmePreview } from "../components/ReadmePreview";
import { RepoMetaCard } from "../components/RepoMetaCard";
import { StatusBadge } from "../components/StatusBadge";
import { TrendChart } from "../components/TrendChart";
import { UserNotePanel } from "../components/UserNotePanel";
import type { RepoDetailResponse, UpdateUserNoteRequest } from "../types";

export function RepoDetail() {
  const { owner = "", repo = "" } = useParams<{
    owner: string;
    repo: string;
  }>();
  const location = useLocation();
  const fromSearch =
    (location.state as { fromSearch?: string } | null)?.fromSearch || "";

  const [detail, setDetail] = useState<RepoDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [summarizing, setSummarizing] = useState(false);
  const [summaryError, setSummaryError] = useState<string | null>(null);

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
    return () => controller.abort();
  }, [loadDetail]);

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

  return (
    <div className="space-y-5">
      <div>
        <Link
          to={`/${fromSearch}`}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-blue-700"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          返回榜单列表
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
                <span className="font-normal text-slate-500">
                  {detail.repo.owner} /{" "}
                </span>
                {detail.repo.name}
              </h1>
              {detail.repo.description && (
                <p className="mt-1.5 text-sm leading-relaxed text-slate-600">
                  {detail.repo.description}
                </p>
              )}
            </div>
            <div className="flex shrink-0 items-center gap-2">
              {detail.repo.language && (
                <span className="inline-flex items-center rounded-md bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-700">
                  {detail.repo.language}
                </span>
              )}
              <StatusBadge status={detail.user_meta.status} />
            </div>
          </header>

          {/* 1. AI 速览卡片 */}
          <AISummaryCard
            aiSummary={detail.ai_summary}
            loading={summarizing}
            error={summaryError}
            onGenerate={() => void handleGenerateSummary()}
          />

          {/* 2. 榜单与增长趋势 */}
          <TrendChart stats={detail.stats} snapshots={detail.snapshots} />

          {/* 3. 项目基础元数据 */}
          <RepoMetaCard repo={detail.repo} />

          {/* 4. 个人笔记与状态管理 */}
          <UserNotePanel
            initialMeta={detail.user_meta}
            onSave={handleSaveNote}
          />

          {/* 5. README 实时预览 */}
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
