import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchReadmeContent, resolveRepoRelativeUrl } from "../api/readme";
import { RepoDetail } from "../pages/RepoDetail";
import { TrendingList } from "../pages/TrendingList";
import type { RepoDetailResponse, TrendingListResponse } from "../types";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("README utilities", () => {
  it("rewrites relative image/link URLs and blocks unsafe protocols", () => {
    expect(
      resolveRepoRelativeUrl(
        "./assets/demo.png",
        "acme",
        "alpha",
        "develop",
        "image"
      )
    ).toBe(
      "https://raw.githubusercontent.com/acme/alpha/develop/assets/demo.png"
    );

    expect(
      resolveRepoRelativeUrl("docs/guide.md", "acme", "alpha", "main", "link")
    ).toBe("https://github.com/acme/alpha/blob/main/docs/guide.md");

    expect(
      resolveRepoRelativeUrl(
        "https://github.com/acme/alpha/blob/main/img/pic.png",
        "acme",
        "alpha",
        "main",
        "image"
      )
    ).toBe("https://github.com/acme/alpha/blob/main/img/pic.png?raw=true");

    expect(
      resolveRepoRelativeUrl(
        "javascript:alert(1)",
        "acme",
        "alpha",
        "main",
        "link"
      )
    ).toBe("");
    expect(
      resolveRepoRelativeUrl(
        "data:text/html,<script>alert(1)</script>",
        "acme",
        "alpha",
        "main",
        "image"
      )
    ).toBe("");
  });

  it("fetches README with Raw CDN first and REST API fallback on 404", async () => {
    const mockFetch = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response("Not found", { status: 404 }))
      .mockResolvedValueOnce(new Response("Not found", { status: 404 }))
      .mockResolvedValueOnce(new Response("# API Fallback", { status: 200 }));

    const result = await fetchReadmeContent("acme", "beta", "master");
    expect(result?.content).toBe("# API Fallback");
    expect(mockFetch).toHaveBeenCalledTimes(3);
    expect(mockFetch.mock.calls[0][0]).toBe(
      "https://raw.githubusercontent.com/acme/beta/master/README.md"
    );
    expect(mockFetch.mock.calls[1][0]).toBe(
      "https://raw.githubusercontent.com/acme/beta/master/readme.md"
    );
    expect(mockFetch.mock.calls[2][0]).toBe(
      "https://api.github.com/repos/acme/beta/readme"
    );
  });
});

describe("TrendingList page", () => {
  it("renders merged items, prefers Chinese AI summary, and shows new badge", async () => {
    const trendingPayload: TrendingListResponse = {
      date: "2026-12-21",
      db_ready: true,
      total: 1,
      items: [
        {
          repo_full_name: "acme/alpha",
          name: "alpha",
          owner: "acme",
          url: "https://github.com/acme/alpha",
          homepage: null,
          description: "English fallback description",
          language: "Python",
          rank: 1,
          stars_total: 1200,
          stars_today: 300,
          forks: 50,
          open_issues: 5,
          license: "MIT",
          topics: ["ai"],
          default_branch: "main",
          first_seen_date: "2026-12-21",
          last_seen_date: "2026-12-21",
          snapshot_date: "2026-12-21",
          is_new: true,
          status: "unread",
          custom_tags: ["#工作可用"],
          has_notes: false,
          ai_summary_zh: "高效的中文项目速览。支持本地部署。",
          ai_summary_short: "高效的中文项目速览。",
          has_ai_summary: true,
        },
      ],
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/dates") {
        return new Response(JSON.stringify(["2026-12-21"]), { status: 200 });
      }
      if (url === "/api/languages") {
        return new Response(JSON.stringify(["Python"]), { status: 200 });
      }
      if (url.startsWith("/api/trending/summarize-batch/status")) {
        return new Response(
          JSON.stringify({
            state: "idle",
            already_running: false,
            date: null,
            total: 0,
            completed: 0,
            succeeded: 0,
            failed: 0,
            current_repo: null,
            errors: [],
            started_at: null,
            finished_at: null,
            message: null,
          }),
          { status: 200 }
        );
      }
      if (url.startsWith("/api/trending")) {
        return new Response(JSON.stringify(trendingPayload), { status: 200 });
      }
      return new Response("Not found", { status: 404 });
    });

    render(
      <MemoryRouter>
        <TrendingList />
      </MemoryRouter>
    );

    expect(await screen.findByText("高效的中文项目速览。")).toBeInTheDocument();
    expect(
      screen.queryByText("English fallback description")
    ).not.toBeInTheDocument();
    expect(screen.getByText("新上榜")).toBeInTheDocument();
    expect(screen.getByText("#工作可用")).toBeInTheDocument();
    expect(screen.getByText("+300 今日新增")).toBeInTheDocument();
  });
});

