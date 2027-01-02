import {
  Bookmark,
  Calendar,
  GitFork,
  RefreshCw,
  Sparkles,
  Star,
  Trash2,
} from "lucide-react";
import { Link } from "react-router-dom";
import type { CategoryDefinition, CustomRepoItem } from "../types";
import { CategoryBadge } from "./CategoryBadge";
import { StatusBadge } from "./StatusBadge";

interface CustomRepoCardProps {
  item: CustomRepoItem;
  returnSearch: string;
  refreshing: boolean;
  categories?: CategoryDefinition[];
  onRefresh: (item: CustomRepoItem) => void;
  onRequestRemove: (item: CustomRepoItem) => void;
  onCategoryChange?: (item: CustomRepoItem, nextCategory: string) => void;
}

function formatNumber(n: number): string {
  return new Intl.NumberFormat("en-US").format(n);
}

export function CustomRepoCard({
  item,
  returnSearch,
  refreshing,
  categories = [],
  onRefresh,
  onRequestRemove,
  onCategoryChange,
}: CustomRepoCardProps) {
  const summaryText = item.ai_summary_short || item.ai_summary_zh;
  const displayDesc = summaryText || item.description || "暂无项目简介";
  const addedDate = item.added_at.slice(0, 10);

  return (
    <article className="group rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition hover:border-blue-300 hover:shadow-md">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2.5">
          <span
            className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-violet-50 text-violet-700 ring-1 ring-inset ring-violet-200"
            aria-hidden="true"
          >
            <Bookmark className="h-3.5 w-3.5" />
          </span>
          <h2 className="min-w-0 truncate text-base font-semibold text-slate-900">
            <Link
              to={`/repos/${encodeURIComponent(item.owner)}/${encodeURIComponent(item.name)}`}
              state={{ from: "/custom", fromSearch: returnSearch }}
              className="hover:text-blue-700 hover:underline"
            >
              <span className="font-normal text-slate-500">
                {item.owner} /{" "}
              </span>
              {item.name}
            </Link>
          </h2>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-2">
          {categories.length > 0 && (
            <CategoryBadge
              category={item.category}
              categorySource={item.category_source}
              categoryScore={item.category_score}
              categories={categories}
              onChange={
                onCategoryChange
                  ? (next) => onCategoryChange(item, next)
                  : undefined
              }
            />
          )}
          <StatusBadge status={item.status} />
          <button
            type="button"
            onClick={() => onRefresh(item)}
            disabled={refreshing}
            aria-label={`刷新 ${item.repo_full_name} 仓库信息`}
            title="从 GitHub 刷新最新数据"
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs font-medium text-slate-600 transition hover:bg-slate-50 hover:text-slate-900 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            <span>{refreshing ? "刷新中" : "刷新"}</span>
          </button>
          <button
            type="button"
            onClick={() => onRequestRemove(item)}
            aria-label={`从手动收藏移除 ${item.repo_full_name}`}
            title="从手动收藏移除"
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs font-medium text-slate-600 transition hover:border-rose-200 hover:bg-rose-50 hover:text-rose-700"
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
            <span>移除</span>
          </button>
        </div>
      </div>

      <p className="mt-2.5 line-clamp-2 text-sm leading-relaxed text-slate-700">
        {summaryText && (
          <span className="mr-1.5 inline-flex items-center gap-0.5 rounded bg-indigo-50 px-1.5 py-0.5 align-middle text-[11px] font-medium text-indigo-700 ring-1 ring-inset ring-indigo-200">
            <Sparkles className="h-3 w-3" aria-hidden="true" />
            AI
          </span>
        )}
        <span>{displayDesc}</span>
      </p>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
        <div className="flex flex-wrap items-center gap-3">
          {item.language && (
            <span className="inline-flex items-center rounded-md bg-blue-50 px-2 py-0.5 font-medium text-blue-700">
              {item.language}
            </span>
          )}
          <span className="inline-flex items-center gap-1 tabular-nums">
            <Star className="h-3.5 w-3.5 text-amber-500" aria-hidden="true" />
            {formatNumber(item.stars)}
          </span>
          <span className="inline-flex items-center gap-1 tabular-nums text-slate-500">
            <GitFork className="h-3.5 w-3.5" aria-hidden="true" />
            {formatNumber(item.forks)}
          </span>
          <span className="inline-flex items-center gap-1 tabular-nums text-slate-500">
            <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
            收藏于 {addedDate}
          </span>
        </div>

        {item.custom_tags.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            {item.custom_tags.map((tag) => (
              <span
                key={tag}
                className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-600"
              >
                {tag}
              </span>
            ))}
          </div>
        )}
      </div>
    </article>
  );
}
