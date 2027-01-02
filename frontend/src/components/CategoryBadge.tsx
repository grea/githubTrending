import { Tag } from "lucide-react";
import type { CategoryDefinition, CategorySource } from "../types";

export const CATEGORY_STYLE_MAP: Record<string, string> = {
  voice_audio: "bg-fuchsia-50 text-fuchsia-700 ring-fuchsia-200",
  video_media: "bg-pink-50 text-pink-700 ring-pink-200",
  ai_agent: "bg-indigo-50 text-indigo-700 ring-indigo-200",
  "3d_robotics": "bg-cyan-50 text-cyan-700 ring-cyan-200",
  dev_tools: "bg-sky-50 text-sky-700 ring-sky-200",
  utility_files: "bg-amber-50 text-amber-800 ring-amber-200",
  self_hosted: "bg-teal-50 text-teal-700 ring-teal-200",
  learning_game: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  data_security: "bg-orange-50 text-orange-700 ring-orange-200",
  other: "bg-slate-100 text-slate-600 ring-slate-200",
};

const SOURCE_LABELS: Record<CategorySource, string> = {
  manual: "手动",
  llm: "LLM",
  embedding: "语义",
  rule: "规则",
};

export function getCategoryLabel(
  key: string | null | undefined,
  categories: CategoryDefinition[]
): string {
  if (!key || key === "unclassified") return "未分类";
  const found = categories.find((c) => c.key === key);
  return found ? found.label : key;
}

interface CategoryBadgeProps {
  category?: string | null;
  categorySource?: CategorySource | null;
  categoryScore?: number | null;
  categories: CategoryDefinition[];
  onChange?: (nextCategory: string) => void;
}

export function CategoryBadge({
  category,
  categorySource,
  categoryScore,
  categories,
  onChange,
}: CategoryBadgeProps) {
  const key = category || "other";
  const colorClass = category
    ? CATEGORY_STYLE_MAP[key] || CATEGORY_STYLE_MAP.other
    : "bg-slate-50 text-slate-500 ring-slate-200";
  const srcText = categorySource ? SOURCE_LABELS[categorySource] : "";
  const scoreText =
    typeof categoryScore === "number" && categoryScore > 0
      ? ` ${Math.round(categoryScore * 100)}%`
      : "";
  const titleText = category
    ? `分类来源：${srcText || "自动"}${scoreText}`
    : "尚未分类，可点击手动指定";

  if (onChange && categories.length > 0) {
    return (
      <label className="inline-flex items-center" title={titleText}>
        <span className="sr-only">修改功能分类</span>
        <select
          aria-label="修改功能分类"
          value={category || ""}
          onChange={(e) => {
            if (e.target.value) onChange(e.target.value);
          }}
          className={`cursor-pointer rounded-md px-1.5 py-0.5 text-[11px] font-medium ring-1 ring-inset transition hover:opacity-90 ${colorClass}`}
        >
          {!category && <option value="">未分类</option>}
          {categories.map((c) => (
            <option key={c.key} value={c.key}>
              {c.label}
            </option>
          ))}
        </select>
      </label>
    );
  }

  return (
    <span
      title={titleText}
      className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset ${colorClass}`}
    >
      <Tag className="h-3 w-3 shrink-0" aria-hidden="true" />
      <span>{getCategoryLabel(category, categories)}</span>
      {srcText && category && (
        <span className="opacity-65">· {srcText}</span>
      )}
    </span>
  );
}
