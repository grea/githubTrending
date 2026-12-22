# GitHub Trending 每日追踪系统

云端定时抓取 + 本地同步查看 + 个人项目评估的每日 GitHub Trending 追踪系统。

## 核心设计

- **零冲突同步架构**：云端爬取的只读数据（`data/trending.db`，Git 托管）与本地个人笔记（`local/user_notes.db`，`.gitignore` 忽略）分库存储，彻底避免 `git pull` 时的数据库二进制冲突。
- **云端免费抓取**：GitHub Actions 每日定时抓取 Trending 榜单并补全仓库元数据，无需本地开机、无需大模型密钥。
- **本地 AI 中文速览**：后端对接本地 OpenAI 兼容服务（Ollama / LM Studio / vLLM 等），按需生成或批量生成项目中文摘要，缓存于本地库。
- **轻量化存储**：SQLite 中不存 README 全文，详情页按需实时拉取并渲染。

## 系统架构

```
┌─────────────────────┐      git commit & push       ┌──────────────────────┐
│  GitHub Actions      │ ──────────────────────────▶ │  data/trending.db    │
│  每日 09:00 (北京)    │      (data/trending.db)     │  [Git 托管 · 只读]    │
│  抓取 + 元数据补全    │                              └──────────┬───────────┘
└─────────────────────┘                                         │ git pull --ff-only
                                                                 ▼
                        ┌────────────────────────────────────────────────────┐
                        │  本地 Web 应用                                       │
                        │  FastAPI (:18000) ◀── /api 代理 ── Vite (:15173)    │
                        │       │                                            │
                        │       ├── 只读连接 data/trending.db (?mode=ro)      │
                        │       ├── 读写连接 local/user_notes.db              │
                        │       │   （个人状态/标签/笔记 + AI 摘要缓存）        │
                        │       └── 按需调用本地 LLM 生成中文速览               │
                        └────────────────────────────────────────────────────┘
```

## 快速开始

### 1. 云端配置（一次性）

1. 将本仓库导入（Fork / Push）到你的 GitHub 账号。
2. 进入仓库 **Actions** 页面，若提示启用 Workflow 点击启用。
3. `Daily GitHub Trending Fetch` 工作流每日 UTC 01:00（北京时间 09:00）自动运行，抓取结果自动提交回 `data/trending.db`；也可在 **Run workflow** 手动触发。
4. 无需配置任何 Secrets（仅使用内置 `GITHUB_TOKEN`）。

### 2. 本地启动

```bash
# 一键启动（自动 git pull 同步 + 环境检查 + 启动前后端）
scripts/start_local.sh
```

启动后访问：

| 地址 | 说明 |
| :--- | :--- |
| http://127.0.0.1:15173 | 前端页面（每日榜单 + 项目详情） |
| http://127.0.0.1:18000/docs | FastAPI 交互式 API 文档 |

首次运行时脚本会自动：从 `.env.example` 生成 `.env`、创建 `.venv` 并安装 Python 依赖、安装前端依赖。

**常用选项与变量：**

```bash
scripts/start_local.sh --no-sync   # 跳过 git pull（离线或直接用本地数据）
scripts/start_local.sh --prod      # 构建生产版本并以 vite preview (:14173) 运行
scripts/start_local.sh --check     # 仅环境自检，不启动服务
BACKEND_PORT=9000 FRONTEND_PORT=6173 scripts/start_local.sh  # 自定义端口
```

按 `Ctrl+C` 停止，脚本通过 `trap` 自动清理全部子进程，不留孤儿进程占用端口。

### 3. 配置本地 AI 服务（可选）

