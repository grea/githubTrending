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


def test_missing_llm_config_falls_back_cleanly_and_word_boundary_match(tmp_path: Path) -> None:
    notes_db = tmp_path / "user_notes.db"
    backend_db.init_user_notes_db(notes_db)
    backend_db.upsert_custom_repo(
        {
            "repo_full_name": "acme/ambig-no-llm",
            "name": "ambig-no-llm",
            "owner": "acme",
            "url": "https://github.com/acme/ambig-no-llm",
            "description": "Hybrid audio + agent tool",
            "language": "Python",
            "stars": 500,
            "forks": 10,
            "open_issues": 1,
            "topics": [],
            "default_branch": "main",
        },
        notes_db_path=notes_db,
    )

    async def fake_embed(texts: list[str], _model: str) -> list[list[float]]:
        out: list[list[float]] = []
        for idx, t in enumerate(texts):
            if "acme/ambig-no-llm" in t:
                v = [0.0] * 10
                v[0] = 0.71
                v[1] = 0.70
                out.append(v)
            else:
                out.append(_make_one_hot(idx))
        return out

    # LLM_BASE_URL intentionally empty -> validate_config() raises AISummarizerConfigError
    unconfigured_llm = AISummarizer(base_url="", model="")
    embed_client = EmbeddingClient(model="bge-m3", embed_fn=fake_embed)
    manager = BatchClassifyManager()

    async def run_batch() -> dict:
        await manager.start_batch(
            embedding_client=embed_client,
            summarizer=unconfigured_llm,
            scope="custom",
            force=True,
            llm_fallback=True,
            notes_db_path=notes_db,
        )
        while manager.get_status()["state"] == "running":
            await asyncio.sleep(0.02)
        return manager.get_status()

    status = asyncio.run(run_batch())
    assert status["state"] == "completed"
    assert status["failed"] == 0
    assert status["classified_embedding"] == 1
    meta = backend_db.get_user_meta("acme/ambig-no-llm", notes_db_path=notes_db)
    assert meta["category"] == "voice_audio"
    assert meta["category_source"] == "embedding"

    # Word-boundary fallback must not match "other" inside "another"
    async def fake_chat(_messages: list[dict[str, str]], _model: str) -> str:
        return "This is another project focused on dev_tools."

    llm = AISummarizer(base_url="http://localhost:11434/v1", model="fake", completion_fn=fake_chat)
    picked = asyncio.run(llm.classify_repo({"repo_full_name": "acme/x"}))
    assert picked == "dev_tools"


