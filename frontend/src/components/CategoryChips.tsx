import type { CategoryDefinition } from "../types";

interface CategoryChipsProps {
  categories: CategoryDefinition[];
  counts: Record<string, number>;
  activeCategory: string;
  onSelect: (categoryKey: string) => void;
}

export function CategoryChips({
  categories,
  counts,
  activeCategory,
  onSelect,
}: CategoryChipsProps) {
  const totalCount = Object.values(counts).reduce((sum, n) => sum + n, 0);
  const unclassifiedCount = counts.unclassified || 0;

  if (categories.length === 0 && totalCount === 0) return null;

  return (
    <nav
      aria-label="功能分类筛选"
      className="flex flex-wrap items-center gap-1.5"
    >
      <button
        type="button"
        aria-pressed={activeCategory === "all"}
        onClick={() => onSelect("all")}
        className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium transition ${
          activeCategory === "all"
            ? "bg-slate-900 text-white shadow-sm"
            : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
        }`}
      >
        <span>全部</span>
        <span
          className={`tabular-nums ${
            activeCategory === "all" ? "text-slate-300" : "text-slate-400"
          }`}
        >
          {totalCount}
        </span>
      </button>

      {categories.map((cat) => {
        const count = counts[cat.key] || 0;
        const active = activeCategory === cat.key;
        if (count === 0 && !active) return null;
        return (
          <button
            key={cat.key}
            type="button"
            aria-pressed={active}
            title={cat.description}
            onClick={() => onSelect(cat.key)}
            className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium transition ${
              active
                ? "bg-indigo-600 text-white shadow-sm"
                : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            <span>{cat.label}</span>
            <span
              className={`tabular-nums ${
                active ? "text-indigo-100" : "text-slate-400"
              }`}
            >
              {count}
            </span>
          </button>
        );
      })}

      {(unclassifiedCount > 0 || activeCategory === "unclassified") && (
        <button
          type="button"
          aria-pressed={activeCategory === "unclassified"}
          onClick={() => onSelect("unclassified")}
          className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium transition ${
            activeCategory === "unclassified"
              ? "bg-amber-600 text-white shadow-sm"
              : "border border-dashed border-amber-300 bg-amber-50/70 text-amber-800 hover:bg-amber-50"
          }`}
        >
          <span>未分类</span>
          <span
            className={`tabular-nums ${
              activeCategory === "unclassified"
                ? "text-amber-100"
                : "text-amber-600"
            }`}
          >
            {unclassifiedCount}
          </span>
        </button>
      )}
    </nav>
  );
}
