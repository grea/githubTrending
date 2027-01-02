import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchReadmeContent, resolveRepoRelativeUrl } from "../api/readme";
import { CategoryBrowse } from "../pages/CategoryBrowse";
import { CustomRepos } from "../pages/CustomRepos";
import { RepoDetail } from "../pages/RepoDetail";
import { TrendingList } from "../pages/TrendingList";
import type {
  CatalogRepoItem,
  CustomRepoItem,
  RepoDetailResponse,
  TrendingListResponse,
} from "../types";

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
    const titleLink = screen.getByRole("link", { name: /acme\s*\/\s*alpha/i });
    expect(titleLink).toHaveAttribute("href", "https://github.com/acme/alpha");
    expect(titleLink).toHaveAttribute("target", "_blank");
    expect(screen.getByText("榜单与增长趋势")).toBeInTheDocument();
    expect(screen.getByText("项目基础元数据")).toBeInTheDocument();
    expect(screen.getByText("个人笔记与状态管理")).toBeInTheDocument();
    expect(screen.getByText("README 实时预览（按需加载）")).toBeInTheDocument();

    // Update status triggers PUT /api/repos/acme/alpha/note without overwriting category
    fireEvent.click(screen.getByRole("button", { name: "待试用" }));
    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledWith(
        "/api/repos/acme/alpha/note",
        expect.objectContaining({ method: "PUT" })
      );
    });
    const notePutCall = fetchSpy.mock.calls.find(
      ([u, opts]) =>
        String(u) === "/api/repos/acme/alpha/note" &&
        (opts as RequestInit | undefined)?.method === "PUT"
    );
    expect(notePutCall).toBeDefined();
    const notePutPayload = JSON.parse(
      String((notePutCall![1] as RequestInit).body)
    ) as Record<string, unknown>;
    expect("category" in notePutPayload).toBe(false);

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

  it("renders custom-only repo detail with manual badge and overview", async () => {
    const customDetail: RepoDetailResponse = {
      repo: {
        repo_full_name: "astral-sh/uv",
        name: "uv",
        owner: "astral-sh",
        url: "https://github.com/astral-sh/uv",
        homepage: null,
        description: "Fast Python package manager",
        language: "Rust",
        stars: 42000,
        forks: 1200,
        open_issues: 300,
        license: "MIT",
        topics: ["rust", "python"],
        repo_created_at: "2023-10-01T00:00:00Z",
        last_pushed_at: "2026-12-27T00:00:00Z",
        latest_release: "0.5.10",
        default_branch: "main",
        first_seen_date: "2026-12-28",
        last_seen_date: "2026-12-28",
        updated_at: "2026-12-28T10:00:00+08:00",
      },
      stats: {
        first_seen_date: "2026-12-28",
        total_days: 0,
        best_rank: null,
      },
      snapshots: [],
      user_meta: {
        repo_full_name: "astral-sh/uv",
        status: "to_try",
        custom_tags: ["#工具"],
        notes_markdown: "",
        updated_at: "2026-12-28T10:00:00+08:00",
      },
      ai_summary: null,
      is_custom: true,
      added_at: "2026-12-28T10:00:00+08:00",
    };

    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(customDetail), { status: 200 })
    );

    render(
      <MemoryRouter initialEntries={["/repos/astral-sh/uv"]}>
        <Routes>
          <Route path="/repos/:owner/:repo" element={<RepoDetail />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText("手动收藏概况")).toBeInTheDocument();
    expect(screen.getByText("手动收藏")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "返回手动收藏" })).toHaveAttribute(
      "href",
      "/custom"
    );
    expect(screen.getByText("42,000")).toBeInTheDocument();
  });
});

