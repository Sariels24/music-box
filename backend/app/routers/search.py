from __future__ import annotations

import json
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.adapters.qqmusic_mcp import (
    FORBIDDEN_WRITE_DIR_IDS,
    QQMusicAdapterProtocol,
    QQMusicMCPAdapter,
    ReadOnlyGuardError,
)
from app.db.database import get_db
from app.db.models import QQPlaylist, QQPlaylistSong, Song, SyncRun, utcnow
from app.services.sync_service import normalize_song_payload, upsert_song_from_payload


router = APIRouter(prefix="/api/qq", tags=["qq-search"])


def get_search_adapter() -> QQMusicAdapterProtocol:
    return QQMusicMCPAdapter(read_only_mode=True)


def get_collect_adapter() -> QQMusicAdapterProtocol:
    return QQMusicMCPAdapter(read_only_mode=False)


class CollectSongItem(BaseModel):
    mid: str = Field(min_length=1, max_length=128)
    song_id: int | None = None
    song_type: int = 0
    name: str = Field(min_length=1, max_length=500)
    singers: list[str] = Field(default_factory=list)
    album: str = ""
    album_mid: str = ""
    duration_seconds: int = 0


class CollectSongRequest(BaseModel):
    song: CollectSongItem
    target_dir_id: str = Field(
        default="local_only",
        description="Target writable QQ Music playlist dir_id (cannot be 201) or 'local_only'",
    )


@router.get("/search")
async def search_qq_music(
    q: str = Query(min_length=1, max_length=100, description="Song title, artist, or album keyword"),
    page: int = Query(default=1, ge=1, le=50),
    page_size: int = Query(default=20, ge=1, le=50),
    db: Session = Depends(get_db),
    adapter: QQMusicAdapterProtocol = Depends(get_search_adapter),
) -> dict[str, Any]:
    if not adapter.has_local_session():
        raise HTTPException(status_code=401, detail="尚未登录 QQ 音乐，请先运行 scripts/login_qqmusic.bat 扫码登录。")

    try:
        raw = await adapter.search_songs(q.strip(), page=page, page_size=page_size)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"QQ 音乐搜索失败: {exc}") from exc

    songs_raw = raw.get("songs") if isinstance(raw, dict) else []
    if not isinstance(songs_raw, list):
        songs_raw = []

    mids = [str(s.get("mid") or "").strip() for s in songs_raw if isinstance(s, dict) and s.get("mid")]
    local_map: dict[str, Song] = {}
    if mids:
        local_rows = db.scalars(select(Song).where(Song.song_mid.in_(mids))).all()
        local_map = {row.song_mid: row for row in local_rows}

    items: list[dict[str, Any]] = []
    for s in songs_raw:
        if not isinstance(s, dict):
            continue
        mid = str(s.get("mid") or "").strip()
        if not mid:
            continue
        singers = s.get("singers") if isinstance(s.get("singers"), list) else []
        local_song = local_map.get(mid)
        items.append(
            {
                "mid": mid,
                "song_id": s.get("song_id"),
                "song_type": int(s.get("song_type") or 0),
                "name": str(s.get("name") or ""),
                "singers": singers,
                "singer_names": " / ".join(str(x) for x in singers if x),
                "album": str(s.get("album") or ""),
                "album_mid": str(s.get("album_mid") or ""),
                "duration_seconds": int(s.get("duration_seconds") or 0),
                "in_library": local_song is not None,
                "is_liked": bool(local_song.is_liked) if local_song else False,
                "h5_url": f"https://i2.y.qq.com/a/song/{mid}",
                "desktop_url": f"https://y.qq.com/n/ryqq/songDetail/{mid}",
            }
        )

    return {
        "query": q.strip(),
        "page": page,
        "page_size": page_size,
        "total": int(raw.get("total") or len(items)) if isinstance(raw, dict) else len(items),
        "items": items,
    }


