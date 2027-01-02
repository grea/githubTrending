#!/usr/bin/env bash
#
# start_local.sh — GitHub Trending 每日追踪系统一键启动脚本
#
# 功能：
#   1. 可选执行 git pull --ff-only 同步最新 data/trending.db（--no-sync 跳过）
#   2. 启动前检查运行环境：.env 初始化、Python venv、前端依赖、端口占用
#   3. 启动 FastAPI 后端与 Vite 前端（默认开发模式；--prod 构建后以预览模式运行）
#   4. 通过 trap 在退出（含 Ctrl+C）时自动清理前后端子进程，避免孤儿进程占用端口
#
# 用法：
#   scripts/start_local.sh [选项]
#
# 选项：
#   --no-sync   跳过 git pull 同步（离线或想直接使用本地数据时）
#   --prod      构建前端生产版本并以 vite preview 运行（默认 vite dev 开发模式）
#   --check     只执行环境检查与同步，不启动服务（可用于部署前自检）
#   -h, --help  显示帮助信息
#
# 环境变量（均可选）：
#   BACKEND_PORT   后端端口（默认 18000）
#   FRONTEND_PORT  前端开发服务器端口（默认 15173）
#   PREVIEW_PORT   前端预览端口，--prod 模式生效（默认 14173）

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

BACKEND_HOST="127.0.0.1"
export BACKEND_PORT="${BACKEND_PORT:-18000}"
FRONTEND_PORT="${FRONTEND_PORT:-15173}"
PREVIEW_PORT="${PREVIEW_PORT:-14173}"

SYNC=1
MODE="dev"
CHECK_ONLY=0

BACKEND_PID=""
FRONTEND_PID=""

log() {
    printf '[start_local] %s\n' "$*"
}

die() {
    printf '[start_local] 错误: %s\n' "$*" >&2
    exit 1
}

usage() {
    cat <<'USAGE'
start_local.sh — GitHub Trending 每日追踪系统一键启动脚本

用法：
  scripts/start_local.sh [选项]

选项：
  --no-sync   跳过 git pull 同步（离线或想直接使用本地数据时）
  --prod      构建前端生产版本并以 vite preview 运行（默认 vite dev 开发模式）
  --check     只执行环境检查与同步，不启动服务（可用于部署前自检）
  -h, --help  显示本帮助

环境变量（均可选）：
  BACKEND_PORT   后端端口（默认 18000）
  FRONTEND_PORT  前端开发服务器端口（默认 15173）
  PREVIEW_PORT   前端预览端口，--prod 模式生效（默认 14173）
USAGE
}

# ---------------------------------------------------------------------------
# 参数解析
# ---------------------------------------------------------------------------
while [ $# -gt 0 ]; do
    case "$1" in
        --no-sync) SYNC=0 ;;
        --prod)    MODE="prod" ;;
        --check)   CHECK_ONLY=1 ;;
        -h|--help) usage; exit 0 ;;
        *)
            printf '[start_local] 错误: 未知参数 %s\n\n' "$1" >&2
            usage >&2
            exit 2
            ;;
    esac
    shift
done

