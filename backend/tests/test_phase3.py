from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import sessionmaker

from app.adapters.qqmusic_mcp import ReadOnlyGuardError
from app.db import database as db_mod
from app.db.database import create_db_engine, init_db
from app.db.models import SmartPlaylist, Song
from app.main import create_app
from app.routers.smart_playlists import get_writeback_service
from app.services.sync_service import normalize_song_payload, upsert_song_from_payload
from app.services.writeback_service import WritebackService


class MockWriteAdapter:
    def __init__(self) -> None:
        self.read_only_mode = False
        self.write_enabled = False
        self.playlists: list[dict[str, Any]] = [
            {"directory_id": 201, "playlist_id": 6553293044, "name": "我喜欢", "song_count": 3},
        ]
        self.playlist_songs: dict[int, list[dict[str, Any]]] = {}
        self.next_dir_id = 30

    def has_local_session(self) -> bool:
        return True

    async def list_tools(self) -> list[dict[str, Any]]:
        return []

    async def call_tool(self, tool_name: str, arguments: dict[str, Any] | None = None) -> Any:
        return {}

    async def get_status(self) -> dict[str, Any]:
        return {
            "authenticated": True,
            "write_enabled": self.write_enabled,
            "write_capability_detail": "ok" if self.write_enabled else "not probed",
        }

    async def probe_write(self) -> dict[str, Any]:
        self.write_enabled = True
        return {"write_enabled": True, "detail": "probe passed"}

    async def list_playlists(self) -> dict[str, Any]:
        return {"result": self.playlists}

    async def get_playlist(self, directory_id: str | int) -> dict[str, Any]:
        return {"songs": self.playlist_songs.get(int(directory_id), [])}

    async def create_playlist(self, name: str) -> dict[str, Any]:
        dir_id = self.next_dir_id
        self.next_dir_id += 1
        tid = 990000 + dir_id
        pl = {"directory_id": dir_id, "playlist_id": tid, "name": name, "song_count": 0}
        self.playlists.append(pl)
        self.playlist_songs[dir_id] = []
        return pl

    async def add_songs(self, directory_id: int, songs: list[dict[str, Any]]) -> dict[str, Any]:
        assert len(songs) <= 20
        bucket = self.playlist_songs.setdefault(int(directory_id), [])
        bucket.extend(songs)
        return {"added": len(songs)}

    async def remove_songs(self, directory_id: int, songs: list[dict[str, Any]]) -> dict[str, Any]:
        remove_mids = {s["mid"] for s in songs}
        bucket = self.playlist_songs.setdefault(int(directory_id), [])
        self.playlist_songs[int(directory_id)] = [s for s in bucket if s["mid"] not in remove_mids]
        return {"removed": len(songs)}

    async def export_liked(self) -> dict[str, Any]:
        return {}

    async def get_export_summary(self, export_id: str) -> dict[str, Any]:
        return {}

    async def get_export_page(self, export_id: str, page: int = 1, page_size: int = 100) -> dict[str, Any]:
        return {}

    async def enrich_export_page(self, export_id: str, page: int = 1, page_size: int = 20, include_lyrics: bool = False, force_refresh: bool = False) -> dict[str, Any]:
        return {}

    async def get_song_detail(self, mid: str) -> dict[str, Any]:
        return {}

    async def get_lyrics(self, mid: str) -> dict[str, Any]:
        return {}

    async def analyze_library(self) -> dict[str, Any]:
        return {}


