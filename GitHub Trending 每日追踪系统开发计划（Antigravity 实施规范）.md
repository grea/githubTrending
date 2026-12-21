# **GitHub Trending 每日追踪系统开发计划（Antigravity 实施规范）**

# **1\. 项目概述与核心目标**

构建一个"云端定时抓取 \+ 本地同步查看 \+ 个人项目评估"的每日 GitHub Trending 追踪系统。核心设计原则：

* **零冲突同步架构**：云端爬取的只读数据与本地个人笔记分别存储在两个独立的 SQLite 数据库中，彻底避免 `git pull` 时的数据库二进制冲突。  
* **高信息密度详情页**：除基础榜单信息外，结合 AI 中文速览、本地历史增长曲线与个人状态管理，提供高于原生 GitHub 页面的筛选与评估效率。  
* **轻量化存储**：不在 SQLite 中存储 README 全文，前端详情页按需实时拉取并渲染，控制仓库体积。

# **2\. 系统架构与数据流**

1. **云端抓取层（GitHub Actions）**：  
   * 每日定时触发（如 UTC 01:00 / 北京时间 09:00），支持手动触发（`workflow_dispatch`），并在 `.github/workflows/daily_fetch.yml` 中显式声明 `permissions: contents: write`。  
   * 抓取 `https://github.com/trending?since=daily` 页面，解析当日上榜仓库；`snapshot_date` 时区统一为 `Asia/Shanghai`（可通过 `TZ` 环境变量配置）。  
   * 调用 GitHub REST API 补全仓库元数据（Homepage、Forks、Open Issues、最近 Commit、最新 Release、开源协议、Topics、创建时间）；单仓库 API 返回 404 或限流失败时降级保留 HTML 解析的基础字段及库内已有元数据，不中断整批任务。  
   * 更新 `data/trending.db` 后先执行 `git pull --rebase` 再自动 `git commit & push` 回仓库（云端只负责抓取与元数据补全，无需配置任何大模型密钥）。  
2. **本地同步层**：  
   * 本地通过启动脚本或页面"同步数据"按钮执行 `git pull --ff-only`，拉取最新的 `data/trending.db`；若分支分叉导致无法快进合并，则返回清晰的 Git 错误信息提示手动处理，不做自动合并。  
   * 本地个人数据与本地生成的 AI 摘要均写入 `local/user_notes.db`（已加入 `.gitignore`，不参与 Git 同步）。  
3. **本地 Web 应用层**：  
   * 后端（FastAPI）以按请求短连接只读 URI 模式（`?mode=ro`）读取 `data/trending.db`（文件尚不存在时优雅返回空数据，避免 HTTP 500），同时连接 `local/user_notes.db`（读写模式），在应用层聚合返回接口数据。  
   * 后端（FastAPI）负责对接本地 AI 服务（OpenAI 兼容接口），支持**详情页按需生成**与**列表页手动批量生成**中文速览并缓存到本地库。  
   * 前端（React \+ Vite \+ Tailwind CSS）提供"每日榜单列表页"与"单项目详情页"。

# **3\. 推荐技术栈**

| 模块 | 选型 | 说明 |
| :---- | :---- | :---- |
| 抓取与数据处理 | Python 3.11+, `httpx`, `beautifulsoup4` | 稳定解析 HTML，异步/同步调用 GitHub REST API |
| AI 摘要生成 | OpenAI 兼容 SDK（`openai`） | 本地后端通过环境变量配置 `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL`，直连本地 OpenAI 兼容服务（如 Ollama `http://localhost:11434/v1`、LM Studio、vLLM 等） |
| 数据存储 | SQLite 3（双库分离） | `data/trending.db`（云端写/本地读，不含 AI 摘要）+ `local/user_notes.db`（纯本地读写，存个人笔记与 AI 摘要缓存） |
| 定时调度 | GitHub Actions | 免费、免本地开机，支持 Cron 与手动触发 |
| 本地后端 | FastAPI \+ Uvicorn | 与抓取脚本共享 Python 生态，接口开发极简 |
| 本地前端 | React 18 \+ Vite \+ Tailwind CSS | 搭配 `recharts`（Star 增长折线图）与 `react-markdown`（README 及笔记渲染） |

# **4\. 项目目录结构规范**

