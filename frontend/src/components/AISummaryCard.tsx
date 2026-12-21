import { Loader2, RefreshCw, Sparkles } from "lucide-react";
import type { RepoAISummary } from "../types";

interface AISummaryCardProps {
  aiSummary: RepoAISummary | null;
  loading: boolean;
  error: string | null;
  onGenerate: () => void;
}

export function AISummaryCard({
  aiSummary,
  loading,
  error,
  onGenerate,
}: AISummaryCardProps) {
  return (
    <section
      aria-labelledby="ai-summary-heading"
      className="rounded-xl border border-indigo-200 bg-gradient-to-br from-indigo-50/70 via-white to-white p-5 shadow-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2
          id="ai-summary-heading"
          className="inline-flex items-center gap-2 text-base font-semibold text-indigo-950"
        >
          <Sparkles className="h-4 w-4 text-indigo-600" aria-hidden="true" />
          AI 中文速览
        </h2>

        <button
          type="button"
          onClick={onGenerate}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white shadow-sm transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {loading ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              生成中...
            </>
          ) : aiSummary ? (
            <>
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
              重新生成
            </>
          ) : (
            <>
              <Sparkles className="h-4 w-4" aria-hidden="true" />
              生成 AI 速览
            </>
          )}
        </button>
      </div>

      {error && (
        <div
          role="alert"
          className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-sm text-rose-800"
        >
          {error}
        </div>
      )}

      {loading && !aiSummary && (
        <p role="status" className="mt-4 text-sm text-slate-600">
          正在拉取 README 并调用本地大模型生成中文速览，请稍候...
        </p>
      )}

      {!loading && !aiSummary && !error && (
        <p className="mt-3 text-sm text-slate-600">
          尚未生成本地 AI 摘要。点击右上角「生成 AI 速览」后，将调用本地 OpenAI 兼容服务生成并缓存至{" "}
          <code className="rounded bg-slate-100 px-1 py-0.5 text-xs">
            local/user_notes.db
          </code>
          。
        </p>
      )}

      {aiSummary && (
        <div className="mt-4 space-y-3">
          <p className="text-sm leading-relaxed text-slate-900">
            {aiSummary.ai_summary_zh}
          </p>

          {aiSummary.ai_features.length > 0 && (
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                核心特性与适用场景
              </h3>
              <ul className="mt-1.5 list-disc space-y-1 pl-5 text-sm text-slate-700">
                {aiSummary.ai_features.map((feat, idx) => (
                  <li key={`${idx}-${feat}`}>{feat}</li>
                ))}
              </ul>
            </div>
          )}

          {aiSummary.ai_tech_stack && (
            <p className="text-sm text-slate-700">
              <span className="font-medium text-slate-900">技术栈 / 使用方式：</span>
              {aiSummary.ai_tech_stack}
            </p>
          )}

          <p className="text-xs text-slate-500">
            模型：{aiSummary.model_name || "未知"} · 生成时间：
            {aiSummary.generated_at}
          </p>
        </div>
      )}
    </section>
  );
}
