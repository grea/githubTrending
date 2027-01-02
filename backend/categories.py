"""Category definitions, rule-based fallback classifier, and pure-Python vector math."""

from __future__ import annotations

import hashlib
import math
import re
import struct
from typing import Any, Sequence

VALID_CATEGORY_SOURCES = ("manual", "llm", "embedding", "rule")

CATEGORY_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {
        "key": "voice_audio",
        "label": "语音 / 音频",
        "description": "TTS、ASR、语音克隆、音频分离与配音工具",
        "prototype_text": (
            "语音合成 TTS、语音识别 ASR、声音克隆 voice cloning、音频降噪、人声分离、"
            "语音转文字 speech-to-text、配音 dubbing、播客、audiobook、音频处理与语音模型"
        ),
        "topics": (
            "tts",
            "asr",
            "speech-to-text",
            "text-to-speech",
            "voice-cloning",
            "voice-ai",
            "voice-generation",
            "speech-recognition",
            "audio",
            "dubbing",
            "audiobook",
            "transcription",
            "whisper",
        ),
        "keywords": (
            "tts",
            "asr",
            "voice",
            "speech",
            "audio",
            "dubbing",
            "transcri",
            "whisper",
            "语音",
            "声音",
            "音频",
            "配音",
            "人声",
            "播客",
        ),
    },
    {
        "key": "video_media",
        "label": "视频 / 图像 / 设计",
        "description": "视频生成编辑、动画渲染、图像处理与 AIGC 视觉创作",
        "prototype_text": (
            "视频生成 video generation、视频剪辑 video editor、动画渲染 motion graphics、"
            "html-to-video、图像处理、图像生成、文生图、UI 设计、视觉创作、ffmpeg、remotion"
        ),
        "topics": (
            "ai-video",
            "video-editor",
            "video-editing",
            "video-generation",
            "html-to-video",
            "motion-graphics",
            "animation",
            "ffmpeg",
            "image-generation",
            "computer-vision",
            "stable-diffusion",
            "comfyui",
            "design",
        ),
        "keywords": (
            "video",
            "animation",
            "motion graphics",
            "ffmpeg",
            "remotion",
            "image gen",
            "视频",
            "动画",
            "剪辑",
            "渲染",
            "图像",
            "海报",
            "设计",
        ),
    },
    {
        "key": "ai_agent",
        "label": "AI / Agent / LLM",
        "description": "大语言模型、智能体、MCP、RAG 与推理框架",
        "prototype_text": (
            "大语言模型 LLM、AI Agent 智能体、agentic ai、MCP 插件协议、RAG 检索增强、"
            "提示词工程、Claude Code、模型微调与推理框架、机器学习、多智能体工作流"
        ),
        "topics": (
            "ai-agents",
            "agentic-ai",
            "agent-skills",
            "llm",
            "llms",
            "mcp",
            "rag",
            "langchain",
            "openai",
            "claude-code",
            "chatgpt",
            "machine-learning",
            "deep-learning",
            "transformer",
            "inference",
            "prompt-engineering",
        ),
        "keywords": (
            "agent",
            "llm",
            "rag",
            "mcp",
            "prompt",
            "chatbot",
            "copilot",
            "智能体",
            "大模型",
            "语言模型",
            "提示词",
            "知识库",
            "推理框架",
        ),
    },
    {
        "key": "3d_robotics",
        "label": "3D / 机器人 / 仿真",
        "description": "3D 建模、CAD、物理仿真、MuJoCo 与具身智能",
        "prototype_text": (
            "3D 建模、CAD、物理仿真引擎 physics simulation、MuJoCo、机器人控制 robotics、"
            "具身智能 embodied AI、SLAM、无人机、gltf、3mf、step、网格渲染与仿真环境"
        ),
        "topics": (
            "robotics",
            "mujoco",
            "physics",
            "simulation",
            "3d",
            "cad",
            "gltf",
            "3mf",
            "step",
            "ros",
            "ros2",
            "slam",
            "embodied-ai",
            "blender",
            "unity",
            "unreal",
        ),
        "keywords": (
            "mujoco",
            "robot",
            "robotics",
            "physics",
            "simulation",
            "cad",
            "gltf",
            "3mf",
            "slam",
            "机器人",
            "仿真",
            "具身",
            "建模",
            "三维",
            "3d",
        ),
    },
    {
        "key": "dev_tools",
        "label": "开发工具 / CLI",
        "description": "编程语言、SDK、编译器、调试测试与终端工具",
        "prototype_text": (
            "开发工具 developer tools、命令行工具 CLI、终端 terminal、编程语言、编译器、"
            "Web 框架、SDK、API、调试、测试框架、Git 工具、IDE 插件与代码生成"
        ),
        "topics": (
            "cli",
            "developer-tools",
            "devtools",
            "sdk",
            "compiler",
            "framework",
            "testing",
            "debugging",
            "git",
            "terminal",
            "vim",
            "neovim",
            "vscode",
            "ide",
            "rust",
            "golang",
            "typescript",
            "api",
        ),
        "keywords": (
            "cli",
            "sdk",
            "compiler",
            "debugger",
            "linter",
            "formatter",
            "terminal",
            "shell",
            "neovim",
            "vscode",
            "命令行",
            "终端",
            "编译器",
            "开发工具",
            "框架",
            "调试",
        ),
    },
    {
        "key": "utility_files",
        "label": "效率 / 文件工具",
        "description": "文件格式转换、PDF/文档处理与桌面效率工具",
        "prototype_text": (
            "文件格式转换 file converter、PDF 工具、docx-to-pdf、音频视频文档批量转换、"
            "桌面效率小工具、拖拽转换、OCR、剪贴板、笔记软件、自动化工作流"
        ),
        "topics": (
            "converter",
            "file-converter",
            "file-conversion",
            "batch-conversion",
            "pdf-converter",
            "document-converter",
            "audio-converter",
            "image-converter",
            "video-converter",
            "productivity",
            "desktop-app",
            "ocr",
            "markdown",
            "notes",
            "automation",
        ),
        "keywords": (
            "converter",
            "conversion",
            "docx",
            "pdf",
            "heic",
            "ocr",
            "clipboard",
            "markdown",
            "格式转换",
            "文件转换",
            "批量转换",
            "文档处理",
            "效率工具",
            "笔记",
        ),
    },
    {
        "key": "self_hosted",
        "label": "自托管 / NAS / 媒体",
        "description": "Docker 自建服务、NAS、媒体库与家庭影院",
        "prototype_text": (
            "自托管 self-hosted、Docker 部署、NAS、群晖 Synology、Unraid、家庭影院、"
            "媒体服务器 media server、Emby、Jellyfin、Plex、Infuse、豆瓣刮削、网盘挂载"
        ),
        "topics": (
            "self-hosted",
            "docker",
            "nas",
            "synology",
            "unraid",
            "qnap",
            "emby",
            "jellyfin",
            "plex",
            "media-server",
            "home-theater",
            "homelab",
            "infuse",
            "fnos",
        ),
        "keywords": (
            "self-hosted",
            "self hosted",
            "nas",
            "synology",
            "unraid",
            "emby",
            "jellyfin",
            "plex",
            "homelab",
            "docker",
            "自托管",
            "家庭影院",
            "媒体服务器",
            "媒体库",
            "刮削",
        ),
    },
    {
        "key": "learning_game",
        "label": "学习 / 教育 / 游戏",
        "description": "互动教学、游戏开发、强化学习环境与知识指南",
        "prototype_text": (
            "教育科技 edtech、互动学习、在线课程、游戏开发 game development、浏览器游戏、"
            "游戏生成 game generation、强化学习环境、生活指南、开源书籍、教程与面试题"
        ),
        "topics": (
            "edtech",
            "education",
            "learning",
            "game-based-learning",
            "game-development",
            "game-generation",
            "browser-games",
            "tutorial",
            "awesome-list",
            "roadmap",
            "books",
            "guide",
            "rl-environment",
        ),
        "keywords": (
            "game",
            "edtech",
            "course",
            "tutorial",
            "awesome",
            "roadmap",
            "book",
            "guide",
            "游戏",
            "教育",
            "教学",
            "课程",
            "学习",
            "指南",
            "手册",
            "教程",
        ),
    },
    {
        "key": "data_security",
        "label": "数据 / 数据库 / 安全",
        "description": "数据库、数据分析、爬虫与网络安全",
        "prototype_text": (
            "数据库 database、SQL、向量数据库、数据分析、数据可视化、爬虫 scraper、"
            "网络安全 cybersecurity、渗透测试、加密认证、隐私保护、逆向工程与监控"
        ),
        "topics": (
            "database",
            "sql",
            "postgres",
            "sqlite",
            "analytics",
            "scraper",
            "crawler",
            "security",
            "cybersecurity",
            "pentesting",
            "authentication",
            "privacy",
            "encryption",
            "monitoring",
        ),
        "keywords": (
            "database",
            "sqlite",
            "postgres",
            "vector db",
            "scraper",
            "crawler",
            "security",
            "pentest",
            "encrypt",
            "auth",
            "数据库",
            "爬虫",
            "安全",
            "加密",
            "数据分析",
            "逆向",
        ),
    },
    {
        "key": "other",
        "label": "其他 / 待分类",
        "description": "暂无明确归属或综合类项目",
        "prototype_text": "其他通用综合类开源项目、难以归入上述垂直领域的杂项仓库",
        "topics": (),
        "keywords": (),
    },
)

