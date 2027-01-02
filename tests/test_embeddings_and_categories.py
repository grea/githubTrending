"""Tests for category definitions, bge-m3 embeddings, LLM fallback, and similarity search."""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from backend import db as backend_db
from backend.ai_summarizer import AISummarizer
from backend.categories import (
    CLASSIFIABLE_CATEGORIES,
    classify_by_embedding,
    classify_repo_by_rules,
    cosine_similarity,
    match_star_range,
    mean_vector,
    pack_vector,
    unpack_vector,
)
from backend.embeddings import BatchClassifyManager, EmbeddingClient
from backend.main import create_app


def _make_one_hot(idx: int, dim: int = 10) -> list[float]:
    v = [0.0] * dim
    v[idx % dim] = 1.0
    return v


def test_vector_math_and_star_ranges() -> None:
    vec = [0.25, -0.5, 0.75, 1.0]
    blob = pack_vector(vec)
    unpacked = unpack_vector(blob, len(vec))
    assert len(unpacked) == len(vec)
    assert all(abs(a - b) < 1e-6 for a, b in zip(vec, unpacked))
    assert abs(cosine_similarity(vec, vec) - 1.0) < 1e-6
    assert abs(cosine_similarity([1.0, 0.0], [0.0, 1.0])) < 1e-6

    centroid = mean_vector([[1.0, 0.0], [0.0, 1.0]])
    assert abs(cosine_similarity(centroid, [1.0, 1.0]) - 1.0) < 1e-6

    assert match_star_range(500, "under_1k") is True
    assert match_star_range(1500, "under_1k") is False
    assert match_star_range(1500, "1k_10k") is True
    assert match_star_range(25000, "10k_50k") is True
    assert match_star_range(99999, "50k_plus") is True


def test_rule_classifier_matches_representative_repos() -> None:
    assert (
        classify_repo_by_rules(
            {
                "repo_full_name": "debpalash/VoiceStudio",
                "description": "Local voice cloning and TTS studio",
                "topics": ["tts", "voice-cloning", "speech-to-text"],
            }
        )
        == "voice_audio"
    )
    assert (
        classify_repo_by_rules(
            {
                "repo_full_name": "google-deepmind/mujoco",
                "description": "Multi-Joint dynamics with Contact physics engine",
                "topics": ["mujoco", "physics", "robotics"],
            }
        )
        == "3d_robotics"
    )
    assert (
        classify_repo_by_rules(
            {
                "repo_full_name": "Mukicheung/Cue",
                "description": "Media server helper for Emby/Jellyfin/NAS",
                "topics": ["nas", "emby", "self-hosted", "docker"],
            }
        )
        == "self_hosted"
    )
    assert (
        classify_repo_by_rules(
            {
                "repo_full_name": "KnifeLemon/Filee",
                "description": "Batch file converter",
                "topics": ["file-converter", "pdf-converter", "batch-conversion"],
            }
        )
        == "utility_files"
    )


def test_idempotent_migration_preserves_existing_user_meta(tmp_path: Path) -> None:
    notes_db = tmp_path / "legacy_notes.db"
    conn = sqlite3.connect(str(notes_db))
    conn.execute(
        """
        CREATE TABLE user_repo_meta (
            repo_full_name TEXT PRIMARY KEY,
            status TEXT NOT NULL DEFAULT 'unread',
            custom_tags TEXT DEFAULT '[]',
            notes_markdown TEXT DEFAULT '',
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        INSERT INTO user_repo_meta (repo_full_name, status, custom_tags, notes_markdown, updated_at)
        VALUES ('acme/legacy', 'to_try', '["#keep"]', 'my note', '2026-12-01T00:00:00+08:00')
        """
    )
    conn.commit()
    conn.close()

    backend_db.init_user_notes_db(notes_db)
    meta = backend_db.get_user_meta("acme/legacy", notes_db_path=notes_db)
    assert meta["status"] == "to_try"
    assert meta["custom_tags"] == ["#keep"]
    assert meta["notes_markdown"] == "my note"
    assert meta["category"] is None
    assert meta["category_source"] is None