```
github-trending-tracker/
├── .github/
│   └── workflows/
│       └── daily_fetch.yml      # 每日定时抓取并提交 data/trending.db
├── data/
│   └── trending.db              # [Git 托管] 云端抓取的只读主数据库
├── local/
│   └── user_notes.db            # [.gitignore 忽略] 纯本地个人笔记、状态与 AI 摘要缓存数据库
├── scraper/
│   ├── __init__.py
│   ├── db.py                    # trending.db 建表与写入封装
│   ├── trending_parser.py       # GitHub Trending 页面抓取与解析
│   ├── github_api.py            # GitHub REST API 元数据补全
│   └── main.py                  # 抓取主入口脚本
├── backend/
│   ├── __init__.py
│   ├── db.py                    # 双 SQLite 连接管理（只读主库 + 读写本地库）
│   ├── ai_summarizer.py         # README 拉取与本地大模型中文摘要生成
│   ├── schemas.py               # Pydantic 请求/响应模型
│   └── main.py                  # FastAPI 应用入口与路由
├── frontend/
│   ├── src/
│   │   ├── api/                 # 后端接口封装
│   │   ├── components/          # 列表卡片、趋势折线图、笔记编辑器、README 预览等
│   │   ├── pages/
│   │   │   ├── TrendingList.tsx # 每日 Trending 列表页
│   │   │   └── RepoDetail.tsx   # 单项目详情页
│   │   └── App.tsx
│   ├── package.json
│   └── vite.config.ts
├── scripts/
│   └── start_local.sh           # 一键 git pull 并启动前后端服务
├── requirements.txt
├── .env.example
└── .gitignore                   # 必须包含 local/user_notes.db、.env、__pycache__、node_modules
```

# **5\. 数据库设计（双 SQLite 防冲突方案）**

## **5.1 云端只读主库：`data/trending.db`**

写入时强制使用 `PRAGMA journal_mode=DELETE;`（禁用 WAL，避免产生 `-wal` / `-shm` 临时文件，确保单文件原子提交）与 `PRAGMA foreign_keys=ON;`。包含两张核心表（保留 `daily_snapshots.language_filter DEFAULT 'all'` 以便后续扩展分语言榜单）：

**表 1：`repos`（项目基础信息与元数据，按仓库唯一去重）**

```
CREATE TABLE IF NOT EXISTS repos (
    repo_full_name TEXT PRIMARY KEY,       -- 如 "owner/repo"
    name TEXT NOT NULL,
    owner TEXT NOT NULL,
    url TEXT NOT NULL,
    homepage TEXT,
    description TEXT,
    language TEXT,
    stars INTEGER DEFAULT 0,
    forks INTEGER DEFAULT 0,
    open_issues INTEGER DEFAULT 0,
    license TEXT,
    topics TEXT DEFAULT '[]',              -- JSON 数组字符串
    repo_created_at TEXT,                  -- ISO 8601
    last_pushed_at TEXT,                   -- 最近一次 Commit 时间
    latest_release TEXT,                   -- 最新 Release tag
    default_branch TEXT DEFAULT 'main',    -- 用于前端拼接 raw README URL
    first_seen_date TEXT NOT NULL,         -- 首次上榜日期 YYYY-MM-DD
    last_seen_date TEXT NOT NULL,          -- 最近上榜日期 YYYY-MM-DD
    updated_at TEXT NOT NULL
);
```

**表 2：`daily_snapshots`（每日榜单快照，用于计算上榜天数、最高排名与增长曲线）**

```
CREATE TABLE IF NOT EXISTS daily_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_date TEXT NOT NULL,           -- YYYY-MM-DD
    repo_full_name TEXT NOT NULL,
    rank INTEGER NOT NULL,                 -- 当日榜单排名（从 1 开始）
    stars_total INTEGER NOT NULL,          -- 当日总 Star 数
    stars_today INTEGER NOT NULL,          -- 当日新增 Star 数
    language_filter TEXT DEFAULT 'all',    -- 抓取时的语言维度，默认 'all'
    FOREIGN KEY (repo_full_name) REFERENCES repos(repo_full_name),
    UNIQUE(snapshot_date, repo_full_name, language_filter)
);
CREATE INDEX IF NOT EXISTS idx_snapshots_date ON daily_snapshots(snapshot_date);
CREATE INDEX IF NOT EXISTS idx_snapshots_repo ON daily_snapshots(repo_full_name);
```

## **5.2 纯本地个人库：`local/user_notes.db`**