@router.get("/songs/{mid}/lyrics")
async def get_qq_song_lyrics(
    mid: str,
    adapter: QQMusicAdapterProtocol = Depends(get_search_adapter),
) -> dict[str, Any]:
    if not re.fullmatch(r"[0-9A-Za-z]{1,128}", mid):
        raise HTTPException(status_code=400, detail="无效的歌曲 MID")
    try:
        res = await adapter.get_lyrics(mid)
        raw_lyric = str(res.get("lyric") or "") if isinstance(res, dict) else ""
        # Strip LRC timestamps for clean reading
        cleaned = re.sub(r"\[[^\]]*\]", "", raw_lyric).strip()
        return {"mid": mid, "lyric": cleaned, "raw_lyric": raw_lyric}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"获取歌词失败（该曲可能无歌词或版权受限）: {exc}") from exc


@router.post("/collect")
async def collect_qq_song(
    req: CollectSongRequest,
    db: Session = Depends(get_db),
    adapter: QQMusicAdapterProtocol = Depends(get_collect_adapter),
) -> dict[str, Any]:
    target = req.target_dir_id.strip()
    if target in FORBIDDEN_WRITE_DIR_IDS:
        raise HTTPException(
            status_code=403,
            detail="受 qqmusic-mcp 安全边界限制，禁止直接写入「我喜欢」(dir_id=201)；请选择任意自建 QQ 歌单（如「日语」「中文」等）或「仅收录到本地曲库」。",
        )

    song_record = req.song.model_dump(mode="json")
    added_to_qq = False
    target_playlist_name = "本地曲库"

    session_ctx = getattr(adapter, "session", None)

    async def _do_collect():
        nonlocal added_to_qq, target_playlist_name
        if target != "local_only":
            if not target.isdigit():
                raise HTTPException(status_code=400, detail="无效的目标歌单 ID")
            status = await adapter.get_status()
            if not status.get("write_enabled", False):
                raise HTTPException(
                    status_code=409,
                    detail="尚未运行写前探针（qqmusic_probe_write），请先点击页面顶部的「运行写前探针」解锁写入。",
                )
            if req.song.song_id is None:
                raise HTTPException(
                    status_code=400,
                    detail="该搜索结果缺少数字 song_id，无法写入 QQ 音乐歌单，可选择「仅收录到本地曲库」。",
                )
            await adapter.add_songs(int(target), [song_record])
            added_to_qq = True

        # Best-effort fetch full song detail so we get official year / language / genre / bpm immediately!
        detail: dict[str, Any] | None = None
        try:
            detail = await adapter.get_song_detail(req.song.mid)
        except Exception:
            detail = None
        return detail

    try:
        if callable(session_ctx):
            async with session_ctx():
                detail = await _do_collect()
        else:
            detail = await _do_collect()
    except HTTPException:
        raise
    except ReadOnlyGuardError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"收藏歌曲失败: {exc}") from exc

    # Upsert into local SQLite + free deterministic rule tags
    merged_payload = {**song_record, **(detail if isinstance(detail, dict) else {})}
    norm = normalize_song_payload(merged_payload)
    if norm is None:
        raise HTTPException(status_code=500, detail="解析歌曲信息失败")

    song_obj, _ = upsert_song_from_payload(
        db,
        norm,
        mark_enriched=isinstance(detail, dict) and bool(detail),
    )

    if target != "local_only":
        pl = db.get(QQPlaylist, target)
        if pl is not None:
            target_playlist_name = pl.name
            existing_link = db.get(QQPlaylistSong, (target, song_obj.song_mid))
            if existing_link is None:
                max_pos = (
                    db.scalar(
                        select(func.max(QQPlaylistSong.position)).where(QQPlaylistSong.dir_id == target)
                    )
                    or 0
                )
                db.add(QQPlaylistSong(dir_id=target, song_mid=song_obj.song_mid, position=max_pos + 1))
                pl.song_count = (pl.song_count or 0) + 1

    if added_to_qq:
        db.add(
            SyncRun(
                run_type="qq_collect_song",
                status="completed",
                started_at=utcnow(),
                finished_at=utcnow(),
                stats_json=json.dumps(
                    {
                        "song_mid": song_obj.song_mid,
                        "title": song_obj.title,
                        "target_dir_id": target,
                        "target_playlist_name": target_playlist_name,
                    },
                    ensure_ascii=False,
                ),
            )
        )

    db.commit()
    return {
        "ok": True,
        "song_mid": song_obj.song_mid,
        "title": song_obj.title,
        "added_to_qq": added_to_qq,
        "target_dir_id": target,
        "target_playlist_name": target_playlist_name,
    }