describe("RepoDetail page", () => {
  it("renders all 5 modules, updates status, and lazy-loads README on expand", async () => {
    const detailPayload: RepoDetailResponse = {
      repo: {
        repo_full_name: "acme/alpha",
        name: "alpha",
        owner: "acme",
        url: "https://github.com/acme/alpha",
        homepage: "https://alpha.dev",
        description: "Workflow engine",
        language: "Python",
        stars: 1200,
        forks: 80,
        open_issues: 10,
        license: "MIT",
        topics: ["python", "workflow"],
        repo_created_at: "2026-01-01T00:00:00Z",
        last_pushed_at: "2026-12-20T00:00:00Z",
        latest_release: "v1.0.0",
        default_branch: "main",
        first_seen_date: "2026-12-20",
        last_seen_date: "2026-12-21",
        updated_at: "2026-12-21T10:00:00+08:00",
      },
      stats: {
        first_seen_date: "2026-12-20",
        total_days: 2,
        best_rank: 1,
      },
      snapshots: [
        {
          snapshot_date: "2026-12-20",
          rank: 1,
          stars_total: 1000,
          stars_today: 200,
          language_filter: "all",
        },
        {
          snapshot_date: "2026-12-21",
          rank: 2,
          stars_total: 1200,
          stars_today: 200,
          language_filter: "all",
        },
      ],
      user_meta: {
        repo_full_name: "acme/alpha",
        status: "unread",
        custom_tags: [],
        notes_markdown: "",
        updated_at: null,
      },
      ai_summary: {
        repo_full_name: "acme/alpha",
        ai_summary_zh: "用于任务编排的轻量工具。",
        ai_features: ["配置简单", "可扩展性强"],
        ai_tech_stack: "Python",
        model_name: "qwen2.5:7b",
        generated_at: "2026-12-21T11:00:00+08:00",
      },
    };

    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input, init) => {
        const url = String(input);
        if (url === "/api/repos/acme/alpha") {
          return new Response(JSON.stringify(detailPayload), { status: 200 });
        }
        if (url === "/api/repos/acme/alpha/note" && init?.method === "PUT") {
          const body = JSON.parse(String(init.body));
          return new Response(
            JSON.stringify({
              repo_full_name: "acme/alpha",
              ...body,
              updated_at: "2026-12-21T11:30:00+08:00",
            }),
            { status: 200 }
          );
        }
        if (url === "https://raw.githubusercontent.com/acme/alpha/main/README.md") {
          return new Response("# Alpha Docs\n\n![logo](./logo.png)", {
            status: 200,
          });
        }
        return new Response("Not found", { status: 404 });
      });

    render(
      <MemoryRouter initialEntries={["/repos/acme/alpha"]}>
        <Routes>
          <Route path="/repos/:owner/:repo" element={<RepoDetail />} />
        </Routes>
      </MemoryRouter>
    );

    expect(
      await screen.findByText("用于任务编排的轻量工具。")
    ).toBeInTheDocument();
    expect(screen.getByText("榜单与增长趋势")).toBeInTheDocument();
    expect(screen.getByText("项目基础元数据")).toBeInTheDocument();
    expect(screen.getByText("个人笔记与状态管理")).toBeInTheDocument();
    expect(screen.getByText("README 实时预览（按需加载）")).toBeInTheDocument();

    // Update status triggers PUT /api/repos/acme/alpha/note
    fireEvent.click(screen.getByRole("button", { name: "待试用" }));
    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledWith(
        "/api/repos/acme/alpha/note",
        expect.objectContaining({ method: "PUT" })
      );
    });

    // README is not fetched until <details> is opened
    const rawReadmeUrl =
      "https://raw.githubusercontent.com/acme/alpha/main/README.md";
    expect(fetchSpy).not.toHaveBeenCalledWith(rawReadmeUrl, expect.anything());

    const detailsEl = screen
      .getByText("README 实时预览（按需加载）")
      .closest("details");
    expect(detailsEl).not.toBeNull();
    detailsEl!.open = true;
    fireEvent(detailsEl!, new Event("toggle"));

    expect(await screen.findByText("Alpha Docs")).toBeInTheDocument();
    const img = screen.getByAltText("logo");
    expect(img).toHaveAttribute(
      "src",
      "https://raw.githubusercontent.com/acme/alpha/main/logo.png"
    );
  });
});