后端首次启动或首次写入时自动初始化，不提交到 Git。`user_repo_meta` 采用懒创建策略：仅当用户编辑状态/标签/备注时写入记录；在双库合并与 `status` 筛选时，**未记录的仓库必须默认视作 `status = 'unread'`、`custom_tags = []`、`notes_markdown = ''`**。

**表 3：`user_repo_meta`（个人状态、标签与笔记）**

```
CREATE TABLE IF NOT EXISTS user_repo_meta (
    repo_full_name TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'unread', -- 枚举: unread | read | to_try | archived
    custom_tags TEXT DEFAULT '[]',         -- JSON 数组，如 ["#工作可用", "#灵感参考"]
    notes_markdown TEXT DEFAULT '',        -- 个人 Markdown 备注
    updated_at TEXT NOT NULL
);
```

**表 4：`repo_ai_summaries`（本地 AI 摘要缓存）**

```sql
CREATE TABLE IF NOT EXISTS repo_ai_summaries (
    repo_full_name TEXT PRIMARY KEY,
    ai_summary_zh TEXT NOT NULL,           -- 2~3 句中文核心定位
    ai_features TEXT DEFAULT '[]',         -- JSON 数组：3~5 条核心特性/适用场景
    ai_tech_stack TEXT,                    -- 技术栈与部署方式简述
    model_name TEXT,                       -- 生成时使用的本地模型名称
    generated_at TEXT NOT NULL
);
```

# **6\. 核心功能模块与接口规范**

## **6.1 云端抓取流水线（`scraper/main.py`）**

1. 请求 `https://github.com/trending?since=daily`（一期默认仅抓取总榜，`language_filter='all'`；后续可扩展额外语言列表），解析每条项目的 `repo_full_name`、`description`、`language`、`stars_total`、`stars_today` 与 `rank`。  
2. `snapshot_date` 统一使用 `Asia/Shanghai` 时区（可通过 `TZ` 环境变量配置，避免北京时间 00:00–08:00 调试时与 UTC 日期错位）。  
3. 对每个项目调用 GitHub REST API：  
   * `GET /repos/{owner}/{repo}` 获取 `homepage`、`forks_count`、`open_issues_count`、`license.spdx_id`、`topics`、`created_at`、`pushed_at`、`default_branch`。  
   * `GET /repos/{owner}/{repo}/releases/latest` 获取最新 Release `tag_name`（404 时置空）。  
   * 使用 `GITHUB_TOKEN` 请求头提升速率限制；单项目请求返回 404/限流/异常时捕获并降级保留 HTML 基础信息，不中断整批抓取。  
4. 写入 `repos`（UPSERT，保留最早 `first_seen_date`，更新最新 `last_seen_date`，并对可空补全字段使用 `COALESCE` 防止降级覆盖已有元数据）和 `daily_snapshots`（`ON CONFLICT ... DO UPDATE`），云端流程彻底剥离 AI 依赖。

## **6.2 后端 REST API（`backend/main.py`）**