def test_classify_by_embedding_and_ambiguity() -> None:
    protos = {key: _make_one_hot(idx) for idx, key in enumerate(CLASSIFIABLE_CATEGORIES)}
    key, score, margin, amb = classify_by_embedding(_make_one_hot(0), protos)
    assert key == CLASSIFIABLE_CATEGORIES[0]
    assert score > 0.99
    assert margin > 0.9
    assert amb is False

    # Equal blend between two categories -> ambiguous
    blend = [0.0] * 10
    blend[0] = 0.7
    blend[1] = 0.7
    _, _, margin2, amb2 = classify_by_embedding(blend, protos)
    assert margin2 < 0.03
    assert amb2 is True


def test_batch_classify_llm_fallback_and_manual_protection(tmp_path: Path) -> None:
    notes_db = tmp_path / "user_notes.db"
    backend_db.init_user_notes_db(notes_db)

    # Seed 3 custom repos
    for name, desc in [
        ("acme/tts-app", "Clear voice synthesis"),
        ("acme/ambiguous", "Hybrid tool"),
        ("acme/manual-repo", "Manually categorized"),
    ]:
        backend_db.upsert_custom_repo(
            {
                "repo_full_name": name,
                "name": name.split("/")[1],
                "owner": "acme",
                "url": f"https://github.com/{name}",
                "description": desc,
                "language": "Python",
                "stars": 1000,
                "forks": 100,
                "open_issues": 5,
                "topics": [],
                "default_branch": "main",
            },
            notes_db_path=notes_db,
        )

    backend_db.upsert_repo_category(
        "acme/manual-repo",
        category="dev_tools",
        category_source="manual",
        notes_db_path=notes_db,
    )

    async def fake_embed(texts: list[str], _model: str) -> list[list[float]]:
        out: list[list[float]] = []
        for t in texts:
            if "语音 / 音频" in t:
                out.append(_make_one_hot(0))
            elif "视频 / 图像" in t:
                out.append(_make_one_hot(1))
            elif "AI / Agent" in t:
                out.append(_make_one_hot(2))
            elif "3D / 机器人" in t:
                out.append(_make_one_hot(3))
            elif "开发工具" in t:
                out.append(_make_one_hot(4))
            elif "效率 / 文件" in t:
                out.append(_make_one_hot(5))
            elif "自托管" in t:
                out.append(_make_one_hot(6))
            elif "学习 / 教育" in t:
                out.append(_make_one_hot(7))
            elif "数据 / 数据库" in t:
                out.append(_make_one_hot(8))
            elif "其他" in t:
                out.append(_make_one_hot(9))
            elif "acme/tts-app" in t:
                out.append(_make_one_hot(0))
            elif "acme/ambiguous" in t:
                v = [0.0] * 10
                v[0] = 0.707
                v[2] = 0.707
                out.append(v)
            else:
                out.append(_make_one_hot(4))
        return out

    async def fake_completion(_messages: list[dict[str, str]], _model: str) -> str:
        return '{"category": "ai_agent"}'

    embed_client = EmbeddingClient(model="bge-m3", embed_fn=fake_embed)
    summarizer = AISummarizer(
        base_url="http://localhost:11434/v1",
        model="fake-llm",
        completion_fn=fake_completion,
    )
    manager = BatchClassifyManager()

    async def run_it() -> dict:
        await manager.start_batch(
            embedding_client=embed_client,
            summarizer=summarizer,
            scope="custom",
            force=True,
            llm_fallback=True,
            notes_db_path=notes_db,
        )
        while manager.get_status()["state"] == "running":
            await asyncio.sleep(0.02)
        return manager.get_status()

    status = asyncio.run(run_it())
    assert status["state"] == "completed"
    assert status["classified_embedding"] == 1
    assert status["classified_llm"] == 1
    assert status["skipped_manual"] == 1

    assert backend_db.get_user_meta("acme/tts-app", notes_db_path=notes_db)["category"] == "voice_audio"
    assert backend_db.get_user_meta("acme/tts-app", notes_db_path=notes_db)["category_source"] == "embedding"
    assert backend_db.get_user_meta("acme/ambiguous", notes_db_path=notes_db)["category"] == "ai_agent"
    assert backend_db.get_user_meta("acme/ambiguous", notes_db_path=notes_db)["category_source"] == "llm"
    assert backend_db.get_user_meta("acme/manual-repo", notes_db_path=notes_db)["category"] == "dev_tools"
    assert backend_db.get_user_meta("acme/manual-repo", notes_db_path=notes_db)["category_source"] == "manual"


