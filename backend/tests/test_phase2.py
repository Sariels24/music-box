from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.db import database as db_mod
from app.db.database import create_db_engine, init_db
from app.db.models import Song, Tag, TagDimension
from app.main import create_app
from app.services.ai_service import apply_ai_result_to_song, build_tagging_prompt, load_ai_config


def _setup_test_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "phase2_test.db"
    engine = create_db_engine(db_file)
    init_db(engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(db_mod, "engine", engine)
    monkeypatch.setattr(db_mod, "SessionLocal", TestSession)
    app = create_app()
    return app, TestSession


def test_manual_tag_edit_lock_and_ai_protection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app, TestSession = _setup_test_app(tmp_path, monkeypatch)

    with TestSession() as db:
        db.add(
            Song(
                song_mid="mid_jay_01",
                title="夜曲",
                singer_names="周杰伦",
                album_name="十一月的萧邦",
                release_year=2005,
                is_liked=True,
            )
        )
        db.commit()

    with TestClient(app) as client:
        # 1. Fetch tag dimensions and pick R&B + 伤感
        dims = client.get("/api/tags/dimensions").json()
        genre_dim = next(d for d in dims if d["id"] == "genre")
        mood_dim = next(d for d in dims if d["id"] == "mood")
        rnb_id = next(t["id"] for t in genre_dim["tags"] if t["name"] == "R&B")
        sad_id = next(t["id"] for t in mood_dim["tags"] if t["name"] == "伤感")

        # 2. Manually assign R&B to genre (locks 'genre' automatically)
        r_put = client.put(
            "/api/songs/mid_jay_01/dimensions/genre",
            json={"tag_ids": [rnb_id], "lock": True},
        )
        assert r_put.status_code == 200
        body = r_put.json()
        assert "genre" in body["locked_dimensions"]
        assert any(t["name"] == "R&B" and t["source"] == "manual" for t in body["tags"])

        # 3. Update star rating & notes
        r_patch = client.patch(
            "/api/songs/mid_jay_01",
            json={"rating": 5, "notes": "最爱千禧华语 R&B"},
        )
        assert r_patch.status_code == 200
        assert r_patch.json()["rating"] == 5
        assert r_patch.json()["notes"] == "最爱千禧华语 R&B"

        # 4. Run AI result application: tries to overwrite locked 'genre' with Rock, ignores disabled 'mood',
        # and fills unlocked AI-enabled 'tempo' + 'language' + 'region'
        with TestSession() as db:
            song = db.get(Song, "mid_jay_01")
            assert song is not None
            all_dims = {d.id: d for d in db.scalars(select(TagDimension)).all()}
            all_tags = {(t.dimension_id, t.name): t for t in db.scalars(select(Tag)).all()}

            summary = apply_ai_result_to_song(
                db,
                song,
                {
                    "song_mid": "mid_jay_01",
                    "tags": {
                        "decade": ["00s"],
                        "language": ["国语"],
                        "region": ["港台"],
                        "tempo": ["中速"],
                        "genre": ["Rock", "Pop"],  # Should be IGNORED because genre is locked!
                        "mood": ["怀旧", "伤感"],   # Should be IGNORED because mood.is_ai_managed is False by default!
                    },
                    "confidence": 0.93,
                    "reason": "经典千禧周氏抒情R&B",
                },
                all_tags,
                all_dims,
            )
            db.commit()
            assert summary["skipped_locked_dims"] == 1
            assert summary["ai_status"] == "tagged"

        # Verify locked genre stayed R&B only, disabled mood stayed empty, while unlocked tempo/language/region got populated
        r_song = client.get("/api/songs/mid_jay_01").json()
        genre_names = [t["name"] for t in r_song["tags"] if t["dimension_id"] == "genre"]
        mood_names = [t["name"] for t in r_song["tags"] if t["dimension_id"] == "mood"]
        lang_names = [t["name"] for t in r_song["tags"] if t["dimension_id"] == "language"]
        tempo_names = [t["name"] for t in r_song["tags"] if t["dimension_id"] == "tempo"]
        assert genre_names == ["R&B"]
        assert mood_names == []
        assert lang_names == ["国语"]
        assert tempo_names == ["中速"]

        # Verify user can toggle is_ai_managed on any dimension via PATCH
        r_toggle = client.patch("/api/tags/dimensions/mood", json={"is_ai_managed": True})
        assert r_toggle.status_code == 200
        assert r_toggle.json()["is_ai_managed"] is True

        # 5. Unlock genre dimension
        r_unlock = client.delete("/api/songs/mid_jay_01/locks/genre")
        assert r_unlock.status_code == 200
        assert "genre" not in r_unlock.json()["locked_dimensions"]

        # 6. Custom tag CRUD + analytics details
        r_new_tag = client.post("/api/tags", json={"dimension_id": "custom", "name": "深夜单曲循环"})
        assert r_new_tag.status_code == 200
        tag_id = r_new_tag.json()["id"]

        r_rename = client.patch(f"/api/tags/{tag_id}", json={"name": "深夜循环"})
        assert r_rename.status_code == 200
        assert r_rename.json()["name"] == "深夜循环"

        r_del = client.delete(f"/api/tags/{tag_id}")
        assert r_del.status_code == 200

        r_analytics = client.get("/api/analytics/details")
        assert r_analytics.status_code == 200
        ad = r_analytics.json()
        assert ad["overview"]["total_songs"] == 1
        assert ad["ai_status_counts"]["tagged"] == 1
        assert sad_id > 0


def test_ai_settings_dpapi_masked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app, TestSession = _setup_test_app(tmp_path, monkeypatch)

    with TestClient(app) as client:
        r_put = client.put(
            "/api/settings/ai",
            json={
                "provider_preset": "deepseek",
                "base_url": "https://api.deepseek.com/v1",
                "api_key": "sk-secret-998877665544",
                "model": "deepseek-chat",
                "batch_size": 12,
            },
        )
        assert r_put.status_code == 200
        data = r_put.json()
        assert data["has_api_key"] is True
        assert data["api_key_masked"] == "sk-s****5544"
        assert "api_key" not in data

        # Ensure backend internal load decrypts back accurately
        with TestSession() as db:
            cfg = load_ai_config(db, include_secret=True)
            assert cfg["api_key"] == "sk-secret-998877665544"
            assert cfg["batch_size"] == 12


def test_build_tagging_prompt_handles_json_braces() -> None:
    sys_prompt, user_prompt = build_tagging_prompt(
        [{"song_mid": "m1", "title": "晴天", "singer": "周杰伦"}],
        [
            {"id": "genre", "name": "风格", "is_multi_select": True, "tags": ["Pop", "R&B"]},
            {"id": "tempo", "name": "节奏", "is_multi_select": False, "tags": ["舒缓", "中速"]},
        ],
    )
    assert '"items"' in sys_prompt
    assert "晴天" in user_prompt
