from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy.orm import Session

from app.adapters.qqmusic_mcp import (
    FORBIDDEN_WRITE_DIR_IDS,
    QQMusicAdapterProtocol,
    QQMusicMCPAdapter,
    ReadOnlyGuardError,
)
from app.db.models import QQPlaylist, SmartPlaylist, Song, SyncRun, utcnow
from app.services.rule_engine import evaluate_smart_playlist, parse_rules_json
from app.services.sync_service import _extract_playlist_list, _extract_song_list


def _song_to_qq_record(song: Song) -> dict[str, Any]:
    try:
        singers_raw = json.loads(song.singers_json or "[]")
        singers = [str(s.get("name")) for s in singers_raw if isinstance(s, dict) and s.get("name")]
    except json.JSONDecodeError:
        singers = []
    if not singers and song.singer_names:
        singers = [s.strip() for s in song.singer_names.split("/") if s.strip()]

    song_id_int: int | None = None
    if song.song_id and str(song.song_id).isdigit():
        song_id_int = int(song.song_id)

    return {
        "mid": song.song_mid,
        "song_id": song_id_int,
        "song_type": 0,
        "name": song.title,
        "singers": singers[:30],
        "album": song.album_name or "",
        "album_mid": song.album_mid or "",
        "duration_seconds": song.duration_sec or 0,
    }


