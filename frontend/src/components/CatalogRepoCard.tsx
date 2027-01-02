import {
  Bookmark,
  Calendar,
  Flame,
  GitFork,
  Sparkles,
  Star,
} from "lucide-react";
import { Link } from "react-router-dom";
import type { CatalogRepoItem, CategoryDefinition } from "../types";
import { isHighlyRelevant } from "../utils/grouping";
import { CategoryBadge } from "./CategoryBadge";
import { StatusBadge } from "./StatusBadge";

interface CatalogRepoCardProps {
  item: CatalogRepoItem;
  returnSearch: string;
  categories?: CategoryDefinition[];
  onCategoryChange?: (item: CatalogRepoItem, nextCategory: string) => void;
}

function formatNumber(n: number): string {
  return new Intl.NumberFormat("en-US").format(n);
}

export function CatalogRepoCard({
  item,
  returnSearch,
  categories = [],
  onCategoryChange,
}: CatalogRepoCardProps) {
  const summaryText = item.ai_summary_short || item.ai_summary_zh;
  const displayDesc = summaryText || item.description || "暂无项目简介";
  const highRel = isHighlyRelevant(item.relevance_score);
  const dateLabel = item.last_seen_date
    ? `最近上榜 ${item.last_seen_date}`
    : item.added_at
      ? `收藏于 ${item.added_at.slice(0, 10)}`
      : null;

  return (
    <article className="group rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition hover:border-blue-300 hover:shadow-md">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <h2 className="min-w-0 truncate text-base font-semibold text-slate-900">
            <Link
              to={`/repos/${encodeURIComponent(item.owner)}/${encodeURIComponent(item.name)}`}
              state={{ from: "/categories", fromSearch: returnSearch }}
              className="hover:text-blue-700 hover:underline"
            >
              <span className="font-normal text-slate-500">
                {item.owner} /{" "}
              </span>
              {item.name}
            </Link>
          </h2>
          {item.is_trending && (
            <span className="inline-flex items-center gap-0.5 rounded-full bg-orange-50 px-2 py-0.5 text-[11px] font-medium text-orange-700 ring-1 ring-inset ring-orange-200">
              <Flame className="h-3 w-3" aria-hidden="true" />
              榜单
            </span>
          )}
          {item.is_custom && (
            <span className="inline-flex items-center gap-0.5 rounded-full bg-violet-50 px-2 py-0.5 text-[11px] font-medium text-violet-700 ring-1 ring-inset ring-violet-200">
              <Bookmark className="h-3 w-3" aria-hidden="true" />
              收藏
            </span>
          )}
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-2">
          {highRel && (
            <span
              title={`与你的收藏/待试用项目相似度 ${Math.round((item.relevance_score || 0) * 100)}%`}
              className="inline-flex items-center rounded-full bg-rose-50 px-2 py-0.5 text-[11px] font-medium text-rose-700 ring-1 ring-inset ring-rose-200"
            >
              相关 {Math.round((item.relevance_score || 0) * 100)}%
            </span>
          )}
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
          {dateLabel && (
            <span className="inline-flex items-center gap-1 tabular-nums text-slate-500">
              <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
              {dateLabel}
            </span>
          )}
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