| 方法与路径 | 说明 | 核心参数 / 返回 |
| :---- | :---- | :---- |
| `GET /api/dates` | 获取已有快照的所有日期列表（倒序） | 返回 `string[]`（如 `["2026-12-20", ...]`） |
| `GET /api/languages` | 获取当前库中出现过的所有编程语言 | 返回 `string[]` |
| `GET /api/trending` | 获取指定日期的 Trending 列表（合并本地个人状态与已缓存的 AI 摘要首句） | Query: `date`, `language`, `status`, `only_new`(bool), `q`(搜索词)；查询显式约束 `daily_snapshots.language_filter = 'all'` 并按 `repos.language` 筛选语言；`user_repo_meta` 缺失记录默认视作 `status = 'unread'`；搜索词 `q` 同时匹配仓库名、简介、Topics、自定义标签与已缓存中文 AI 摘要；`trending.db` 缺失时返回空列表 |
| `GET /api/repos/{owner}/{repo}` | 获取单个项目完整详情 | 返回 `repo` 全量字段 \+ 榜单统计（`first_seen_date`、`total_days`、`best_rank`）+ 历史快照数组（用于折线图）+ 本地 `user_repo_meta`（缺失时默认 `unread`）+ 本地 `repo_ai_summaries`（若已生成） |
| `PUT /api/repos/{owner}/{repo}/note` | 更新个人状态、自定义标签与备注 | Body: `{ status, custom_tags, notes_markdown }`，写入 `local/user_notes.db` |
| `POST /api/repos/{owner}/{repo}/summarize` | 详情页按需生成（或重新生成）单项目 AI 速览 | 后端按 **Raw CDN 优先 + REST API 兜底** 拉取 README（先试 `raw.githubusercontent.com/{owner}/{repo}/{default_branch}/README.md` 与 `readme.md`，仅 404 时回退 `GET /repos/{owner}/{repo}/readme` 并支持可选 `GITHUB_TOKEN`），截断前 4000\~6000 字符后调用本地 AI 服务（超时默认 90s）。**不强依赖 `response_format`**，改用 Prompt 约束 JSON，先剥离 `<think>...</think>` 推理块再提取最外层 `{...}` 解析；解析失败时降级将清洗后纯文本存入 `ai_summary_zh` |
| `POST /api/trending/summarize-batch` | 列表页手动批量为当日新上榜且未生成摘要的项目生成 AI 速览 | Body: `{ date, only_new: true }`，后台异步队列顺序处理，并维护内存级单任务互斥锁（`idle` / `running`），运行中拒绝重复触发并直接返回当前进度（适用于本地单 worker `uvicorn`）；配套提供 `GET /api/trending/summarize-batch/status` 查询进度 |
| `POST /api/sync` | 触发本地 `git pull --ff-only` 拉取最新 `trending.db` | 执行子进程并返回同步状态与最新可用日期；离线、无远端或分支分叉无法快进合并时返回友好错误信息 |

## **6.3 前端页面设计**

**1\. 每日 Trending 列表页（`TrendingList.tsx`）**

* **顶部工具栏**：日期选择器（默认最新日期）、语言下拉筛选、个人状态筛选（全部/未读/已阅/待试用/已归档）、"仅看今日新上榜"开关、关键词搜索框、"批量生成今日摘要"按钮（并展示生成进度）、"同步最新数据"按钮。  
* **项目列表项**：展示排名、仓库名（`owner/repo`）、新上榜徽章（若 `first_seen_date == snapshot_date`）、简介（优先展示本地已缓存的中文 AI 摘要首句，否则回退英文简介）、编程语言徽章、总 Star 数、今日新增 Star 数、个人状态标签与自定义标签。点击任意项目进入详情页。

**2\. 单项目详情页（`RepoDetail.tsx`）**  
按以下 5 大模块自上而下排布：

1. **AI 速览卡片**：若本地已有缓存则直接高亮展示中文核心定位、核心特性/适用场景要点列表、技术栈与部署方式；若尚未生成，显示"生成 AI 速览"按钮（或进入详情页时自动触发），生成期间展示加载状态，生成后支持点击"重新生成"。  
2. **榜单与增长趋势**：顶部 KPI 卡片展示"首次上榜日期 / 累计上榜天数 / 历史最高排名"；下方使用 Recharts 绘制折线图，支持切换查看"总 Star 变化"与"每日新增 Star"。  
3. **项目基础元数据**：GitHub 仓库直达链接、Homepage 链接、Fork 数、Open Issues 数、最近 Commit 时间、最新 Release 版本、开源协议、Topics 标签、仓库创建时间。  
4. **个人笔记与状态管理**：状态快捷切换按钮组（`未读` / `已阅` / `待试用` / `已归档`）、自定义标签增删组件、支持 Markdown 编辑与预览的个人备注框（带防抖自动保存或手动保存提示）。  
5. **README 实时预览**：页面底部折叠/展开区域，采用 **Raw CDN 优先 + REST API 兜底** 策略——先请求 `https://raw.githubusercontent.com/{owner}/{repo}/{default_branch}/README.md`（失败依次尝试 `readme.md`、`GET https://api.github.com/repos/{owner}/{repo}/readme` with `Accept: application/vnd.github.raw+json`），使用 `react-markdown` \+ `remark-gfm` 渲染，并通过自定义 `img` / `a` 组件将相对路径重写为 `raw.githubusercontent.com` / `github.com` 绝对路径，不占用本地 SQLite 空间。

# **7\. 分阶段开发任务清单（供 Antigravity 按序执行）**

