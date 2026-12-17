from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import sessionmaker

from app.db import database as db_mod
from app.db.database import create_db_engine, init_db
from app.db.models import QQPlaylist, QQPlaylistSong, Song
from app.main import create_app
from app.routers.search import get_collect_adapter, get_search_adapter


class MockSearchCollectAdapter:
    def __init__(self, write_enabled: bool = True) -> None:
        self.read_only_mode = False
        self.write_enabled = write_enabled
        self.added_calls: list[tuple[int, list[dict[str, Any]]]] = []

    def has_local_session(self) -> bool:
        return True

    async def get_status(self) -> dict[str, Any]:
        return {"authenticated": True, "write_enabled": self.write_enabled}

    async def search_songs(self, query: str, page: int = 1, page_size: int = 20) -> dict[str, Any]:
        return {
            "query": query,
            "page": page,
            "page_size": page_size,
            "total": 2,
            "songs": [
                {
                    "mid": "mid_existing",
                    "song_id": 1001,
                    "song_type": 0,
                    "name": "晴天",
                    "singers": ["周杰伦"],
                    "album": "叶惠美",
                    "album_mid": "alb1",
                    "duration_seconds": 269,
                },
                {
                    "mid": "002MockLemon01",
                    "song_id": 2002,
                    "song_type": 0,
                    "name": "Lemon",
                    "singers": ["米津玄師"],
                    "album": "Lemon",
                    "album_mid": "alb2",
                    "duration_seconds": 255,
                },
            ],
        }

    async def get_song_detail(self, mid: str) -> dict[str, Any]:
        return {
            "mid": mid,
            "id": 2002,
            "name": "Lemon",
            "singer": [{"name": "米津玄師"}],
            "time_public": "2018-03-14",
            "language": 3,
            "genre": 1,
            "bpm": 87,
        }

    async def get_lyrics(self, mid: str) -> dict[str, Any]:
        return {"mid": mid, "lyric": "[00:00.00]夢ならばどれほどよかったでしょう"}

    async def add_songs(self, directory_id: int, songs: list[dict[str, Any]]) -> dict[str, Any]:
        self.added_calls.append((directory_id, songs))
        return {"added": len(songs)}


def test_qq_online_search_lyrics_and_collect(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_file = tmp_path / "search_test.db"
    engine = create_db_engine(db_file)
    init_db(engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(db_mod, "engine", engine)
    monkeypatch.setattr(db_mod, "SessionLocal", TestSession)

    with TestSession() as db:
        db.add(Song(song_mid="mid_existing", title="晴天", singer_names="周杰伦", is_liked=True))
        db.add(QQPlaylist(dir_id="12", name="日语精选", is_liked_playlist=False, song_count=0))
        db.commit()

    app = create_app()
    mock = MockSearchCollectAdapter(write_enabled=True)
    app.dependency_overrides[get_search_adapter] = lambda: mock
    app.dependency_overrides[get_collect_adapter] = lambda: mock

    with TestClient(app) as client:
        # 1. Search marks existing song in_library=True and new song in_library=False
        r_search = client.get("/api/qq/search", params={"q": "Lemon"})
        assert r_search.status_code == 200
        items = r_search.json()["items"]
        assert len(items) == 2
        assert items[0]["in_library"] is True
        assert items[1]["in_library"] is False

        # 2. Lyrics endpoint strips LRC timestamps
        r_lyr = client.get("/api/qq/songs/002MockLemon01/lyrics")
        assert r_lyr.status_code == 200
        assert "夢ならば" in r_lyr.json()["lyric"]

        # 3. Collecting into dir_id=201 ("我喜欢") is strictly forbidden
        song_payload = {
            "mid": "002MockLemon01",
            "song_id": 2002,
            "song_type": 0,
            "name": "Lemon",
            "singers": ["米津玄師"],
            "album": "Lemon",
            "album_mid": "alb2",
            "duration_seconds": 255,
        }
        r_forbid = client.post("/api/qq/collect", json={"song": song_payload, "target_dir_id": "201"})
        assert r_forbid.status_code == 403

        # 4. Collecting into writable self-created playlist 12 adds to QQ + upserts local DB with free tags!
        r_ok = client.post("/api/qq/collect", json={"song": song_payload, "target_dir_id": "12"})
        assert r_ok.status_code == 200
        assert r_ok.json()["added_to_qq"] is True
        assert len(mock.added_calls) == 1
        assert mock.added_calls[0][0] == 12

        with TestSession() as db:
            saved = db.get(Song, "002MockLemon01")
            assert saved is not None
            assert saved.release_year == 2018
            tags = {(st.tag.dimension_id, st.tag.name) for st in saved.song_tags}
            assert ("decade", "10s") in tags
            assert ("language", "日语") in tags
            assert ("region", "日本") in tags
            assert db.get(QQPlaylistSong, ("12", "002MockLemon01")) is not None
