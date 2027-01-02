import { STATUS_CONFIG } from "../components/StatusBadge";
import { getCategoryLabel } from "../components/CategoryBadge";
import type { CategoryDefinition, GroupByOption, UserStatus } from "../types";

export interface RepoGroup<T> {
  key: string;
  label: string;
  items: T[];
}

export function getStarBucket(stars: number): { key: string; label: string } {
  const n = stars || 0;
  if (n >= 50000) return { key: "50k_plus", label: "50k+ Stars" };
  if (n >= 10000) return { key: "10k_50k", label: "10k–50k Stars" };
  if (n >= 1000) return { key: "1k_10k", label: "1k–10k Stars" };
  return { key: "under_1k", label: "< 1k Stars" };
}

export function groupRepos<
  T extends {
    category?: string | null;
    status: UserStatus;
    language: string | null;
  },
>(
  items: T[],
  groupBy: GroupByOption,
  categories: CategoryDefinition[],
  getStars: (item: T) => number
): RepoGroup<T>[] {
  if (groupBy === "none") {
    return [{ key: "all", label: "全部", items }];
  }

  const buckets = new Map<string, RepoGroup<T>>();

  for (const item of items) {
    let key = "other";
    let label = "其他";

    if (groupBy === "category") {
      key = item.category || "unclassified";
      label = getCategoryLabel(item.category, categories);
    } else if (groupBy === "status") {
      key = item.status;
      label = STATUS_CONFIG[item.status]?.label || item.status;
    } else if (groupBy === "language") {
      key = item.language || "unknown";
      label = item.language || "未知语言";
    } else if (groupBy === "star_bucket") {
      const b = getStarBucket(getStars(item));
      key = b.key;
      label = b.label;
    }

    const existing = buckets.get(key);
    if (existing) {
      existing.items.push(item);
    } else {
      buckets.set(key, { key, label, items: [item] });
    }
  }

  const groups = Array.from(buckets.values());
  if (groupBy === "category") {
    const order = new Map(categories.map((c, idx) => [c.key, idx]));
    groups.sort(
      (a, b) => (order.get(a.key) ?? 999) - (order.get(b.key) ?? 999)
    );
  } else if (groupBy === "star_bucket") {
    const order: Record<string, number> = {
      "50k_plus": 0,
      "10k_50k": 1,
      "1k_10k": 2,
      under_1k: 3,
    };
    groups.sort((a, b) => (order[a.key] ?? 9) - (order[b.key] ?? 9));
  } else {
    groups.sort((a, b) => b.items.length - a.items.length);
  }
  return groups;
}

export function isHighlyRelevant(score?: number | null): boolean {
  return typeof score === "number" && score >= 0.58;
}