* **Phase 1：项目初始化与数据库层**  
  * 初始化目录结构、`.gitignore`（忽略 `local/user_notes.db` 与 `.env`）、`requirements.txt` 与 `.env.example`。  
  * 编写 `scraper/db.py` 与 `backend/db.py`，完成双 SQLite 自动建表与读写封装，确保 `trending.db` 连接不锁表、不污染本地库。  
* **Phase 2：云端抓取流水线**  
  * 实现 `scraper/trending_parser.py` 解析 GitHub Trending HTML（处理无语言、千分位数字等边界情况）。  
  * 实现 `scraper/github_api.py` 补全元数据与速率限制处理。  
  * 跑通 `python -m scraper.main`，在本地生成首份 `data/trending.db` 并验证数据完整性。  
* **Phase 3：GitHub Actions 自动化配置**  
  * 编写 `.github/workflows/daily_fetch.yml`，配置每日 Cron 调度、Python 环境安装、执行抓取脚本、检测 `data/trending.db` 变更并自动 `git commit && git push`。  
* **Phase 4：本地后端 FastAPI 服务**  
  * 实现第 6.2 节定义的全部 REST 接口，完成双库数据合并、筛选逻辑与 `POST /api/sync`（执行 `git pull`）接口。  
  * 实现 `backend/ai_summarizer.py`（拉取 README 并截断至 4000\~6000 字符、调用本地 OpenAI 兼容服务生成结构化摘要并写入 `repo_ai_summaries`），以及单项目按需生成与后台队列批量生成接口。  
  * 配置 CORS，方便前端本地开发调试。  
* **Phase 5：本地前端 Web 应用**  
  * 使用 Vite 初始化 React \+ TypeScript \+ Tailwind CSS 项目，并在 `vite.config.ts` 配置 `/api` 开发代理指向 `http://127.0.0.1:8000`。  
  * 实现列表页（筛选、搜索、新上榜标识、同步按钮、"批量生成今日摘要"按钮与进度提示）与详情页（5 大核心模块：支持按需触发、加载态与重新生成的 AI 速览卡片、趋势折线图、元数据卡片、个人笔记/状态管理、按需加载 README 渲染与相对路径重写）。  
* **Phase 6：一键启动脚本与端到端验收**  
  * 编写 `scripts/start_local.sh`（可选同步 \+ 启动前检查 `.env` 初始化 \+ 使用 `trap` 清理前后端子进程并启动 FastAPI 与 Vite/构建产物）。  
  * 编写基础测试与 `README.md` 使用说明，验证全流程无报错。

# **8\. 环境变量清单与验收标准**

## **8.1 环境变量（GitHub Secrets & 本地 `.env`）**

* **GitHub Actions Secrets**：无需额外配置大模型密钥，仅使用内置 `${{ secrets.GITHUB_TOKEN }}`。  
* **本地 `.env`（供 FastAPI 后端调用本地 AI 服务与配置运行参数）**：  
  * 必填：`LLM_BASE_URL`（如 `http://localhost:11434/v1`）、`LLM_API_KEY`（本地服务通常可填 `local` 或任意非空值）、`LLM_MODEL`（本地已部署的模型名称）  
  * 可选：`LLM_TIMEOUT`（默认 `90` 秒）、`TZ`（默认 `Asia/Shanghai`）、`TRENDING_DB_PATH`（默认 `data/trending.db`）、`USER_NOTES_DB_PATH`（默认 `local/user_notes.db`）、`GITHUB_TOKEN`（仅用于提高 README REST API 兜底配额，留空也可正常运行）  

## **8.2 验收标准**

1. 运行 `python -m scraper.main` 可成功抓取当日榜单并写入 `data/trending.db`，重复运行同一天不会产生重复快照。  
2. 云端运行 `python -m scraper.main` 无需任何大模型密钥即可完成抓取并更新 `data/trending.db`；本地启动后端后，点击详情页"生成 AI 速览"或列表页"批量生成"可成功调用本地 AI 服务并将结果缓存至 `local/user_notes.db`，刷新页面直接命中缓存，且 `git status` 保持工作区干净。  
3. 本地启动 Web 服务后，列表页可按日期、语言、个人状态、仅看新上榜正常过滤。  
4. 点击项目进入详情页，5 个模块均正常渲染；修改状态、标签与笔记后刷新页面数据持久化在 `local/user_notes.db`，且 `git status` 显示工作区干净（无数据库冲突风险）。  
5. 详情页可正常实时加载并渲染目标仓库的 `README.md`。