def _compute_preview_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class WritebackService:
    """Guarded QQ Music write-back engine for Smart Playlists.

    Enforces 4 safety guardrails:
      1. Permanently refuses writing/removing on "我喜欢" (directory_id=201).
      2. Requires `qqmusic_probe_write` pass before applying changes.
      3. Requires exact SHA-256 diff preview match before writing.
      4. Batches writes at <= 20 songs/call (with qqmusic-mcp readback verification) + SyncRun audit log.
    """

    def __init__(self, adapter: QQMusicAdapterProtocol | None = None) -> None:
        self.adapter: QQMusicAdapterProtocol = adapter or QQMusicMCPAdapter(read_only_mode=False)

    async def probe_write_capability(self) -> dict[str, Any]:
        return await self.adapter.probe_write()

    async def get_write_status(self) -> dict[str, Any]:
        if not self.adapter.has_local_session():
            return {"logged_in": False, "write_enabled": False, "detail": "未登录 QQ 音乐"}
        status = await self.adapter.get_status()
        return {
            "logged_in": bool(status.get("authenticated", True)),
            "write_enabled": bool(status.get("write_enabled", False)),
            "detail": status.get("write_capability_detail") or "",
            "raw": status,
        }

    async def _resolve_target_playlist(
        self,
        sp: SmartPlaylist,
    ) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        pl_resp = await self.adapter.list_playlists()
        playlists = _extract_playlist_list(pl_resp)

        target: dict[str, Any] | None = None
        if sp.qq_dir_id:
            if str(sp.qq_dir_id) in FORBIDDEN_WRITE_DIR_IDS:
                raise ReadOnlyGuardError("禁止向「我喜欢」歌单 (dir_id=201) 写入。")
            target = next(
                (
                    p
                    for p in playlists
                    if str(p.get("directory_id") or p.get("dir_id") or "") == str(sp.qq_dir_id)
                ),
                None,
            )

        if target is None:
            same_name = [
                p
                for p in playlists
                if str(p.get("name") or "").strip().casefold() == sp.name.strip().casefold()
                and str(p.get("directory_id") or p.get("dir_id") or "") not in FORBIDDEN_WRITE_DIR_IDS
            ]
            if len(same_name) > 1:
                raise RuntimeError(
                    f"QQ 音乐中存在 {len(same_name)} 张同名歌单「{sp.name}」，为防写错目标已停止，请改用唯一名称。"
                )
            if len(same_name) == 1:
                target = same_name[0]

        current_songs: list[dict[str, Any]] = []
        if target is not None:
            dir_id = str(target.get("directory_id") or target.get("dir_id"))
            if dir_id in FORBIDDEN_WRITE_DIR_IDS:
                raise ReadOnlyGuardError("禁止向「我喜欢」歌单写入。")
            if target.get("playlist_id") is not None:
                detail = await self.adapter.get_playlist(int(dir_id))
                current_songs = _extract_song_list(detail)

        return target, current_songs

    async def preview_sync(
        self,
        db: Session,
        sp: SmartPlaylist,
        *,
        remove_extraneous: bool = False,
        max_songs: int = 500,
    ) -> dict[str, Any]:
        rules = parse_rules_json(sp.rules_json)
        total_matched, matched_songs = evaluate_smart_playlist(
            db, rules, sp.match_mode, limit=max_songs, with_relations=False
        )

        # QQ Music write API requires numeric song_id + song_mid
        writable_songs = [s for s in matched_songs if s.song_mid and s.song_id and str(s.song_id).isdigit()]
        skipped_missing_id = len(matched_songs) - len(writable_songs)

        session_ctx = getattr(self.adapter, "session", None)
        if callable(session_ctx):
            async with session_ctx():
                status = await self.adapter.get_status()
                target, current_songs = await self._resolve_target_playlist(sp)
        else:
            status = await self.adapter.get_status()
            target, current_songs = await self._resolve_target_playlist(sp)

        current_by_mid: dict[str, dict[str, Any]] = {}
        for item in current_songs:
            mid = str(item.get("mid") or item.get("song_mid") or "").strip()
            if mid:
                current_by_mid[mid] = item

        desired_by_mid = {s.song_mid: s for s in writable_songs}

        to_add = [s for s in writable_songs if s.song_mid not in current_by_mid]
        to_remove = (
            [item for mid, item in current_by_mid.items() if mid not in desired_by_mid]
            if remove_extraneous
            else []
        )

        target_dir_id = (
            str(target.get("directory_id") or target.get("dir_id")) if target is not None else None
        )
        target_tid = str(target.get("playlist_id")) if target and target.get("playlist_id") is not None else None

        hash_input = {
            "smart_playlist_id": sp.id,
            "name": sp.name,
            "target_dir_id": target_dir_id,
            "remove_extraneous": remove_extraneous,
            "to_add_mids": [s.song_mid for s in to_add],
            "to_remove_mids": [str(item.get("mid") or item.get("song_mid")) for item in to_remove],
        }
        preview_hash = _compute_preview_hash(hash_input)

        return {
            "smart_playlist_id": sp.id,
            "smart_playlist_name": sp.name,
            "write_enabled": bool(status.get("write_enabled", False)),
            "write_capability_detail": status.get("write_capability_detail") or "",
            "will_create_playlist": target is None,
            "target_dir_id": target_dir_id,
            "target_tid": target_tid,
            "total_matched": total_matched,
            "skipped_missing_id": skipped_missing_id,
            "current_qq_count": len(current_by_mid),
            "add_count": len(to_add),
            "remove_count": len(to_remove),
            "remove_extraneous": remove_extraneous,
            "preview_hash": preview_hash,
            "to_add_samples": [
                {"song_mid": s.song_mid, "title": s.title, "singer_names": s.singer_names}
                for s in to_add[:50]
            ],
            "to_remove_samples": [
                {
                    "song_mid": str(it.get("mid") or it.get("song_mid")),
                    "title": str(it.get("name") or it.get("title") or ""),
                    "singer_names": " / ".join(it.get("singers") or [])
                    if isinstance(it.get("singers"), list)
                    else "",
                }
                for it in to_remove[:50]
            ],
        }

    async def apply_sync(
        self,
        db: Session,
        sp: SmartPlaylist,
        *,
        preview_hash: str,
        remove_extraneous: bool = False,
        max_songs: int = 500,
    ) -> dict[str, Any]:
        run = SyncRun(run_type="qq_writeback", status="running", started_at=utcnow())
        db.add(run)
        db.commit()

        try:
            fresh = await self.preview_sync(
                db, sp, remove_extraneous=remove_extraneous, max_songs=max_songs
            )
            if fresh["preview_hash"] != preview_hash:
                raise RuntimeError("预览后本地曲库或 QQ 歌单已变化，请重新预览确认后再执行写入。")
            if not fresh["write_enabled"]:
                raise RuntimeError("尚未通过写前探针（qqmusic_probe_write），请先点击「运行写入探针」解锁写入。")

            rules = parse_rules_json(sp.rules_json)
            _, matched_songs = evaluate_smart_playlist(
                db, rules, sp.match_mode, limit=max_songs, with_relations=False
            )
            writable_by_mid = {
                s.song_mid: s for s in matched_songs if s.song_mid and s.song_id and str(s.song_id).isdigit()
            }

            session_ctx = getattr(self.adapter, "session", None)

            async def _execute_writes():
                target, current_songs = await self._resolve_target_playlist(sp)
                current_by_mid = {
                    str(it.get("mid") or it.get("song_mid")): it
                    for it in current_songs
                    if it.get("mid") or it.get("song_mid")
                }

                if target is None:
                    created = await self.adapter.create_playlist(sp.name)
                    dir_id = int(created.get("directory_id") or created.get("dir_id"))
                    tid = created.get("playlist_id")
                else:
                    dir_id = int(target.get("directory_id") or target.get("dir_id"))
                    tid = target.get("playlist_id")

                if str(dir_id) in FORBIDDEN_WRITE_DIR_IDS:
                    raise ReadOnlyGuardError("永久禁止向「我喜欢」歌单 (dir_id=201) 写入。")

                to_add_records = [
                    _song_to_qq_record(s)
                    for mid, s in writable_by_mid.items()
                    if mid not in current_by_mid
                ]
                to_remove_records = []
                if remove_extraneous:
                    for mid, item in current_by_mid.items():
                        if mid not in writable_by_mid:
                            to_remove_records.append(
                                {
                                    "mid": mid,
                                    "song_id": item.get("song_id"),
                                    "song_type": int(item.get("song_type") or 0),
                                    "name": str(item.get("name") or item.get("title") or mid),
                                    "singers": item.get("singers") if isinstance(item.get("singers"), list) else [],
                                    "album": str(item.get("album") or ""),
                                    "album_mid": str(item.get("album_mid") or ""),
                                    "duration_seconds": int(item.get("duration_seconds") or 0),
                                }
                            )

                added_total = 0
                for start in range(0, len(to_add_records), 20):
                    batch = to_add_records[start : start + 20]
                    await self.adapter.add_songs(dir_id, batch)
                    added_total += len(batch)

                removed_total = 0
                for start in range(0, len(to_remove_records), 20):
                    batch = to_remove_records[start : start + 20]
                    await self.adapter.remove_songs(dir_id, batch)
                    removed_total += len(batch)

                # Refresh playlist metadata so we capture playlist_id (tid) for mobile H5 jump link
                if tid is None:
                    refreshed_pls = _extract_playlist_list(await self.adapter.list_playlists())
                    matched_pl = next(
                        (
                            p
                            for p in refreshed_pls
                            if str(p.get("directory_id") or p.get("dir_id") or "") == str(dir_id)
                        ),
                        None,
                    )
                    if matched_pl:
                        tid = matched_pl.get("playlist_id")

                return dir_id, (str(tid) if tid is not None else None), added_total, removed_total

            if callable(session_ctx):
                async with session_ctx():
                    dir_id, tid_str, added_total, removed_total = await _execute_writes()
            else:
                dir_id, tid_str, added_total, removed_total = await _execute_writes()

            sp.qq_dir_id = str(dir_id)
            if tid_str:
                sp.qq_tid = tid_str
            sp.sync_to_qq = True
            sp.last_synced_at = utcnow()

            # Upsert local qq_playlists mirror
            qq_pl = db.get(QQPlaylist, str(dir_id))
            if qq_pl is None:
                qq_pl = QQPlaylist(dir_id=str(dir_id), name=sp.name, is_liked_playlist=False)
                db.add(qq_pl)
            qq_pl.name = sp.name
            if tid_str:
                qq_pl.tid = tid_str
            qq_pl.song_count = fresh["current_qq_count"] + added_total - removed_total
            qq_pl.last_synced_at = utcnow()

            result = {
                "smart_playlist_id": sp.id,
                "name": sp.name,
                "qq_dir_id": str(dir_id),
                "qq_tid": tid_str,
                "added": added_total,
                "removed": removed_total,
                "h5_url": f"https://i2.y.qq.com/a/playlist/{tid_str}" if tid_str else None,
                "desktop_url": f"https://y.qq.com/n/ryqq/playlist/{tid_str}" if tid_str else None,
                "synchronized": True,
            }

            run.status = "completed"
            run.finished_at = utcnow()
            run.stats_json = json.dumps(result, ensure_ascii=False)
            db.commit()
            return result

        except Exception as exc:
            db.rollback()
            run = db.get(SyncRun, run.id) or run
            run.status = "failed"
            run.finished_at = utcnow()
            run.error_message = str(exc)
            db.commit()
            raise