describe("CustomRepos page", () => {
  it("adds, refreshes, and removes manually tracked repositories", async () => {
    const uvItem: CustomRepoItem = {
      repo_full_name: "astral-sh/uv",
      name: "uv",
      owner: "astral-sh",
      url: "https://github.com/astral-sh/uv",
      homepage: null,
      description: "Fast Python package manager",
      language: "Rust",
      stars: 42000,
      forks: 1200,
      open_issues: 300,
      license: "MIT",
      topics: ["rust"],
      default_branch: "main",
      added_at: "2026-12-28T10:00:00+08:00",
      updated_at: "2026-12-28T10:00:00+08:00",
      status: "to_try",
      custom_tags: [],
      has_notes: false,
      ai_summary_zh: null,
      ai_summary_short: null,
      has_ai_summary: false,
    };

    let storedItems: CustomRepoItem[] = [];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.startsWith("/api/custom-repos") && (!init?.method || init.method === "GET")) {
        return new Response(
          JSON.stringify({
            total: storedItems.length,
            languages: storedItems.length ? ["Rust"] : [],
            items: storedItems,
          }),
          { status: 200 }
        );
      }
      if (url === "/api/custom-repos" && init?.method === "POST") {
        storedItems = [uvItem];
        return new Response(
          JSON.stringify({
            created: true,
            message: "已添加 astral-sh/uv 到手动收藏",
            item: uvItem,
          }),
          { status: 200 }
        );
      }
      if (url === "/api/custom-repos/astral-sh/uv/refresh" && init?.method === "POST") {
        const refreshed = { ...uvItem, stars: 43000 };
        storedItems = [refreshed];
        return new Response(JSON.stringify(refreshed), { status: 200 });
      }
      if (url === "/api/custom-repos/astral-sh/uv" && init?.method === "DELETE") {
        storedItems = [];
        return new Response(
          JSON.stringify({ deleted: true, repo_full_name: "astral-sh/uv" }),
          { status: 200 }
        );
      }
      return new Response("Not found", { status: 404 });
    });

    render(
      <MemoryRouter initialEntries={["/custom"]}>
        <Routes>
          <Route path="/custom" element={<CustomRepos />} />
        </Routes>
      </MemoryRouter>
    );

    expect(
      await screen.findByText("还没有手动收藏的项目")
    ).toBeInTheDocument();

    // Submit empty input shows validation error
    fireEvent.click(screen.getByRole("button", { name: "添加项目" }));
    expect(
      screen.getByText("请输入 GitHub 仓库链接或 owner/repo。")
    ).toBeInTheDocument();

    // Add repo via URL
    fireEvent.change(screen.getByLabelText(/仓库链接或 owner\/repo/), {
      target: { value: "https://github.com/astral-sh/uv" },
    });
    fireEvent.change(screen.getByLabelText("初始状态"), {
      target: { value: "to_try" },
    });
    fireEvent.click(screen.getByRole("button", { name: "添加项目" }));

    expect(
      await screen.findByText("已添加 astral-sh/uv 到手动收藏")
    ).toBeInTheDocument();
    expect(screen.getByText("Fast Python package manager")).toBeInTheDocument();
    expect(screen.getByText("42,000")).toBeInTheDocument();

    // Refresh repo metadata
    fireEvent.click(
      screen.getByRole("button", { name: "刷新 astral-sh/uv 仓库信息" })
    );
    expect(await screen.findByText("43,000")).toBeInTheDocument();

    // Remove repo via confirmation dialog
    fireEvent.click(
      screen.getByRole("button", { name: "从手动收藏移除 astral-sh/uv" })
    );
    const dialog = screen
      .getByText("确认移除该项目？")
      .closest("dialog") as HTMLDialogElement;
    expect(dialog).not.toBeNull();
    dialog.returnValue = "confirm";
    fireEvent(dialog, new Event("close"));

    expect(
      await screen.findByText("已将 astral-sh/uv 从手动收藏移除")
    ).toBeInTheDocument();
    expect(
      await screen.findByText("还没有手动收藏的项目")
    ).toBeInTheDocument();
  });
});

