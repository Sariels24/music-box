from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.adapters.qqmusic_mcp import QQMusicMCPAdapter, ReadOnlyGuardError
from app.db.database import create_db_engine, init_db
from app.db.models import QQPlaylist, Song, SongDimensionLock, SongTag, Tag
from app.main import create_app
from app.routers.library import get_mcp_adapter
from app.services.sync_service import SyncService, export_local_backup
from app.utils.dpapi import mask_secret, protect_secret, unprotect_secret


class MockQQMusicAdapter:
    def __init__(self) -> None:
        self.read_only_mode = True
        self.calls: list[tuple[str, Any]] = []
        self.liked_songs: list[dict[str, Any]] = [
            {
                "song_mid": "0039MnYb0qxYhV",
                "song_id": "97773",
                "title": "晴天",
                "singers": [{"name": "周杰伦", "mid": "0025NhlN2yWrP4"}],
                "album": {"name": "叶惠美", "mid": "000MkMni19ClKG"},
                "duration_sec": 269,
                "release_date": "2003-07-31",
                "language": "国语",
            },
            {
                "song_mid": "001MockLiveSong",
                "song_id": "10002",
                "title": "夜曲 (Live)",
                "singer_name": "周杰伦",
                "album_name": "十一月的萧邦",
                "interval": 226,
                "publish_time": "2005-11-01",
                "lan": "Mandarin",
                "is_live": True,
            },
            {
                "song_mid": "001MockCantonese",
                "song_id": "10003",
                "title": "富士山下",
                "singers": [{"name": "陈奕迅"}],
                "album_name": "What's Going On...?",
                "duration": 259,
                "release_date": "2006-11-24",
                "language": "粤语",
            },
        ]

    def has_local_session(self) -> bool:
        return True

    async def list_tools(self) -> list[dict[str, Any]]:
        return [{"name": "qqmusic_status", "description": "mock", "inputSchema": {}}]

    async def call_tool(self, tool_name: str, arguments: dict[str, Any] | None = None) -> Any:
        self.calls.append((tool_name, arguments))
        return {}

    async def get_status(self) -> dict[str, Any]:
        self.calls.append(("qqmusic_status", None))
        return {"logged_in": True, "user": "mock_user"}

    async def export_liked(self) -> dict[str, Any]:
        self.calls.append(("qqmusic_export_liked", None))
        return {"export_id": "exp_001", "total_songs": len(self.liked_songs)}

    async def get_export_summary(self, export_id: str) -> dict[str, Any]:
        self.calls.append(("qqmusic_get_export_summary", export_id))
        return {"export_id": export_id, "total_songs": len(self.liked_songs)}

    async def get_export_page(self, export_id: str, page: int = 1, page_size: int = 100) -> dict[str, Any]:
        self.calls.append(("qqmusic_get_export_page", (export_id, page, page_size)))
        start = (page - 1) * page_size
        return {"songs": self.liked_songs[start : start + page_size]}

    async def enrich_export_page(
        self,
        export_id: str,
        page: int = 1,
        page_size: int = 20,
        include_lyrics: bool = False,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        self.calls.append(("qqmusic_enrich_export_page", (export_id, page, page_size)))
        start = (page - 1) * page_size
        chunk = self.liked_songs[start : start + page_size]
        # Mirror qqmusic-mcp v1.1.0 nested enriched payload structure
        return {
            "songs": [
                {
                    "song": {
                        "mid": s.get("song_mid") or s.get("mid"),
                        "song_id": s.get("song_id"),
                        "name": s.get("title"),
                        "singers": [s.get("singer_name")] if s.get("singer_name") else ["周杰伦"],
                        "album": s.get("album_name") or "",
                        "duration_seconds": s.get("duration_sec") or s.get("interval") or s.get("duration") or 0,
                    },
                    "title": s.get("title"),
                    "publish_date": s.get("release_date") or s.get("publish_time"),
                    "language": s.get("language") or s.get("lan"),
                    "tags": ["live"] if s.get("is_live") else [],
                }
                for s in chunk
            ]
        }

    async def list_playlists(self) -> dict[str, Any]:
        self.calls.append(("qqmusic_list_playlists", None))
        return {
            "result": [
                {"directory_id": 205, "playlist_id": None, "name": "QZone背景音乐", "song_count": 0},
                {"directory_id": 201, "playlist_id": "201", "name": "我喜欢", "song_count": len(self.liked_songs)},
                {"directory_id": 12, "playlist_id": "8899001", "name": "深夜常听", "song_count": 1},
            ]
        }

    async def get_playlist(self, directory_id: str | int) -> dict[str, Any]:
        self.calls.append(("qqmusic_get_playlist", str(directory_id)))
        if str(directory_id) == "12":
            return {"songs": [self.liked_songs[0]]}
        return {"songs": []}

    async def get_song_detail(self, mid: str) -> dict[str, Any]:
        return {}

    async def get_lyrics(self, mid: str) -> dict[str, Any]:
        return {}

    async def analyze_library(self) -> dict[str, Any]:
        return {}


def test_readonly_guard_blocks_write_tools() -> None:
    adapter = QQMusicMCPAdapter(read_only_mode=True)
    with pytest.raises(ReadOnlyGuardError):
        adapter._assert_tool_allowed("qqmusic_add_songs", {"directory_id": "12"})
    with pytest.raises(ReadOnlyGuardError):
        adapter._assert_tool_allowed("qqmusic_create_playlist", {"name": "test"})

    # Even when read_only_mode is False, writing to "我喜欢" (201) is permanently forbidden.
    write_adapter = QQMusicMCPAdapter(read_only_mode=False)
    with pytest.raises(ReadOnlyGuardError):
        write_adapter._assert_tool_allowed("qqmusic_remove_songs", {"directory_id": "201"})


def test_dpapi_roundtrip_and_mask() -> None:
    secret = "sk-test-1234567890abcdef"
    enc = protect_secret(secret)
    assert enc.startswith("dpapi:")
    assert secret not in enc
    assert unprotect_secret(enc) == secret
    assert mask_secret(secret) == "sk-t****cdef"


@pytest.mark.asyncio
async def test_readonly_sync_rule_tags_lock_and_backup(tmp_path: Path) -> None:
    db_file = tmp_path / "test_musicbox.db"
    engine = create_db_engine(db_file)
    init_db(engine)
    SessionMaker = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    mock_adapter = MockQQMusicAdapter()
    service = SyncService(mock_adapter)

    with SessionMaker() as db:
        run = await service.run_readonly_sync(db, include_playlists=True, enrich_metadata=True)
        assert run.status == "completed"
        stats = json.loads(run.stats_json)
        assert stats["liked_total"] == 3
        assert stats["new_songs"] == 3
        assert stats["playlists_synced"] == 1
        assert stats["enriched_songs"] == 3

        # Verify deterministic rule tags (decade, language, version)
        song_live = db.get(Song, "001MockLiveSong")
        assert song_live is not None
        live_tag_map = {(st.tag.dimension_id, st.tag.name) for st in song_live.song_tags}
        assert ("decade", "00s") in live_tag_map
        assert ("language", "国语") in live_tag_map
        assert ("version", "Live") in live_tag_map

        # Lock 'language' dimension manually and verify re-sync does not overwrite it
        lang_tags = db.scalars(select(Tag).where(Tag.dimension_id == "language")).all()
        cantonese = next(t for t in lang_tags if t.name == "粤语")
        db.query(SongTag).filter(
            SongTag.song_mid == song_live.song_mid,
            SongTag.tag_id.in_([t.id for t in lang_tags]),
        ).delete(synchronize_session=False)
        db.add(SongTag(song_mid=song_live.song_mid, tag_id=cantonese.id, source="manual"))
        db.add(SongDimensionLock(song_mid=song_live.song_mid, dimension_id="language"))
        db.commit()

        # Re-sync with incremental new song and verify lock is respected
        mock_adapter.liked_songs.append(
            {
                "song_mid": "001NewLiked2024",
                "title": "新收藏歌曲",
                "singer_name": "陶喆",
                "release_date": "2024-05-01",
                "language": "国语",
            }
        )
        run2 = await service.run_readonly_sync(db, include_playlists=True, enrich_metadata=False)
        stats2 = json.loads(run2.stats_json)
        assert stats2["new_liked"] == 1
        assert stats2["liked_total"] == 4

        db.expire_all()
        song_live_reloaded = db.get(Song, "001MockLiveSong")
        assert song_live_reloaded is not None
        reloaded_langs = [st.tag.name for st in song_live_reloaded.song_tags if st.tag.dimension_id == "language"]
        assert reloaded_langs == ["粤语"]

        # Verify deleting a playlist on QQ Music removes the playlist AND prunes songs that only lived there,
        # and unliking a song not in any playlist completely deletes it from local library.
        db.add(Song(song_mid="001OnlyInDeletedPlaylist", title="仅在已删歌单", singer_names="测试", is_liked=False))
        db.flush()
        from app.db.models import QQPlaylistSong
        db.add(QQPlaylistSong(dir_id="12", song_mid="001OnlyInDeletedPlaylist", position=99))
        db.commit()

        # Also remove '001NewLiked2024' from liked_songs (and it is in no other playlist)
        mock_adapter.liked_songs = [s for s in mock_adapter.liked_songs if s["song_mid"] != "001NewLiked2024"]

        async def _list_playlists_after_delete() -> dict[str, Any]:
            return {
                "result": [
                    {"directory_id": 201, "playlist_id": "201", "name": "我喜欢", "song_count": len(mock_adapter.liked_songs)},
                ]
            }

        mock_adapter.list_playlists = _list_playlists_after_delete  # type: ignore[method-assign]
        run3 = await service.run_readonly_sync(db, include_playlists=True, enrich_metadata=False)
        stats3 = json.loads(run3.stats_json)
        assert stats3["playlists_removed"] >= 1
        assert stats3["songs_removed"] == 2
        assert db.get(QQPlaylist, "12") is None
        assert db.get(Song, "001OnlyInDeletedPlaylist") is None
        assert db.get(Song, "001NewLiked2024") is None
        # Songs still in "我喜欢" remain intact
        assert db.get(Song, "0039MnYb0qxYhV") is not None

        # Verify local JSON & CSV backup export
        backup = export_local_backup(db, backup_dir=tmp_path / "backups")
        assert backup["song_count"] == 3
        assert Path(backup["json_path"]).is_file()
        assert Path(backup["csv_path"]).is_file()


def test_api_filtering_and_overview(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_file = tmp_path / "api_test.db"
    engine = create_db_engine(db_file)
    init_db(engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    from app.db import database as db_mod

    monkeypatch.setattr(db_mod, "engine", engine)
    monkeypatch.setattr(db_mod, "SessionLocal", TestSession)

    app = create_app()
    mock_adapter = MockQQMusicAdapter()
    app.dependency_overrides[get_mcp_adapter] = lambda: mock_adapter

    with TestClient(app) as client:
        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        assert r_health.json()["read_only_mode"] is True

        r_sync = client.post("/api/sync/readonly", json={"include_playlists": True, "enrich_metadata": True})
        assert r_sync.status_code == 200
        assert r_sync.json()["status"] == "completed"

        # Filter by 00s + 国语 + exclude Live
        r_songs = client.get(
            "/api/songs",
            params=[
                ("tag_filters", "decade:00s"),
                ("tag_filters", "language:国语"),
                ("exclude_tags", "version:Live"),
            ],
        )
        assert r_songs.status_code == 200
        data = r_songs.json()
        assert data["total"] == 1
        assert data["items"][0]["title"] == "晴天"
        assert data["items"][0]["h5_url"] == "https://i2.y.qq.com/a/song/0039MnYb0qxYhV"

        r_overview = client.get("/api/analytics/overview")
        assert r_overview.status_code == 200
        ov = r_overview.json()
        assert ov["total_songs"] == 3
        assert ov["liked_songs"] == 3
        assert ov["unorganized_liked_songs"] == 2
