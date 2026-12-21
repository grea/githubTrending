import { Archive, Bookmark, CheckCircle2, Circle } from "lucide-react";
import type { UserStatus } from "../types";

export const STATUS_CONFIG: Record<
  UserStatus,
  {
    label: string;
    className: string;
    Icon: typeof Circle;
  }
> = {
  unread: {
    label: "未读",
    className: "bg-slate-100 text-slate-700 border-slate-300",
    Icon: Circle,
  },
  read: {
    label: "已阅",
    className: "bg-emerald-50 text-emerald-700 border-emerald-200",
    Icon: CheckCircle2,
  },
  to_try: {
    label: "待试用",
    className: "bg-amber-50 text-amber-800 border-amber-200",
    Icon: Bookmark,
  },
  archived: {
    label: "已归档",
    className: "bg-zinc-100 text-zinc-600 border-zinc-300",
    Icon: Archive,
  },
};

export const STATUS_ORDER: UserStatus[] = [
  "unread",
  "read",
  "to_try",
  "archived",
];

interface StatusBadgeProps {
  status: UserStatus;
}

export function StatusBadge({ status }: StatusBadgeProps) {
  const cfg = STATUS_CONFIG[status] ?? STATUS_CONFIG.unread;
  const Icon = cfg.Icon;
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium ${cfg.className}`}
    >
      <Icon className="h-3 w-3 shrink-0" aria-hidden="true" />
      <span>{cfg.label}</span>
    </span>
  );
}