describe("Categories, polling stability, and similar repos", () => {
  it("does not re-poll batch status endpoints when changing filters on TrendingList", async () => {
    let classifyStatusCalls = 0;
    let summarizeStatusCalls = 0;

    const trendingPayload: TrendingListResponse = {
      date: "2026-12-21",
      db_ready: true,
      total: 1,
      category_counts: { ai_agent: 1 },
      items: [
        {
          repo_full_name: "acme/agent-x",
          name: "agent-x",
          owner: "acme",
          url: "https://github.com/acme/agent-x",
          homepage: null,
          description: "Agent framework",
          language: "Python",
          rank: 1,
          stars_total: 2000,
          stars_today: 100,
          forks: 50,
          open_issues: 5,
          license: "MIT",
          topics: ["ai-agents"],
          default_branch: "main",
          first_seen_date: "2026-12-21",
          last_seen_date: "2026-12-21",
          snapshot_date: "2026-12-21",
          is_new: false,
          status: "unread",
          custom_tags: [],
          has_notes: false,
          ai_summary_zh: null,
          ai_summary_short: null,
          has_ai_summary: false,
          category: "ai_agent",
          category_source: "embedding",
          category_score: 0.91,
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
      if (url === "/api/categories") {
        return new Response(
          JSON.stringify([
            { key: "ai_agent", label: "AI / Agent / LLM", description: "Agents" },
          ]),
          { status: 200 }
        );
      }
      if (url.startsWith("/api/classify/batch/status")) {
        classifyStatusCalls += 1;
        return new Response(
          JSON.stringify({
            state: "idle",
            already_running: false,
            scope: "all",
            total: 0,
            completed: 0,
            embedded: 0,
            classified_embedding: 0,
            classified_llm: 0,
            classified_rule: 0,
            skipped_manual: 0,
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
      if (url.startsWith("/api/trending/summarize-batch/status")) {
        summarizeStatusCalls += 1;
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

    expect(await screen.findByText("Agent framework")).toBeInTheDocument();
    expect(classifyStatusCalls).toBe(1);
    expect(summarizeStatusCalls).toBe(1);

    // Click category chip filter and change status filter -> should NOT re-fetch batch status
    fireEvent.click(screen.getByRole("button", { name: /AI \/ Agent \/ LLM/ }));
    fireEvent.change(screen.getByLabelText("个人状态"), {
      target: { value: "unread" },
    });

    await waitFor(() => {
      expect(screen.getByText("Agent framework")).toBeInTheDocument();
    });
    expect(classifyStatusCalls).toBe(1);
    expect(summarizeStatusCalls).toBe(1);
  });

  it("auto-selects first non-empty category on CategoryBrowse, lists all categories, and switches on click", async () => {
    const categories = [
      { key: "voice_audio", label: "语音 / 音频", description: "TTS 与音频" },
      { key: "video_media", label: "视频 / 图像 / 设计", description: "视频与图像" },
      { key: "ai_agent", label: "AI / Agent / LLM", description: "大模型与智能体" },
    ];
    const allItems: CatalogRepoItem[] = [
      {
        repo_full_name: "acme/agent-pro",
        name: "agent-pro",
        owner: "acme",
        url: "https://github.com/acme/agent-pro",
        homepage: null,
        description: "Multi-agent orchestrator",
        language: "Python",
        stars: 9000,
        forks: 300,
        open_issues: 10,
        license: "MIT",
        topics: ["ai-agents"],
        default_branch: "main",
        first_seen_date: "2026-12-20",
        last_seen_date: "2026-12-21",
        added_at: null,
        updated_at: "2026-12-21T10:00:00+08:00",
        is_trending: true,
        is_custom: false,
        status: "unread",
        custom_tags: [],
        has_notes: false,
        ai_summary_zh: null,
        ai_summary_short: null,
        has_ai_summary: false,
        category: "ai_agent",
        category_source: "embedding",
        category_score: 0.9,
      },
      {
        repo_full_name: "acme/video-gen",
        name: "video-gen",
        owner: "acme",
        url: "https://github.com/acme/video-gen",
        homepage: null,
        description: "AI video generator",
        language: "TypeScript",
        stars: 4500,
        forks: 120,
        open_issues: 4,
        license: "MIT",
        topics: ["ai-video"],
        default_branch: "main",
        first_seen_date: "2026-12-19",
        last_seen_date: null,
        added_at: "2026-12-19T10:00:00+08:00",
        updated_at: "2026-12-19T10:00:00+08:00",
        is_trending: false,
        is_custom: true,
        status: "to_try",
        custom_tags: [],
        has_notes: false,
        ai_summary_zh: null,
        ai_summary_short: null,
        has_ai_summary: false,
        category: "video_media",
        category_source: "manual",
        category_score: null,
      },
    ];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/categories") {
        return new Response(JSON.stringify(categories), { status: 200 });
      }
      if (url.startsWith("/api/classify/batch/status")) {
        return new Response(
          JSON.stringify({
            state: "idle",
            already_running: false,
            scope: "all",
            total: 0,
            completed: 0,
            embedded: 0,
            classified_embedding: 0,
            classified_llm: 0,
            classified_rule: 0,
            skipped_manual: 0,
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
      if (url.startsWith("/api/repos")) {
        const parsed = new URL(url, "http://localhost");
        const cat = parsed.searchParams.get("category");
        const filtered =
          !cat || cat === "all"
            ? allItems
            : allItems.filter((it) => it.category === cat);
        return new Response(
          JSON.stringify({
            total: filtered.length,
            db_ready: true,
            languages: ["Python", "TypeScript"],
            category_counts: { video_media: 1, ai_agent: 1 },
            items: filtered,
          }),
          { status: 200 }
        );
      }
      return new Response("Not found", { status: 404 });
    });

    render(
      <MemoryRouter initialEntries={["/categories"]}>
        <Routes>
          <Route path="/categories" element={<CategoryBrowse />} />
        </Routes>
      </MemoryRouter>
    );

    // voice_audio has 0 items, so video_media (first non-empty) is auto-selected
    expect(await screen.findByText("AI video generator")).toBeInTheDocument();
    expect(screen.queryByText("Multi-agent orchestrator")).not.toBeInTheDocument();

    // All 3 categories (including 0-count voice_audio) are rendered
    const voiceBtn = screen.getByRole("button", { name: /语音 \/ 音频/ });
    const videoBtn = screen.getByRole("button", { name: /视频 \/ 图像 \/ 设计/ });
    const aiBtn = screen.getByRole("button", { name: /AI \/ Agent \/ LLM/ });
    expect(voiceBtn).toBeInTheDocument();
    expect(videoBtn).toHaveAttribute("aria-pressed", "true");

    // Click AI / Agent / LLM -> displays its project
    fireEvent.click(aiBtn);
    expect(await screen.findByText("Multi-agent orchestrator")).toBeInTheDocument();
    expect(screen.queryByText("AI video generator")).not.toBeInTheDocument();
    expect(aiBtn).toHaveAttribute("aria-pressed", "true");

    // Click empty category -> shows empty state
    fireEvent.click(voiceBtn);
    expect(
      await screen.findByText("「语音 / 音频」下暂时还没有项目。")
    ).toBeInTheDocument();
  });
});