def test_note_put_preserves_auto_category_allows_clear_and_canonicalizes_case(
    tmp_path: Path,
) -> None:
    trending_db = tmp_path / "trending.db"
    notes_db = tmp_path / "user_notes.db"
    backend_db.init_user_notes_db(notes_db)
    backend_db.upsert_custom_repo(
        {
            "repo_full_name": "Acme/VoiceApp",
            "name": "VoiceApp",
            "owner": "Acme",
            "url": "https://github.com/Acme/VoiceApp",
            "description": "TTS app",
            "language": "Python",
            "stars": 100,
            "forks": 5,
            "open_issues": 1,
            "topics": ["tts"],
            "default_branch": "main",
        },
        notes_db_path=notes_db,
    )
    backend_db.upsert_repo_category(
        "Acme/VoiceApp",
        category="voice_audio",
        category_source="embedding",
        category_score=0.88,
        notes_db_path=notes_db,
    )

    app = create_app(trending_db_path=trending_db, notes_db_path=notes_db)
    client = TestClient(app)

    # Updating status with lowercase URL without category field preserves embedding source & canonicalizes name
    res = client.put(
        "/api/repos/acme/voiceapp/note",
        json={"status": "to_try", "custom_tags": ["#keep"], "notes_markdown": "hi"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["repo_full_name"] == "Acme/VoiceApp"
    assert body["category"] == "voice_audio"
    assert body["category_source"] == "embedding"
    assert body["category_score"] == 0.88

    # Explicitly passing category: null clears the category
    clear_res = client.put(
        "/api/repos/acme/voiceapp/note",
        json={
            "status": "to_try",
            "custom_tags": ["#keep"],
            "notes_markdown": "hi",
            "category": None,
        },
    )
    assert clear_res.status_code == 200
    cleared = clear_res.json()
    assert cleared["category"] is None
    assert cleared["category_source"] is None
    assert cleared["category_score"] is None


def test_batch_classify_model_switch_and_queue_coalescing(tmp_path: Path) -> None:
    notes_db = tmp_path / "user_notes.db"
    backend_db.init_user_notes_db(notes_db)
    for name in ("acme/r1", "acme/r2"):
        backend_db.upsert_custom_repo(
            {
                "repo_full_name": name,
                "name": name.split("/")[1],
                "owner": "acme",
                "url": f"https://github.com/{name}",
                "description": "Voice synthesis tool",
                "language": "Python",
                "stars": 100,
                "forks": 1,
                "open_issues": 0,
                "topics": ["tts"],
                "default_branch": "main",
            },
            notes_db_path=notes_db,
        )

    gate = asyncio.Event()

    async def slow_embed(texts: list[str], model: str) -> list[list[float]]:
        if not gate.is_set() and any("acme/r1" in t for t in texts):
            await gate.wait()
        out: list[list[float]] = []
        for t in texts:
            if "语音 / 音频" in t:
                out.append(_make_one_hot(0))
            elif "开发工具" in t:
                out.append(_make_one_hot(1))
            elif "acme/r1" in t or "acme/r2" in t:
                out.append(_make_one_hot(0 if model == "model-a" else 1))
            else:
                out.append(_make_one_hot(9))
        return out

    manager = BatchClassifyManager()

    async def run_queued() -> None:
        client_a = EmbeddingClient(model="model-a", embed_fn=slow_embed)
        # Start classifying r1, queue r2 while r1 is running
        st1 = await manager.start_batch(
            embedding_client=client_a,
            scope="custom",
            repo_names=["acme/r1"],
            llm_fallback=False,
            notes_db_path=notes_db,
        )
        assert st1["state"] == "running"
        st2 = await manager.start_batch(
            embedding_client=client_a,
            scope="custom",
            repo_names=["acme/r2"],
            llm_fallback=False,
            notes_db_path=notes_db,
            queue_if_running=True,
        )
        assert st2["already_running"] is True
        gate.set()
        for _ in range(100):
            if (
                manager.get_status()["state"] != "running"
                and backend_db.get_user_meta("acme/r2", notes_db_path=notes_db)["category"]
                is not None
            ):
                break
            await asyncio.sleep(0.02)

        assert backend_db.get_user_meta("acme/r1", notes_db_path=notes_db)["category"] == "voice_audio"
        assert backend_db.get_user_meta("acme/r2", notes_db_path=notes_db)["category"] == "voice_audio"

        # Switching model (without force=True) must re-classify instead of skipping
        client_b = EmbeddingClient(model="model-b", embed_fn=slow_embed)
        await manager.start_batch(
            embedding_client=client_b,
            scope="custom",
            force=False,
            llm_fallback=False,
            notes_db_path=notes_db,
        )
        while manager.get_status()["state"] == "running":
            await asyncio.sleep(0.02)
        assert backend_db.get_user_meta("acme/r1", notes_db_path=notes_db)["category"] == "dev_tools"
        assert backend_db.get_user_meta("acme/r2", notes_db_path=notes_db)["category"] == "dev_tools"

    asyncio.run(run_queued())


def test_api_all_repos_merges_trending_and_custom_by_category(tmp_path: Path) -> None:
    from scraper import db as scraper_db

    trending_db = tmp_path / "trending.db"
    notes_db = tmp_path / "user_notes.db"
    backend_db.init_user_notes_db(notes_db)

    scraper_db.save_scraped_items(
        [
            {
                "repo_full_name": "acme/day1-voice",
                "description": "Day 1 TTS repo",
                "language": "Python",
                "rank": 1,
                "stars_total": 3000,
                "stars_today": 100,
                "default_branch": "main",
            }
        ],
        snapshot_date="2026-12-20",
        db_path=trending_db,
    )
    scraper_db.save_scraped_items(
        [
            {
                "repo_full_name": "acme/day2-agent",
                "description": "Day 2 AI agent repo",
                "language": "TypeScript",
                "rank": 1,
                "stars_total": 8000,
                "stars_today": 250,
                "default_branch": "main",
            },
            {
                "repo_full_name": "acme/both-repo",
                "description": "In trending and custom",
                "language": "Rust",
                "rank": 2,
                "stars_total": 5000,
                "stars_today": 90,
                "default_branch": "main",
            },
        ],
        snapshot_date="2026-12-21",
        db_path=trending_db,
    )

    backend_db.upsert_custom_repo(
        {
            "repo_full_name": "acme/custom-voice",
            "name": "custom-voice",
            "owner": "acme",
            "url": "https://github.com/acme/custom-voice",
            "description": "Custom voice clone",
            "language": "Python",
            "stars": 12000,
            "forks": 300,
            "open_issues": 12,
            "topics": ["tts"],
            "default_branch": "main",
        },
        notes_db_path=notes_db,
    )
    backend_db.upsert_custom_repo(
        {
            "repo_full_name": "acme/both-repo",
            "name": "both-repo",
            "owner": "acme",
            "url": "https://github.com/acme/both-repo",
            "description": "Updated custom description",
            "language": "Rust",
            "stars": 6500,
            "forks": 150,
            "open_issues": 3,
            "topics": ["cli"],
            "default_branch": "main",
        },
        notes_db_path=notes_db,
    )

    backend_db.upsert_repo_category(
        "acme/day1-voice", "voice_audio", "embedding", 0.9, notes_db_path=notes_db
    )
    backend_db.upsert_repo_category(
        "acme/custom-voice", "voice_audio", "manual", None, notes_db_path=notes_db
    )
    backend_db.upsert_repo_category(
        "acme/day2-agent", "ai_agent", "embedding", 0.85, notes_db_path=notes_db
    )
    backend_db.upsert_repo_category(
        "acme/both-repo", "dev_tools", "rule", None, notes_db_path=notes_db
    )

    app = create_app(trending_db_path=trending_db, notes_db_path=notes_db)
    client = TestClient(app)

    # All repos across all days + custom, deduplicated and sorted by stars DESC
    all_res = client.get("/api/repos")
    assert all_res.status_code == 200
    all_body = all_res.json()
    assert all_body["total"] == 4
    assert all_body["category_counts"] == {
        "voice_audio": 2,
        "ai_agent": 1,
        "dev_tools": 1,
    }
    assert [it["repo_full_name"] for it in all_body["items"]] == [
        "acme/custom-voice",
        "acme/day2-agent",
        "acme/both-repo",
        "acme/day1-voice",
    ]
    both_item = next(
        it for it in all_body["items"] if it["repo_full_name"] == "acme/both-repo"
    )
    assert both_item["is_trending"] is True
    assert both_item["is_custom"] is True
    assert both_item["stars"] == 6500

    # Category filter returns both historical day1 trending and custom repo in voice_audio
    voice_res = client.get("/api/repos?category=voice_audio")
    assert voice_res.status_code == 200
    voice_body = voice_res.json()
    assert voice_body["total"] == 2
    assert [it["repo_full_name"] for it in voice_body["items"]] == [
        "acme/custom-voice",
        "acme/day1-voice",
    ]
    # Faceted category_counts still reflects all categories under current filters
    assert voice_body["category_counts"]["ai_agent"] == 1

    # Source filter
    custom_only = client.get("/api/repos?source=custom")
    assert custom_only.status_code == 200
    assert custom_only.json()["total"] == 2
    assert all(it["is_custom"] for it in custom_only.json()["items"])

    trending_only = client.get("/api/repos?source=trending")
    assert trending_only.status_code == 200
    assert trending_only.json()["total"] == 3
    assert all(it["is_trending"] for it in trending_only.json()["items"])

    # Invalid source returns 422
    bad_source = client.get("/api/repos?source=invalid")
    assert bad_source.status_code == 422