# ---------------------------------------------------------------------------
# 退出清理：终止前后端子进程，防止孤儿进程残留占用端口
# ---------------------------------------------------------------------------
cleanup() {
    trap - EXIT INT TERM
    local pid
    for pid in "${FRONTEND_PID}" "${BACKEND_PID}"; do
        if [ -n "${pid}" ] && kill -0 "${pid}" 2>/dev/null; then
            kill "${pid}" 2>/dev/null || true
        fi
    done
    local alive=0
    for pid in "${FRONTEND_PID}" "${BACKEND_PID}"; do
        if [ -n "${pid}" ] && kill -0 "${pid}" 2>/dev/null; then
            alive=1
        fi
    done
    if [ "${alive}" -eq 1 ]; then
        sleep 2
        for pid in "${FRONTEND_PID}" "${BACKEND_PID}"; do
            if [ -n "${pid}" ] && kill -0 "${pid}" 2>/dev/null; then
                kill -9 "${pid}" 2>/dev/null || true
            fi
        done
    fi
    for pid in "${FRONTEND_PID}" "${BACKEND_PID}"; do
        if [ -n "${pid}" ]; then
            wait "${pid}" 2>/dev/null || true
        fi
    done
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# ---------------------------------------------------------------------------
# 步骤 1：.env 初始化（缺失时从 .env.example 复制）
# ---------------------------------------------------------------------------
if [ ! -f .env ]; then
    if [ -f .env.example ]; then
        cp .env.example .env
        log "未找到 .env，已从 .env.example 初始化。"
        log "  提示：AI 中文速览功能需要在 .env 中配置 LLM_BASE_URL / LLM_MODEL 等参数。"
    else
        log "警告：未找到 .env 与 .env.example，AI 摘要功能将不可用（其余功能不受影响）。"
    fi
fi

# ---------------------------------------------------------------------------
# 步骤 2：Python 运行环境（优先使用仓库内 .venv，缺失时自动创建并安装依赖）
# ---------------------------------------------------------------------------
if [ -x ".venv/bin/python" ]; then
    PY=".venv/bin/python"
    PY_SRC=".venv"
elif command -v python3 >/dev/null 2>&1; then
    log "未找到 .venv，正在创建虚拟环境并安装依赖（首次运行耗时较长）..."
    python3 -m venv .venv
    .venv/bin/python -m pip install --disable-pip-version-check -q -r requirements.txt
    PY=".venv/bin/python"
    PY_SRC="新建 .venv"
else
    die "未找到 python3，请先安装 Python 3.11+ 后重试。"
fi

# ---------------------------------------------------------------------------
# 步骤 3：Node.js 环境与前端依赖
# ---------------------------------------------------------------------------
if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
    die "未找到 node/npm，请先安装 Node.js 18+ 后重试。"
fi
if [ ! -d frontend/node_modules ]; then
    log "未找到 frontend/node_modules，正在安装前端依赖（首次运行耗时较长）..."
    if [ -f frontend/package-lock.json ]; then
        (cd frontend && npm ci --no-audit --no-fund)
    else
        (cd frontend && npm install --no-audit --no-fund)
    fi
fi

VITE_BIN="${REPO_ROOT}/frontend/node_modules/vite/bin/vite.js"
if [ ! -f "${VITE_BIN}" ]; then
    die "未找到 vite 可执行文件（${VITE_BIN}），请检查 frontend/node_modules 是否完整。"
fi

# ---------------------------------------------------------------------------
# 步骤 4：可选 git 同步（--ff-only，失败不阻塞启动）
# ---------------------------------------------------------------------------
if [ "${SYNC}" -eq 1 ]; then
    if git rev-parse --git-dir >/dev/null 2>&1; then
        log "同步最新数据：git pull --ff-only ..."
        if ! git pull --ff-only; then
            log "警告：git pull 失败（可能离线、需凭据或分支分叉），继续使用本地数据启动。"
            log "      请手动处理 Git 状态后重试；离线场景可使用 --no-sync 跳过本步骤。"
        fi
    else
        log "警告：当前目录不是 Git 仓库，跳过数据同步。"
    fi
fi

# ---------------------------------------------------------------------------
# 步骤 5：环境状态汇总（--check 模式到此结束）
# ---------------------------------------------------------------------------
PY_VERSION="$("${PY}" --version 2>&1)"
NODE_VERSION="$(node --version)"
NPM_VERSION="$(npm --version)"

log "环境检查："
log "  Python      : ${PY_VERSION}（${PY_SRC}）"
log "  Node / npm  : ${NODE_VERSION} / ${NPM_VERSION}"
log "  .env        : $([ -f .env ] && echo "已就绪" || echo "缺失")"
if [ -s data/trending.db ]; then
    log "  trending.db : 已存在"
else
    log "  trending.db : 不存在或为空（页面将显示空数据）"
    log "               可运行 ${PY} -m scraper.main 抓取，或启动后在页面点击「同步最新数据」。"
fi

if [ "${CHECK_ONLY}" -eq 1 ]; then
    log "环境检查完成（--check 模式，不启动服务）。"
    exit 0
fi

# ---------------------------------------------------------------------------
# 步骤 6：端口占用预检查
# ---------------------------------------------------------------------------
port_in_use() {
    "${PY}" -c '
import socket, sys
s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.settimeout(1)
code = s.connect_ex(("127.0.0.1", int(sys.argv[1])))
s.close()
sys.exit(0 if code == 0 else 1)
' "$1"
}

if [ "${MODE}" = "prod" ]; then
    FRONTEND_URL_PORT="${PREVIEW_PORT}"
else
    FRONTEND_URL_PORT="${FRONTEND_PORT}"
fi

if port_in_use "${BACKEND_PORT}"; then
    die "端口 ${BACKEND_PORT} 已被占用（后端）。请先停止占用进程，或通过 BACKEND_PORT 环境变量更换端口。"
fi
if port_in_use "${FRONTEND_URL_PORT}"; then
    die "端口 ${FRONTEND_URL_PORT} 已被占用（前端）。请先停止占用进程，或通过 FRONTEND_PORT / PREVIEW_PORT 环境变量更换端口。"
fi

# ---------------------------------------------------------------------------
# 步骤 7：生产模式下先构建前端（构建失败则不启动任何服务）
# ---------------------------------------------------------------------------
if [ "${MODE}" = "prod" ]; then
    log "构建前端生产版本（npm run build）..."
    (cd frontend && npm run build)
fi

# ---------------------------------------------------------------------------
# 步骤 8：启动后端与前端服务
# ---------------------------------------------------------------------------
log "启动后端 FastAPI：http://${BACKEND_HOST}:${BACKEND_PORT} ..."
if [ "${MODE}" = "dev" ]; then
    "${PY}" -m uvicorn backend.main:app \
        --host "${BACKEND_HOST}" --port "${BACKEND_PORT}" \
        --reload --reload-dir "${REPO_ROOT}/backend" &
else
    "${PY}" -m uvicorn backend.main:app \
        --host "${BACKEND_HOST}" --port "${BACKEND_PORT}" &
fi
BACKEND_PID=$!

# 注意：必须在 frontend/ 目录下启动 vite，Tailwind v3 的 content 相对 glob
# 按进程 cwd 解析，cwd 错误会导致页面样式全部丢失。
# 子 shell 内用 exec 让 node 直接替换子 shell 进程，$! 仍是 vite 的精确 PID，
# trap 清理不受影响。
if [ "${MODE}" = "prod" ]; then
    log "启动前端预览服务（vite preview）..."
    (cd "${REPO_ROOT}/frontend" && exec node "${VITE_BIN}" preview \
        --host "${BACKEND_HOST}" --port "${PREVIEW_PORT}" --strictPort) &
else
    log "启动前端开发服务（vite dev）..."
    (cd "${REPO_ROOT}/frontend" && exec node "${VITE_BIN}" \
        --host "${BACKEND_HOST}" --port "${FRONTEND_PORT}" --strictPort) &
fi
FRONTEND_PID=$!

# ---------------------------------------------------------------------------
# 步骤 9：等待服务就绪
# ---------------------------------------------------------------------------
wait_for_url() {
    local url="$1" timeout_sec="$2" waited=0
    while [ "${waited}" -lt "${timeout_sec}" ]; do
        if "${PY}" -c '
import sys, urllib.request
urllib.request.urlopen(sys.argv[1], timeout=2)
' "${url}" 2>/dev/null; then
            return 0
        fi
        if ! kill -0 "${BACKEND_PID}" 2>/dev/null && [ "${url}" = "http://${BACKEND_HOST}:${BACKEND_PORT}/api/health" ]; then
            return 1
        fi
        sleep 1
        waited=$((waited + 1))
    done
    return 1
}

if ! wait_for_url "http://${BACKEND_HOST}:${BACKEND_PORT}/api/health" 30; then
    die "后端服务未能就绪（超时或进程已退出），请查看上方 uvicorn 日志。"
fi
if ! wait_for_url "http://${BACKEND_HOST}:${FRONTEND_URL_PORT}/" 60; then
    die "前端服务未能就绪（超时或进程已退出），请查看上方 vite 日志。"
fi

log "=============================================="
log "  后端 API : http://${BACKEND_HOST}:${BACKEND_PORT}（文档 /docs）"
log "  前端页面 : http://${BACKEND_HOST}:${FRONTEND_URL_PORT}"
if [ "${MODE}" = "dev" ]; then
    log "  运行模式 : 开发模式（vite dev）"
else
    log "  运行模式 : 生产构建预览（vite preview）"
fi
log "  停止服务 : 按 Ctrl+C"
log "=============================================="

# ---------------------------------------------------------------------------
# 步骤 10：守护子进程，任一退出则整体退出（EXIT trap 清理另一个）
# ---------------------------------------------------------------------------
while kill -0 "${BACKEND_PID}" 2>/dev/null && kill -0 "${FRONTEND_PID}" 2>/dev/null; do
    sleep 1
done

if ! kill -0 "${BACKEND_PID}" 2>/dev/null; then
    die "后端进程已意外退出，正在停止前端服务。"
fi
die "前端进程已意外退出，正在停止后端服务。"