AI 中文速览功能依赖本地 OpenAI 兼容服务。以 [Ollama](https://ollama.com) 为例：

```bash
ollama pull qwen2.5:7b   # 或任意你已部署的模型
```

然后编辑 `.env`：

```ini
LLM_BASE_URL=http://localhost:11434/v1
LLM_API_KEY=local
LLM_MODEL=qwen2.5:7b
```

未配置时其余功能完全可用，仅"生成 AI 速览"按钮会返回明确的配置提示（HTTP 503）。

## 环境变量参考（`.env`）

| 变量 | 必填 | 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `LLM_BASE_URL` | AI 功能必填 | — | 本地 OpenAI 兼容服务地址，如 `http://localhost:11434/v1` |
| `LLM_API_KEY` | 否 | `local` | 本地服务通常填任意非空值 |
| `LLM_MODEL` | AI 功能必填 | — | 本地已部署的模型名称 |
| `LLM_TIMEOUT` | 否 | `90` | LLM 调用超时（秒） |
| `TZ` | 否 | `Asia/Shanghai` | 快照日期时区 |
| `TRENDING_DB_PATH` | 否 | `data/trending.db` | 主库路径 |
| `USER_NOTES_DB_PATH` | 否 | `local/user_notes.db` | 本地个人库路径 |
| `GITHUB_TOKEN` | 否 | 空 | 仅用于提高 README REST API 兜底配额 |

## 功能说明

### 每日榜单列表页（`/`）

- **筛选与搜索**：日期选择、语言筛选、个人状态筛选（未读/已阅/待试用/已归档）、"仅看今日新上榜"开关、关键词搜索（同时匹配仓库名、简介、Topics、自定义标签与已缓存中文摘要）。
- **榜单卡片**：排名、仓库名、新上榜徽章、中文 AI 摘要首句（无则回退英文简介）、语言徽章、总 Star / 今日新增 Star、个人状态与自定义标签。
- **工具栏**：「批量生成今日摘要」按钮（后台顺序处理并显示进度）、「同步最新数据」按钮（执行 `git pull --ff-only`，分叉时给出明确提示）。

### 单项目详情页（`/repos/:owner/:repo`）

1. **AI 速览卡片**：中文核心定位、特性/适用场景要点、技术栈与部署方式；支持按需生成与重新生成。
2. **榜单与增长趋势**：首次上榜日期 / 累计上榜天数 / 历史最高排名 KPI，Recharts 折线图切换查看"总 Star 变化"与"每日新增 Star"。
3. **项目基础元数据**：GitHub / Homepage 直达链接、Forks、Open Issues、最近 Commit、最新 Release、开源协议、Topics、创建时间。
4. **个人笔记与状态管理**：状态快捷切换、自定义标签增删、Markdown 备注（自动防抖保存），全部持久化在 `local/user_notes.db`。
5. **README 实时预览**：Raw CDN 优先 + REST API 兜底拉取，`react-markdown` + `remark-gfm` 渲染，相对路径图片/链接自动重写为绝对路径。

## 项目结构

```
github-trending-tracker/
├── .github/workflows/daily_fetch.yml   # 云端每日抓取 + 自动提交
├── data/trending.db                    # [Git 托管] 云端只读主库
├── local/user_notes.db                 # [.gitignore] 个人笔记与 AI 摘要缓存
├── scraper/                            # 抓取流水线
│   ├── db.py                           #   trending.db 建表与 UPSERT 写入
│   ├── trending_parser.py              #   Trending HTML 解析
│   ├── github_api.py                   #   REST API 元数据补全（404/限流降级）
│   └── main.py                         #   入口：python -m scraper.main
├── backend/                            # FastAPI 本地后端
│   ├── db.py                           #   双 SQLite 连接管理（只读主库 + 读写本地库）
│   ├── ai_summarizer.py                #   README 拉取 + LLM 摘要 + 批量队列
│   ├── schemas.py                      #   Pydantic 模型
│   └── main.py                         #   REST 接口与路由
├── frontend/                           # React + Vite + Tailwind
│   └── src/pages/                      #   TrendingList / RepoDetail
├── scripts/start_local.sh              # 一键启动脚本
├── tests/                              # 各阶段测试（pytest + vitest）
├── requirements.txt
└── .env.example
```

## 开发与测试

```bash
# Python 测试（数据库层 / 抓取解析 / Workflow / 后端 API / 启动脚本）
.venv/bin/python -m pytest tests/ -q

# 前端测试
cd frontend && npm test

# 手动抓取当日榜单（调试用）
.venv/bin/python -m scraper.main --limit 5          # 限量抓取
.venv/bin/python -m scraper.main --language python  # 指定语言榜
.venv/bin/python -m scraper.main --skip-api         # 跳过元数据补全

# 启动前环境自检
scripts/start_local.sh --check
```

## 常见问题

**Q：页面没有数据？**
`data/trending.db` 尚未生成或为空。可本地运行 `python -m scraper.main` 手动抓取，或在页面点击「同步最新数据」拉取云端最新提交。

**Q：点击「生成 AI 速览」返回 503 / 502？**
503 表示 `.env` 中缺少 `LLM_BASE_URL` / `LLM_MODEL`；502 表示本地 LLM 服务未启动或模型名不正确，请检查服务状态（如 `ollama list`）。

**Q：「同步最新数据」提示分支分叉？**
本地对 `data/trending.db` 产生了提交导致无法 `--ff-only` 快进。该文件应只由云端更新，本地请 `git checkout -- data/trending.db` 或 `git pull --rebase` 手动处理后重试。

**Q：端口被占用？**
停止占用进程，或通过 `BACKEND_PORT` / `FRONTEND_PORT` / `PREVIEW_PORT` 环境变量更换端口。

**Q：GitHub Actions 没有运行？**
确认已启用仓库 Actions（Fork 仓库默认可能禁用 Workflow），并在 Actions 页面查看 `Daily GitHub Trending Fetch` 的运行日志。

**Q：`git status` 会变脏吗？**
不会。`local/user_notes.db`、`.env`、`frontend/dist`、`node_modules` 均已 gitignore；笔记与 AI 摘要只写本地库，与 Git 同步完全解耦。