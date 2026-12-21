export interface ReadmeFetchResult {
  content: string;
  sourceUrl: string;
}

const UNSAFE_PROTOCOL_RE = /^\s*(?:javascript|vbscript|file)\s*:|^\s*data\s*:\s*text\/html/i;

function normalizePathSegments(rawPath: string): string {
  const withoutQueryOrHash = rawPath.split(/[?#]/, 1)[0];
  const parts = withoutQueryOrHash.split("/");
  const resolved: string[] = [];
  for (const part of parts) {
    if (!part || part === ".") continue;
    if (part === "..") {
      resolved.pop();
    } else {
      resolved.push(part);
    }
  }
  return resolved.join("/");
}

/**
 * Rewrite relative README image/link paths to absolute GitHub/Raw CDN URLs
 * and block unsafe URL protocols.
 */
export function resolveRepoRelativeUrl(
  rawUrl: string | undefined | null,
  owner: string,
  repo: string,
  defaultBranch: string,
  kind: "image" | "link"
): string {
  if (!rawUrl) return "";
  const trimmed = rawUrl.trim();
  if (!trimmed) return "";
  if (UNSAFE_PROTOCOL_RE.test(trimmed)) return "";
  if (trimmed.startsWith("#")) return trimmed;

  const branch = (defaultBranch || "main").trim() || "main";
  const lower = trimmed.toLowerCase();

  if (lower.startsWith("mailto:")) {
    return kind === "link" ? trimmed : "";
  }

  if (lower.startsWith("http://") || lower.startsWith("https://")) {
    if (kind === "image") {
      const blobPrefix = `https://github.com/${owner}/${repo}/blob/`;
      if (trimmed.startsWith(blobPrefix) && !/[?&]raw=true\b/i.test(trimmed)) {
        const sep = trimmed.includes("?") ? "&" : "?";
        return `${trimmed}${sep}raw=true`;
      }
    }
    return trimmed;
  }

  if (trimmed.startsWith("//")) {
    return `https:${trimmed}`;
  }

  // Keep suffix query/hash (if any) when resolving relative repo paths.
  const suffixMatch = trimmed.match(/([?#].*)$/);
  const suffix = suffixMatch ? suffixMatch[1] : "";
  const normalized = normalizePathSegments(trimmed);
  if (!normalized) return "";

  if (kind === "image") {
    return `https://raw.githubusercontent.com/${owner}/${repo}/${branch}/${normalized}${suffix}`;
  }
  return `https://github.com/${owner}/${repo}/blob/${branch}/${normalized}${suffix}`;
}

/**
 * Fetch repository README with Raw CDN first (README.md -> readme.md)
 * and GitHub REST API raw fallback only on 404.
 */
export async function fetchReadmeContent(
  owner: string,
  repo: string,
  defaultBranch: string,
  signal?: AbortSignal
): Promise<ReadmeFetchResult | null> {
  const branch = (defaultBranch || "main").trim() || "main";
  const rawUrls = [
    `https://raw.githubusercontent.com/${owner}/${repo}/${branch}/README.md`,
    `https://raw.githubusercontent.com/${owner}/${repo}/${branch}/readme.md`,
  ];

  let allNotFound = true;
  for (const url of rawUrls) {
    const resp = await fetch(url, { signal });
    if (resp.ok) {
      return { content: await resp.text(), sourceUrl: url };
    }
    if (resp.status !== 404) {
      allNotFound = false;
      throw new Error(`加载 README 失败（HTTP ${resp.status}）`);
    }
  }

  if (!allNotFound) {
    return null;
  }

  const apiUrl = `https://api.github.com/repos/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/readme`;
  const apiResp = await fetch(apiUrl, {
    headers: {
      Accept: "application/vnd.github.raw+json",
    },
    signal,
  });

  if (apiResp.status === 404) {
    return null;
  }
  if (!apiResp.ok) {
    throw new Error(`通过 GitHub API 回退加载 README 失败（HTTP ${apiResp.status}）`);
  }
  return { content: await apiResp.text(), sourceUrl: apiUrl };
}
