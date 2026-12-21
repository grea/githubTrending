import { useEffect, useRef, useState } from "react";
import { ExternalLink, Loader2, RefreshCw } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  fetchReadmeContent,
  resolveRepoRelativeUrl,
  type ReadmeFetchResult,
} from "../api/readme";

interface ReadmePreviewProps {
  owner: string;
  repo: string;
  defaultBranch: string;
}

export function ReadmePreview({
  owner,
  repo,
  defaultBranch,
}: ReadmePreviewProps) {
  const [loaded, setLoaded] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ReadmeFetchResult | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    setLoaded(false);
    setLoading(false);
    setError(null);
    setResult(null);
    return () => {
      abortRef.current?.abort();
    };
  }, [owner, repo, defaultBranch]);

  async function loadReadme() {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setError(null);
    try {
      const data = await fetchReadmeContent(
        owner,
        repo,
        defaultBranch,
        controller.signal
      );
      setResult(data);
      setLoaded(true);
    } catch (err) {
      if (controller.signal.aborted) return;
      setError(err instanceof Error ? err.message : "加载 README 失败");
    } finally {
      if (!controller.signal.aborted) {
        setLoading(false);
      }
    }
  }

  function handleToggle(e: React.SyntheticEvent<HTMLDetailsElement>) {
    if (e.currentTarget.open && !loaded && !loading) {
      void loadReadme();
    }
  }

  return (
    <section
      aria-label="README 实时预览"
      className="rounded-xl border border-slate-200 bg-white shadow-sm"
    >
      <details className="readme-disclosure" onToggle={handleToggle}>
        <summary className="flex cursor-pointer select-none items-center px-5 py-4 text-base font-semibold text-slate-900 hover:bg-slate-50">
          <span>README 实时预览（按需加载）</span>
        </summary>

        <div className="border-t border-slate-100 px-5 py-4">
          {loading && (
            <div
              role="status"
              className="flex items-center gap-2 py-6 text-sm text-slate-600"
            >
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              正在拉取 README.md（Raw CDN 优先，404 自动回退 REST API）...
            </div>
          )}

          {error && !loading && (
            <div
              role="alert"
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
            >
              <span>{error}</span>
              <button
                type="button"
                onClick={() => void loadReadme()}
                className="inline-flex items-center gap-1 rounded-md border border-rose-300 bg-white px-2.5 py-1 text-xs font-medium text-rose-700 hover:bg-rose-50"
              >
                <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                重试
              </button>
            </div>
          )}

          {loaded && !loading && !error && !result && (
            <p className="py-4 text-sm text-slate-500">该仓库未提供 README。</p>
          )}

          {result && !loading && (
            <div>
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
                <a
                  href={result.sourceUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 hover:text-blue-700 hover:underline"
                >
                  查看原始文件
                  <ExternalLink className="h-3 w-3" aria-hidden="true" />
                </a>
                <button
                  type="button"
                  onClick={() => void loadReadme()}
                  className="inline-flex items-center gap-1 rounded border border-slate-200 px-2 py-0.5 text-slate-600 hover:bg-slate-50"
                >
                  <RefreshCw className="h-3 w-3" aria-hidden="true" />
                  刷新
                </button>
              </div>

              <div className="prose prose-sm prose-slate max-w-none overflow-x-auto">
                <ReactMarkdown
                  remarkPlugins={[remarkGfm]}
                  urlTransform={(url, key) =>
                    resolveRepoRelativeUrl(
                      url,
                      owner,
                      repo,
                      defaultBranch,
                      key === "src" ? "image" : "link"
                    )
                  }
                  components={{
                    img: ({ src, alt, ...props }) => (
                      <img
                        {...props}
                        src={resolveRepoRelativeUrl(
                          src,
                          owner,
                          repo,
                          defaultBranch,
                          "image"
                        )}
                        alt={alt || ""}
                        loading="lazy"
                        className="max-w-full rounded-md"
                      />
                    ),
                    a: ({ href, children, ...props }) => {
                      const resolved = resolveRepoRelativeUrl(
                        href,
                        owner,
                        repo,
                        defaultBranch,
                        "link"
                      );
                      if (!resolved) return <span>{children}</span>;
                      const isAnchor = resolved.startsWith("#");
                      return (
                        <a
                          {...props}
                          href={resolved}
                          target={isAnchor ? undefined : "_blank"}
                          rel={isAnchor ? undefined : "noopener noreferrer"}
                        >
                          {children}
                        </a>
                      );
                    },
                    pre: ({ children, ...props }) => (
                      <pre
                        {...props}
                        tabIndex={0}
                        className="overflow-x-auto rounded-lg"
                      >
                        {children}
                      </pre>
                    ),
                  }}
                >
                  {result.content}
                </ReactMarkdown>
              </div>
            </div>
          )}
        </div>
      </details>
    </section>
  );
}