def _setup_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "phase3_test.db"
    engine = create_db_engine(db_file)
    init_db(engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(db_mod, "engine", engine)
    monkeypatch.setattr(db_mod, "SessionLocal", TestSession)
    app = create_app()
    return app, TestSession


def test_free_qq_numeric_metadata_rule_tagging(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, TestSession = _setup_app(tmp_path, monkeypatch)

    with TestSession() as db:
        samples = [
            {
                "mid": "m_mandarin_folk",
                "id": 1001,
                "name": "成都",
                "singer": [{"name": "赵雷"}],
                "time_public": "2016-12-21",
                "language": 0,  # Numeric 0 = 国语 (must NOT be dropped as falsy!)
                "genre": 23,    # 23 = 民谣
                "bpm": 68,      # 舒缓
            },
            {
                "mid": "m_jp_rock",
                "id": 1002,
                "name": "unravel",
                "singer": [{"name": "TK from 凛冽时雨"}],
                "time_public": "2014-07-23",
                "language": 3,  # 日语 -> region 日本
                "genre": 36,    # Rock
                "bpm": 122,     # 轻快
            },
            {
                "mid": "m_jp_edm_live",
                "id": 1003,
                "name": "INTERNET OVERDOSE (Live)",
                "singer": [{"name": "Aiobahn"}],
                "time_public": "2021-04-29",
                "language": 3,
                "genre": 51,    # 电子
                "bpm": 88,      # 中速
            },
        ]
        for raw in samples:
            norm = normalize_song_payload(raw)
            assert norm is not None
            upsert_song_from_payload(db, norm, is_liked=True, mark_enriched=True)
        db.commit()

        s1 = db.get(Song, "m_mandarin_folk")
        assert s1 is not None
        t1 = {(st.tag.dimension_id, st.tag.name) for st in s1.song_tags}
        assert ("decade", "10s") in t1
        assert ("language", "国语") in t1
        assert ("region", "中国大陆") in t1
        assert ("genre", "民谣") in t1
        assert ("tempo", "舒缓") in t1
        assert ("version", "原版") in t1

        s2 = db.get(Song, "m_jp_rock")
        assert s2 is not None
        t2 = {(st.tag.dimension_id, st.tag.name) for st in s2.song_tags}
        assert ("language", "日语") in t2
        assert ("region", "日本") in t2
        assert ("genre", "Rock") in t2
        assert ("tempo", "轻快") in t2

        s3 = db.get(Song, "m_jp_edm_live")
        assert s3 is not None
        t3 = {(st.tag.dimension_id, st.tag.name) for st in s3.song_tags}
        assert ("decade", "20s") in t3
        assert ("genre", "电子") in t3
        assert ("version", "Live") in t3


def test_smart_playlist_rules_and_guarded_writeback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app, TestSession = _setup_app(tmp_path, monkeypatch)
    mock_adapter = MockWriteAdapter()
    wb_service = WritebackService(adapter=mock_adapter)
    app.dependency_overrides[get_writeback_service] = lambda: wb_service

    with TestSession() as db:
        for idx, raw in enumerate(
            [
                {"mid": "mid_01", "id": 101, "name": "晴天", "singer": [{"name": "周杰伦"}], "time_public": "2003-07-31", "language": 0, "genre": 1},
                {"mid": "mid_02", "id": 102, "name": "夜曲 (Live)", "singer": [{"name": "周杰伦"}], "time_public": "2005-11-01", "language": 0, "genre": 1},
                {"mid": "mid_03", "id": 103, "name": "unravel", "singer": [{"name": "TK"}], "time_public": "2014-07-23", "language": 3, "genre": 36},
            ],
            start=1,
        ):
            norm = normalize_song_payload(raw)
            assert norm is not None
            upsert_song_from_payload(db, norm, is_liked=True, liked_order=idx, mark_enriched=True)
        db.commit()

    with TestClient(app) as client:
        # 1. Create Smart Playlist: 2000-2009 + 国语 + exclude Live
        r_create = client.post(
            "/api/smart-playlists",
            json={
                "name": "千禧华语原版精选",
                "match_mode": "ALL",
                "rules": [
                    {"field": "year", "op": "between", "value": [2000, 2009]},
                    {"field": "tag:language", "op": "in", "value": ["国语"]},
                    {"field": "tag:version", "op": "not_in", "value": ["Live"]},
                ],
                "auto_include_new": True,
                "sync_to_qq": False,
            },
        )
        assert r_create.status_code == 200
        sp = r_create.json()
        assert sp["matched_count"] == 1
        sp_id = sp["id"]

        # 2. Preview sync before probe -> shows write_enabled=False, add_count=1
        r_prev = client.post(f"/api/smart-playlists/{sp_id}/sync-preview", json={"remove_extraneous": False})
        assert r_prev.status_code == 200
        prev = r_prev.json()
        assert prev["write_enabled"] is False
        assert prev["will_create_playlist"] is True
        assert prev["add_count"] == 1
        preview_hash = prev["preview_hash"]

        # 3. Apply before probe MUST fail
        r_fail = client.post(
            f"/api/smart-playlists/{sp_id}/sync-apply",
            json={"preview_hash": preview_hash, "remove_extraneous": False},
        )
        assert r_fail.status_code == 502

        # 4. Run probe, then apply with valid preview_hash -> succeeds!
        r_probe = client.post("/api/writeback/probe")
        assert r_probe.status_code == 200

        r_apply = client.post(
            f"/api/smart-playlists/{sp_id}/sync-apply",
            json={"preview_hash": preview_hash, "remove_extraneous": False},
        )
        assert r_apply.status_code == 200
        applied = r_apply.json()
        assert applied["synchronized"] is True
        assert applied["added"] == 1
        assert applied["h5_url"].startswith("https://i2.y.qq.com/a/playlist/")

        # 5. Re-preview now shows 0 additions (idempotent!)
        r_prev2 = client.post(f"/api/smart-playlists/{sp_id}/sync-preview", json={"remove_extraneous": False})
        assert r_prev2.json()["add_count"] == 0
        assert r_prev2.json()["will_create_playlist"] is False

        # 6. Schedule & PIN endpoints
        r_sched = client.put(
            "/api/system/schedule",
            json={"enabled": True, "interval_minutes": 180, "auto_enrich": True},
        )
        assert r_sched.status_code == 200
        assert r_sched.json()["enabled"] is True

        r_pin = client.put("/api/system/security/pin", json={"pin": "2468"})
        assert r_pin.status_code == 200
        assert r_pin.json()["pin_enabled"] is True

        assert client.post("/api/system/security/verify-pin", json={"pin": "2468"}).status_code == 200
        assert client.post("/api/system/security/verify-pin", json={"pin": "0000"}).status_code == 401

        # 7. Regression check: async start_enrichment runs inside event loop without RuntimeError
        r_enrich = client.post("/api/sync/enrich/start", json={"scope": "unenriched"})
        assert r_enrich.status_code == 200
        assert r_enrich.json()["status"] in ("running", "completed")


@pytest.mark.asyncio
async def test_writeback_permanently_blocks_liked_playlist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, TestSession = _setup_app(tmp_path, monkeypatch)
    mock_adapter = MockWriteAdapter()
    mock_adapter.write_enabled = True
    wb = WritebackService(adapter=mock_adapter)

    with TestSession() as db:
        sp = SmartPlaylist(name="危险测试", match_mode="ALL", rules_json="[]", qq_dir_id="201")
        db.add(sp)
        db.commit()
        with pytest.raises(ReadOnlyGuardError):
            await wb.preview_sync(db, sp)
