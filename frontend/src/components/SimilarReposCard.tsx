import { Sparkles, Star } from "lucide-react";
import { Link } from "react-router-dom";
import type { CategoryDefinition, SimilarRepoItem } from "../types";
import { CategoryBadge } from "./CategoryBadge";

interface SimilarReposCardProps {
  items: SimilarRepoItem[];
  loading: boolean;
  categories: CategoryDefinition[];
}

export function SimilarReposCard({
  items,
  loading,
  categories,
}: SimilarReposCardProps) {
  if (!loading && items.length === 0) return null;

  return (
    <section
      aria-labelledby="similar-repos-heading"
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
    >
      <div className="flex items-center gap-2">
        <Sparkles className="h-4 w-4 text-fuchsia-600" aria-hidden="true" />
        <h2
          id="similar-repos-heading"
          className="text-base font-semibold text-slate-900"
        >
          相似项目推荐
        </h2>
        <span className="text-xs text-slate-500">基于 bge-m3 语义向量</span>
      </div>

      {loading ? (
        <p className="mt-3 text-sm text-slate-500">正在计算相似项目...</p>
      ) : (
        <ul className="mt-3 divide-y divide-slate-100">
          {items.map((item) => (
            <li
              key={item.repo_full_name}
              className="flex flex-wrap items-start justify-between gap-2 py-2.5 first:pt-0 last:pb-0"
            >
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Link
                    to={`/repos/${encodeURIComponent(item.owner)}/${encodeURIComponent(item.name)}`}
                    className="truncate text-sm font-semibold text-slate-900 hover:text-blue-700 hover:underline"
                  >
                    <span className="font-normal text-slate-500">
                      {item.owner} /{" "}
                    </span>
                    {item.name}
                  </Link>
                  <CategoryBadge
                    category={item.category}
                    categories={categories}
                  />
                </div>
                <p className="mt-0.5 line-clamp-1 text-xs text-slate-600">
                  {item.ai_summary_zh || item.description || "暂无简介"}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-3 text-xs tabular-nums">
                {item.language && (
                  <span className="rounded bg-blue-50 px-1.5 py-0.5 font-medium text-blue-700">
                    {item.language}
                  </span>
                )}
                <span className="inline-flex items-center gap-0.5 text-slate-600">
                  <Star
                    className="h-3.5 w-3.5 text-amber-500"
                    aria-hidden="true"
                  />
                  {new Intl.NumberFormat("en-US").format(item.stars)}
                </span>
                <span className="rounded-full bg-fuchsia-50 px-2 py-0.5 font-medium text-fuchsia-700">
                  相似 {Math.round(item.similarity * 100)}%
                </span>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