CATEGORY_MAP: dict[str, dict[str, Any]] = {
    item["key"]: item for item in CATEGORY_DEFINITIONS
}
VALID_CATEGORIES: tuple[str, ...] = tuple(item["key"] for item in CATEGORY_DEFINITIONS)
CLASSIFIABLE_CATEGORIES: tuple[str, ...] = tuple(
    item["key"] for item in CATEGORY_DEFINITIONS if item["key"] != "other"
)

# Public metadata exposed via GET /api/categories
PUBLIC_CATEGORY_DEFINITIONS: list[dict[str, str]] = [
    {
        "key": item["key"],
        "label": item["label"],
        "description": item["description"],
    }
    for item in CATEGORY_DEFINITIONS
]


def get_category_label(key: str | None) -> str:
    if not key or key not in CATEGORY_MAP:
        return CATEGORY_MAP["other"]["label"]
    return CATEGORY_MAP[key]["label"]


def is_valid_category(key: str | None) -> bool:
    return bool(key and key in CATEGORY_MAP)


def build_repo_embedding_text(
    repo: dict[str, Any],
    ai_summary: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Build a concise multilingual text representation and SHA-256 hash for a repo."""
    name = repo.get("repo_full_name") or repo.get("name") or ""
    language = repo.get("language") or ""
    description = repo.get("description") or ""
    topics_raw = repo.get("topics") or []
    if isinstance(topics_raw, str):
        topics_str = topics_raw
    else:
        topics_str = ", ".join(str(t) for t in topics_raw if str(t).strip())

    parts: list[str] = [f"Repository: {name}"]
    if language:
        parts.append(f"Language: {language}")
    if description:
        parts.append(f"Description: {description}")
    if topics_str:
        parts.append(f"Topics: {topics_str}")

    if ai_summary:
        zh = (ai_summary.get("ai_summary_zh") or "").strip()
        if zh:
            parts.append(f"中文摘要: {zh}")
        features = ai_summary.get("ai_features") or []
        if isinstance(features, list) and features:
            parts.append("核心特性: " + "；".join(str(f) for f in features[:5]))
        stack = (ai_summary.get("ai_tech_stack") or "").strip()
        if stack:
            parts.append(f"技术栈: {stack}")

    text = "\n".join(parts).strip()
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    return text, digest


def build_prototype_hash(category_def: dict[str, Any]) -> str:
    payload = f"{category_def['key']}|{category_def['label']}|{category_def['prototype_text']}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def classify_repo_by_rules(
    repo: dict[str, Any],
    ai_summary: dict[str, Any] | None = None,
) -> str:
    """Fast deterministic keyword/topic fallback classifier."""
    topics_raw = repo.get("topics") or []
    topic_set = {str(t).strip().lower() for t in topics_raw if str(t).strip()}

    text_parts = [
        str(repo.get("repo_full_name") or ""),
        str(repo.get("description") or ""),
    ]
    if ai_summary:
        text_parts.append(str(ai_summary.get("ai_summary_zh") or ""))
        feats = ai_summary.get("ai_features") or []
        if isinstance(feats, list):
            text_parts.extend(str(f) for f in feats)
    haystack = " ".join(text_parts).lower()

    best_key = "other"
    best_score = 0

    for item in CATEGORY_DEFINITIONS:
        key = item["key"]
        if key == "other":
            continue
        score = 0
        for t in item["topics"]:
            if t in topic_set:
                score += 3
        for kw in item["keywords"]:
            kw_low = kw.lower()
            if len(kw_low) <= 3 and kw_low.isascii():
                if re.search(rf"\b{re.escape(kw_low)}\b", haystack):
                    score += 1
            elif kw_low in haystack:
                score += 1
        if score > best_score:
            best_score = score
            best_key = key

    return best_key if best_score >= 2 else "other"


def pack_vector(vec: Sequence[float]) -> bytes:
    """Serialize float vector into compact little-endian float32 BLOB."""
    return struct.pack(f"<{len(vec)}f", *[float(x) for x in vec])


def unpack_vector(blob: bytes, dim: int | None = None) -> list[float]:
    """Deserialize little-endian float32 BLOB into a list of floats."""
    if not blob:
        return []
    count = dim if dim is not None else len(blob) // 4
    if count <= 0 or len(blob) < count * 4:
        return []
    return list(struct.unpack(f"<{count}f", blob[: count * 4]))


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    """Compute cosine similarity between two equal-length vectors."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for x, y in zip(a, b):
        dot += x * y
        norm_a += x * x
        norm_b += y * y
    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    return dot / (math.sqrt(norm_a) * math.sqrt(norm_b))


def mean_vector(vectors: Sequence[Sequence[float]]) -> list[float]:
    """Compute L2-normalized centroid of a non-empty list of equal-length vectors."""
    if not vectors:
        return []
    dim = len(vectors[0])
    if dim == 0:
        return []
    valid = [v for v in vectors if len(v) == dim]
    if not valid:
        return []
    sums = [0.0] * dim
    for v in valid:
        for i, val in enumerate(v):
            sums[i] += val
    n = float(len(valid))
    avg = [s / n for s in sums]
    norm = math.sqrt(sum(x * x for x in avg))
    if norm > 0.0:
        avg = [x / norm for x in avg]
    return avg


def classify_by_embedding(
    vec: Sequence[float],
    prototype_vectors: dict[str, Sequence[float]],
    min_score: float = 0.42,
    ambiguous_margin: float = 0.03,
) -> tuple[str, float, float, bool]:
    """Return (best_key, best_score, margin_to_second, is_ambiguous)."""
    scores: list[tuple[str, float]] = []
    for key in CLASSIFIABLE_CATEGORIES:
        proto = prototype_vectors.get(key)
        if proto is None:
            continue
        scores.append((key, cosine_similarity(vec, proto)))

    if not scores:
        return "other", 0.0, 0.0, True

    scores.sort(key=lambda pair: pair[1], reverse=True)
    best_key, best_score = scores[0]
    second_score = scores[1][1] if len(scores) > 1 else 0.0
    margin = best_score - second_score

    is_ambiguous = best_score < min_score or margin < ambiguous_margin
    return best_key, round(best_score, 4), round(margin, 4), is_ambiguous


def match_star_range(stars: int, star_range: str | None) -> bool:
    """Check whether star count fits a named range bucket."""
    if not star_range or star_range == "all":
        return True
    s = int(stars or 0)
    if star_range == "under_1k":
        return s < 1000
    if star_range == "1k_10k":
        return 1000 <= s < 10000
    if star_range == "10k_50k":
        return 10000 <= s < 50000
    if star_range == "50k_plus":
        return s >= 50000
    return True