def test_api_categories_similarity_and_semantic_search(tmp_path: Path) -> None:
    trending_db = tmp_path / "trending.db"
    notes_db = tmp_path / "user_notes.db"
    backend_db.init_user_notes_db(notes_db)

    backend_db.upsert_custom_repo(
        {
            "repo_full_name": "acme/voice-a",
            "name": "voice-a",
            "owner": "acme",
            "url": "https://github.com/acme/voice-a",
            "description": "TTS voice clone",
            "language": "Python",
            "stars": 5000,
            "forks": 200,
            "open_issues": 10,
            "topics": ["tts"],
            "default_branch": "main",
        },
        notes_db_path=notes_db,
    )
    backend_db.upsert_custom_repo(
        {
            "repo_full_name": "acme/voice-b",
            "name": "voice-b",
            "owner": "acme",
            "url": "https://github.com/acme/voice-b",
            "description": "Speech synthesis",
            "language": "Python",
            "stars": 15000,
            "forks": 400,
            "open_issues": 20,
            "topics": ["asr"],
            "default_branch": "main",
        },
        notes_db_path=notes_db,
    )
    backend_db.upsert_repo_embedding(
        "acme/voice-a", "bge-m3", "h1", [1.0, 0.0, 0.0], notes_db_path=notes_db
    )
    backend_db.upsert_repo_embedding(
        "acme/voice-b", "bge-m3", "h2", [0.9, 0.1, 0.0], notes_db_path=notes_db
    )

    async def fake_embed(texts: list[str], _model: str) -> list[list[float]]:
        return [[1.0, 0.0, 0.0] for _ in texts]

    app = create_app(
        trending_db_path=trending_db,
        notes_db_path=notes_db,
        embedding_client=EmbeddingClient(model="bge-m3", embed_fn=fake_embed),
    )
    client = TestClient(app)

    cats = client.get("/api/categories")
    assert cats.status_code == 200
    assert any(c["key"] == "voice_audio" for c in cats.json())

    patch_res = client.patch(
        "/api/repos/acme/voice-a/category", json={"category": "voice_audio"}
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["category"] == "voice_audio"
    assert patch_res.json()["category_source"] == "manual"

    list_res = client.get("/api/custom-repos?category=voice_audio&sort=stars")
    assert list_res.status_code == 200
    body = list_res.json()
    assert body["total"] == 1
    assert body["category_counts"]["voice_audio"] == 1
    assert body["category_counts"]["unclassified"] == 1

    sim_res = client.get("/api/repos/acme/voice-a/similar")
    assert sim_res.status_code == 200
    assert len(sim_res.json()) == 1
    assert sim_res.json()[0]["repo_full_name"] == "acme/voice-b"

    sem_res = client.get("/api/search/semantic?q=声音克隆&scope=custom")
    assert sem_res.status_code == 200
    sem_body = sem_res.json()
    assert sem_body["total"] == 2
    assert sem_body["items"][0]["repo_full_name"] == "acme/voice-a"
