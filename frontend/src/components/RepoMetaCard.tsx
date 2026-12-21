import { ExternalLink } from "lucide-react";
import type { RepoMetadata } from "../types";

interface RepoMetaCardProps {
  repo: RepoMetadata;
}

function formatDate(iso: string | null): string {
  if (!iso) return "未知";
  return iso.slice(0, 10);
}

function formatNumber(n: number): string {
  return new Intl.NumberFormat("en-US").format(n);
}

export function RepoMetaCard({ repo }: RepoMetaCardProps) {
  return (
    <section
      aria-labelledby="repo-meta-heading"
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2
          id="repo-meta-heading"
          className="text-base font-semibold text-slate-900"
        >
          项目基础元数据
        </h2>

        <div className="flex flex-wrap items-center gap-2 text-sm">
          <a
            href={repo.url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            GitHub 仓库
            <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
          </a>
          {repo.homepage && (
            <a
              href={repo.homepage}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 rounded-lg border border-blue-200 bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-700 hover:bg-blue-100"
            >
              Homepage
              <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
            </a>
          )}
        </div>
      </div>

      <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 text-sm sm:grid-cols-3 lg:grid-cols-4">
        <div>
          <dt className="text-xs text-slate-500">Fork 数</dt>
          <dd className="mt-0.5 font-medium tabular-nums text-slate-900">
            {formatNumber(repo.forks)}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-slate-500">Open Issues</dt>
          <dd className="mt-0.5 font-medium tabular-nums text-slate-900">
            {formatNumber(repo.open_issues)}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-slate-500">最近 Commit</dt>
          <dd className="mt-0.5 font-medium tabular-nums text-slate-900">
            {formatDate(repo.last_pushed_at)}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-slate-500">最新 Release</dt>
          <dd className="mt-0.5 font-medium text-slate-900">
            {repo.latest_release || "暂无 Release"}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-slate-500">开源协议</dt>
          <dd className="mt-0.5 font-medium text-slate-900">
            {repo.license || "未声明"}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-slate-500">创建时间</dt>
          <dd className="mt-0.5 font-medium tabular-nums text-slate-900">
            {formatDate(repo.repo_created_at)}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-slate-500">主要语言</dt>
          <dd className="mt-0.5 font-medium text-slate-900">
            {repo.language || "未标注"}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-slate-500">默认分支</dt>
          <dd className="mt-0.5 font-mono text-xs font-medium text-slate-900">
            {repo.default_branch}
          </dd>
        </div>
      </dl>

      {repo.topics.length > 0 && (
        <div className="mt-4 border-t border-slate-100 pt-3">
          <div className="text-xs text-slate-500">Topics</div>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {repo.topics.map((topic) => (
              <span
                key={topic}
                className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700"
              >
                {topic}
              </span>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
