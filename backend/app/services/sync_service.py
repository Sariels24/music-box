from __future__ import annotations

import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.adapters.qqmusic_mcp import QQMusicAdapterProtocol
from app.config import settings
from app.db.models import QQPlaylist, QQPlaylistSong, SmartPlaylist, Song, SyncRun, utcnow
from app.services.tagging_rules import apply_rule_tags_for_song


_YEAR_RE = re.compile(r"(19\d{2}|20\d{2})")


def _extract_year(raw_date: Any, raw_year: Any = None) -> int | None:
    if isinstance(raw_year, int) and 1900 <= raw_year <= 2099:
        return raw_year
    if isinstance(raw_year, str) and raw_year.isdigit():
        val = int(raw_year)
        if 1900 <= val <= 2099:
            return val
    if raw_date:
        match = _YEAR_RE.search(str(raw_date))
        if match:
            return int(match.group(1))
    return None


def _extract_singers(raw: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
    singers_val = raw.get("singers") or raw.get("singer") or raw.get("artists")
    normalized: list[dict[str, Any]] = []
    names: list[str] = []

    if isinstance(singers_val, list):
        for item in singers_val:
            if isinstance(item, dict):
                name = str(item.get("name") or item.get("title") or "").strip()
                if name:
                    names.append(name)
                    normalized.append(
                        {
                            "name": name,
                            "mid": item.get("mid") or item.get("singer_mid"),
                            "id": item.get("id"),
                        }
                    )
            elif isinstance(item, str) and item.strip():
                names.append(item.strip())
                normalized.append({"name": item.strip()})
    elif isinstance(singers_val, str) and singers_val.strip():
        for part in re.split(r"[/、,]", singers_val):
            p = part.strip()
            if p:
                names.append(p)
                normalized.append({"name": p})
    else:
        singer_name = raw.get("singer_name") or raw.get("singer_names") or raw.get("artist")
        if isinstance(singer_name, str) and singer_name.strip():
            names = [p.strip() for p in re.split(r"[/、,]", singer_name) if p.strip()]
            normalized = [{"name": n} for n in names]

    return normalized, " / ".join(names)


def _extract_album(raw: dict[str, Any]) -> tuple[str | None, str | None]:
    album = raw.get("album")
    if isinstance(album, dict):
        return (
            album.get("mid") or album.get("album_mid") or raw.get("album_mid"),
            album.get("name") or album.get("title") or raw.get("album_name"),
        )
    if isinstance(album, str) and album.strip():
        return raw.get("album_mid"), album.strip()
    return raw.get("album_mid"), raw.get("album_name")


def _extract_version_flags(raw: dict[str, Any]) -> list[str]:
    flags: list[str] = []
    for key in ("version_flags", "version_tags", "tags", "version"):
        val = raw.get(key)
        if isinstance(val, list):
            flags.extend(str(x) for x in val if x)
        elif isinstance(val, str) and val.strip():
            flags.append(val.strip())
    for bool_key, label in (
        ("is_live", "Live"),
        ("is_remix", "Remix"),
        ("is_instrumental", "伴奏"),
        ("is_accompaniment", "伴奏"),
        ("is_cover", "翻唱"),
    ):
        if raw.get(bool_key):
            flags.append(label)
    return flags


def normalize_song_payload(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Normalize heterogeneous song dictionaries from qqmusic-mcp tools (including enriched items)."""
    merged = dict(raw)
    nested_song = raw.get("song")
    if isinstance(nested_song, dict):
        # Enriched items nest core SongRecord fields under `song` and place publish_date/language/tags at top level.
        merged = {**nested_song, **{k: v for k, v in raw.items() if k != "song" and v is not None}}

    song_mid = str(
        merged.get("song_mid") or merged.get("mid") or merged.get("songmid") or ""
    ).strip()
    if not song_mid:
        return None

    title = str(merged.get("title") or merged.get("name") or merged.get("songname") or "").strip() or "(未命名歌曲)"
    subtitle = merged.get("subtitle") or merged.get("sub_title")
    singers, singer_names = _extract_singers(merged)
    album_mid, album_name = _extract_album(merged)

    duration = (
        merged.get("duration_sec")
        or merged.get("duration_seconds")
        or merged.get("interval")
        or merged.get("duration")
    )
    if isinstance(duration, str) and duration.isdigit():
        duration = int(duration)
    elif not isinstance(duration, int):
        duration = None

    release_date = (
        merged.get("release_date")
        or merged.get("publish_date")
        or merged.get("publish_time")
        or merged.get("time_public")
    )
    if release_date is not None:
        release_date = str(release_date).strip() or None
    release_year = _extract_year(release_date, merged.get("release_year") or merged.get("year"))

    # Preserve numeric 0 (which means 国语 in QQ Music) — never use `or` across falsy 0!
    qq_language = None
    for lk in ("language", "qq_language", "lan"):
        if lk in merged and merged[lk] is not None and str(merged[lk]).strip() != "":
            qq_language = str(merged[lk]).strip()
            break

    qq_genre = None
    for gk in ("genre", "qq_genre"):
        if gk in merged and merged[gk] is not None and str(merged[gk]).strip() != "":
            qq_genre = str(merged[gk]).strip()
            break

    bpm_raw = merged.get("bpm")
    bpm: int | None = None
    if isinstance(bpm_raw, int) and bpm_raw > 0:
        bpm = bpm_raw
    elif isinstance(bpm_raw, str) and bpm_raw.isdigit() and int(bpm_raw) > 0:
        bpm = int(bpm_raw)

    version_flags = _extract_version_flags(merged)

    song_id = merged.get("song_id") or merged.get("id")
    if song_id is not None:
        song_id = str(song_id)

    return {
        "song_mid": song_mid,
        "song_id": song_id,
        "title": title,
        "subtitle": str(subtitle).strip() if subtitle else None,
        "singers": singers,
        "singer_names": singer_names,
        "album_mid": str(album_mid).strip() if album_mid else None,
        "album_name": str(album_name).strip() if album_name else None,
        "duration_sec": duration,
        "release_date": release_date,
        "release_year": release_year,
        "qq_language": qq_language,
        "qq_genre": qq_genre,
        "bpm": bpm,
        "version_flags": version_flags,
        "raw": merged,
    }


def upsert_song_from_payload(
    session: Session,
    normalized: dict[str, Any],
    *,
    is_liked: bool | None = None,
    liked_order: int | None = None,
    mark_enriched: bool = False,
) -> tuple[Song, bool]:
    """Upsert a song record and apply deterministic rule tags. Returns (song, is_new)."""
    now = utcnow()
    song = session.get(Song, normalized["song_mid"])
    is_new = song is None

    if song is None:
        song = Song(
            song_mid=normalized["song_mid"],
            title=normalized["title"],
            first_seen_at=now,
            last_seen_at=now,
        )
        session.add(song)

    song.title = normalized["title"] or song.title
    if normalized["song_id"]:
        song.song_id = normalized["song_id"]
    if normalized["subtitle"] is not None:
        song.subtitle = normalized["subtitle"]
    if normalized["singers"]:
        song.singers_json = json.dumps(normalized["singers"], ensure_ascii=False)
        song.singer_names = normalized["singer_names"]
    if normalized["album_mid"]:
        song.album_mid = normalized["album_mid"]
    if normalized["album_name"]:
        song.album_name = normalized["album_name"]
    if normalized["duration_sec"] is not None:
        song.duration_sec = normalized["duration_sec"]
    if normalized["release_date"]:
        song.release_date = normalized["release_date"]
    if normalized["release_year"] is not None:
        song.release_year = normalized["release_year"]
    if normalized["qq_language"]:
        song.qq_language = normalized["qq_language"]
    if normalized["qq_genre"]:
        song.qq_genre = normalized["qq_genre"]
    if normalized["version_flags"]:
        song.version_flags_json = json.dumps(normalized["version_flags"], ensure_ascii=False)

    if is_liked is not None:
        song.is_liked = is_liked
    if liked_order is not None:
        song.liked_order = liked_order
    if mark_enriched:
        song.enriched_at = now

    # Merge raw metadata rather than losing earlier fields
    try:
        prev_raw = json.loads(song.raw_metadata_json or "{}")
    except json.JSONDecodeError:
        prev_raw = {}
    if isinstance(prev_raw, dict):
        prev_raw.update(normalized["raw"])
        song.raw_metadata_json = json.dumps(prev_raw, ensure_ascii=False)

    song.last_seen_at = now
    session.flush()

    apply_rule_tags_for_song(session, song, normalized["version_flags"], bpm=normalized.get("bpm"))
    return song, is_new


def _extract_song_list(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for key in ("songs", "items", "songlist", "tracks", "records", "data"):
            val = payload.get(key)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
            if isinstance(val, dict):
                nested = _extract_song_list(val)
                if nested:
                    return nested
    return []


def _extract_playlist_list(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for key in ("result", "playlists", "items", "directories", "data"):
            val = payload.get(key)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
    return []


class SyncService:
    """Phase 1 read-only sync service: pulls QQ Music liked songs & self-created playlists into SQLite."""

    def __init__(self, adapter: QQMusicAdapterProtocol) -> None:
        self.adapter = adapter

    async def run_readonly_sync(
        self,
        session: Session,
        *,
        include_playlists: bool = True,
        enrich_metadata: bool = True,
        enrich_limit: int | None = None,
        page_size: int = 100,
    ) -> SyncRun:
        run = SyncRun(run_type="sync_readonly", status="running", started_at=utcnow())
        session.add(run)
        session.commit()

        stats: dict[str, Any] = {
            "liked_total": 0,
            "new_songs": 0,
            "new_liked": 0,
            "unliked_count": 0,
            "playlists_synced": 0,
            "playlists_removed": 0,
            "songs_removed": 0,
            "enriched_songs": 0,
            "enrich_errors": 0,
        }

        try:
            session_ctx = getattr(self.adapter, "session", None)
            if callable(session_ctx):
                async with session_ctx():
                    await self._sync_body(
                        session,
                        run,
                        stats,
                        include_playlists=include_playlists,
                        enrich_metadata=enrich_metadata,
                        enrich_limit=enrich_limit,
                        page_size=page_size,
                    )
            else:
                await self._sync_body(
                    session,
                    run,
                    stats,
                    include_playlists=include_playlists,
                    enrich_metadata=enrich_metadata,
                    enrich_limit=enrich_limit,
                    page_size=page_size,
                )

            run.status = "completed"
            run.finished_at = utcnow()
            run.stats_json = json.dumps(stats, ensure_ascii=False)
            session.commit()
            return run

        except Exception as exc:
            session.rollback()
            run = session.get(SyncRun, run.id) or run
            run.status = "failed"
            run.finished_at = utcnow()
            run.error_message = str(exc)
            run.stats_json = json.dumps(stats, ensure_ascii=False)
            session.commit()
            raise

    async def _sync_body(
        self,
        session: Session,
        run: SyncRun,
        stats: dict[str, Any],
        *,
        include_playlists: bool,
        enrich_metadata: bool,
        enrich_limit: int | None,
        page_size: int,
    ) -> None:
        # Step 1: Export "我喜欢" (read-only snapshot via qqmusic-mcp)
        export_res = await self.adapter.export_liked()
        export_id = str(
            export_res.get("export_id")
            or export_res.get("id")
            or (export_res.get("export") or {}).get("export_id")
            or ""
        ).strip()
        run.qq_export_id = export_id or None

        previous_liked_mids = set(
            session.scalars(select(Song.song_mid).where(Song.is_liked.is_(True))).all()
        )
        current_liked_mids: set[str] = set()
        effective_page_size = min(max(page_size, 1), 200)

        if export_id:
            summary = await self.adapter.get_export_summary(export_id)
            total = int(
                summary.get("total_songs")
                or summary.get("song_count")
                or summary.get("total")
                or export_res.get("total_songs")
                or export_res.get("song_count")
                or 0
            )

            page_num = 1
            fetched = 0
            order_idx = 0
            while True:
                page_resp = await self.adapter.get_export_page(
                    export_id, page=page_num, page_size=effective_page_size
                )
                songs_raw = _extract_song_list(page_resp)
                if not songs_raw:
                    break

                for raw_song in songs_raw:
                    normalized = normalize_song_payload(raw_song)
                    if not normalized:
                        continue
                    order_idx += 1
                    _, is_new = upsert_song_from_payload(
                        session,
                        normalized,
                        is_liked=True,
                        liked_order=order_idx,
                    )
                    current_liked_mids.add(normalized["song_mid"])
                    if is_new:
                        stats["new_songs"] += 1
                    if normalized["song_mid"] not in previous_liked_mids:
                        stats["new_liked"] += 1

                session.commit()
                fetched += len(songs_raw)
                page_num += 1
                if len(songs_raw) < effective_page_size or (total and fetched >= total):
                    break
        else:
            songs_raw = _extract_song_list(export_res)
            for order_idx, raw_song in enumerate(songs_raw, start=1):
                normalized = normalize_song_payload(raw_song)
                if not normalized:
                    continue
                _, is_new = upsert_song_from_payload(
                    session,
                    normalized,
                    is_liked=True,
                    liked_order=order_idx,
                )
                current_liked_mids.add(normalized["song_mid"])
                if is_new:
                    stats["new_songs"] += 1
                if normalized["song_mid"] not in previous_liked_mids:
                    stats["new_liked"] += 1
            session.commit()

        # Mark songs no longer in "我喜欢" (keep them in local DB so tags/notes are NEVER lost!)
        removed_liked = previous_liked_mids - current_liked_mids
        if removed_liked:
            for mid in removed_liked:
                song = session.get(Song, mid)
                if song:
                    song.is_liked = False
            stats["unliked_count"] = len(removed_liked)
            session.commit()

        stats["liked_total"] = len(current_liked_mids)

        # Upsert "我喜欢" playlist mirror (dir_id=201)
        liked_pl = session.get(QQPlaylist, "201")
        if liked_pl is None:
            liked_pl = QQPlaylist(dir_id="201", name="我喜欢", is_liked_playlist=True)
            session.add(liked_pl)
        liked_pl.song_count = len(current_liked_mids)
        liked_pl.last_synced_at = utcnow()
        session.commit()

        # Step 2: Optionally enrich liked songs metadata via qqmusic_enrich_export_page (1-based page, max 20/page)
        if enrich_metadata and export_id and stats["liked_total"] > 0:
            target_total = (
                min(stats["liked_total"], enrich_limit)
                if enrich_limit is not None
                else stats["liked_total"]
            )
            enrich_page_size = 20
            total_pages = (target_total + enrich_page_size - 1) // enrich_page_size
            for page_num in range(1, total_pages + 1):
                try:
                    enriched_page = await self.adapter.enrich_export_page(
                        export_id, page=page_num, page_size=enrich_page_size
                    )
                    enriched_songs = _extract_song_list(enriched_page)
                    for raw_song in enriched_songs:
                        normalized = normalize_song_payload(raw_song)
                        if not normalized:
                            continue
                        upsert_song_from_payload(session, normalized, mark_enriched=True)
                        stats["enriched_songs"] += 1
                    session.commit()
                except Exception:
                    stats["enrich_errors"] += 1

        # Step 3: Read-only sync of all self-created playlists
        if include_playlists:
            pl_resp = await self.adapter.list_playlists()
            playlists_raw = _extract_playlist_list(pl_resp)
            seen_dir_ids: set[str] = {"201"}

            for pl_raw in playlists_raw:
                dir_id = str(
                    pl_raw.get("directory_id")
                    or pl_raw.get("dir_id")
                    or pl_raw.get("dirid")
                    or pl_raw.get("id")
                    or ""
                ).strip()
                if not dir_id:
                    continue
                seen_dir_ids.add(dir_id)

                is_liked_pl = dir_id == "201"
                name = str(pl_raw.get("name") or pl_raw.get("title") or pl_raw.get("diss_name") or f"歌单 {dir_id}")
                tid = pl_raw.get("playlist_id") or pl_raw.get("tid") or pl_raw.get("diss_id") or pl_raw.get("dissid")

                pl_obj = session.get(QQPlaylist, dir_id)
                if pl_obj is None:
                    pl_obj = QQPlaylist(dir_id=dir_id, name=name, is_liked_playlist=is_liked_pl)
                    session.add(pl_obj)
                pl_obj.name = name
                pl_obj.is_liked_playlist = is_liked_pl
                if tid is not None:
                    pl_obj.tid = str(tid)
                pl_obj.raw_json = json.dumps(pl_raw, ensure_ascii=False)
                pl_obj.last_synced_at = utcnow()
                session.flush()

                # Skip dir_id=201 (already synced via export_liked) and unreadable system buckets (playlist_id is None)
                if not is_liked_pl and tid is not None:
                    detail = await self.adapter.get_playlist(dir_id)
                    pl_songs = _extract_song_list(detail)
                    session.execute(delete(QQPlaylistSong).where(QQPlaylistSong.dir_id == dir_id))
                    seen_in_pl: set[str] = set()
                    for pos, raw_song in enumerate(pl_songs, start=1):
                        normalized = normalize_song_payload(raw_song)
                        if not normalized or normalized["song_mid"] in seen_in_pl:
                            continue
                        seen_in_pl.add(normalized["song_mid"])
                        _, is_new = upsert_song_from_payload(session, normalized)
                        if is_new:
                            stats["new_songs"] += 1
                        session.add(
                            QQPlaylistSong(
                                dir_id=dir_id,
                                song_mid=normalized["song_mid"],
                                position=pos,
                            )
                        )
                    pl_obj.song_count = len(seen_in_pl)
                    stats["playlists_synced"] += 1
                elif not is_liked_pl and tid is None:
                    pl_obj.song_count = int(pl_raw.get("song_count") or 0)
                session.commit()

            # Remove stale local QQ playlist mirrors that were deleted on QQ Music
            if playlists_raw:
                stale_pls = session.scalars(
                    select(QQPlaylist).where(QQPlaylist.dir_id.not_in(seen_dir_ids))
                ).all()
                for stale in stale_pls:
                    # Detach any SmartPlaylist linked to this deleted QQ playlist so next sync recreates cleanly
                    linked_sps = session.scalars(
                        select(SmartPlaylist).where(SmartPlaylist.qq_dir_id == stale.dir_id)
                    ).all()
                    for sp in linked_sps:
                        sp.qq_dir_id = None
                        sp.qq_tid = None
                    session.delete(stale)
                    stats["playlists_removed"] += 1
                if stale_pls:
                    session.commit()

                # Prune orphan songs that are no longer in "我喜欢" AND no longer in any remaining QQ playlist.
                # Only runs after a complete sync (liked + all playlists) with non-empty remote data to prevent accidental wipes.
                if current_liked_mids or stats["playlists_synced"] > 0:
                    in_any_playlist_subq = select(QQPlaylistSong.song_mid).distinct()
                    orphan_songs = session.scalars(
                        select(Song).where(
                            Song.is_liked.is_(False),
                            Song.song_mid.not_in(in_any_playlist_subq),
                        )
                    ).all()
                    for orphan in orphan_songs:
                        session.delete(orphan)
                        stats["songs_removed"] += 1
                    if orphan_songs:
                        session.commit()


def export_local_backup(session: Session, backup_dir: Path | None = None) -> dict[str, Any]:
    """Export SQLite snapshot + JSON + CSV backup into local backup directory."""
    target_dir = backup_dir or settings.backup_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    run_dir = target_dir / f"backup_{ts}"
    run_dir.mkdir(parents=True, exist_ok=True)

    songs = session.scalars(select(Song).order_by(Song.liked_order.asc().nullslast(), Song.title.asc())).all()

    json_rows = []
    for s in songs:
        tags_by_dim: dict[str, list[str]] = {}
        for st in s.song_tags:
            dim = st.tag.dimension_id
            tags_by_dim.setdefault(dim, []).append(st.tag.name)
        json_rows.append(
            {
                "song_mid": s.song_mid,
                "song_id": s.song_id,
                "title": s.title,
                "singer_names": s.singer_names,
                "album_name": s.album_name,
                "duration_sec": s.duration_sec,
                "release_date": s.release_date,
                "release_year": s.release_year,
                "qq_language": s.qq_language,
                "is_liked": s.is_liked,
                "rating": s.rating,
                "notes": s.notes,
                "ai_status": s.ai_status,
                "tags": tags_by_dim,
                "locked_dimensions": [lk.dimension_id for lk in s.dimension_locks],
            }
        )

    json_path = run_dir / "library.json"
    json_path.write_text(json.dumps(json_rows, ensure_ascii=False, indent=2), encoding="utf-8")

    csv_path = run_dir / "library.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "song_mid",
                "title",
                "singer_names",
                "album_name",
                "release_year",
                "qq_language",
                "is_liked",
                "rating",
                "ai_status",
                "tags_json",
            ]
        )
        for row in json_rows:
            writer.writerow(
                [
                    row["song_mid"],
                    row["title"],
                    row["singer_names"],
                    row["album_name"] or "",
                    row["release_year"] or "",
                    row["qq_language"] or "",
                    "1" if row["is_liked"] else "0",
                    row["rating"] or "",
                    row["ai_status"],
                    json.dumps(row["tags"], ensure_ascii=False),
                ]
            )

    db_copy_path: str | None = None
    if settings.db_path.is_file():
        dst = run_dir / settings.db_filename
        shutil.copy2(settings.db_path, dst)
        db_copy_path = str(dst)

    return {
        "backup_dir": str(run_dir),
        "song_count": len(json_rows),
        "json_path": str(json_path),
        "csv_path": str(csv_path),
        "sqlite_path": db_copy_path,
    }


def compute_library_overview(session: Session) -> dict[str, Any]:
    total_songs = session.scalar(select(func.count(Song.song_mid))) or 0
    liked_songs = session.scalar(select(func.count(Song.song_mid)).where(Song.is_liked.is_(True))) or 0
    enriched_songs = session.scalar(select(func.count(Song.song_mid)).where(Song.enriched_at.is_not(None))) or 0
    uncategorized_songs = (
        session.scalar(select(func.count(Song.song_mid)).where(Song.ai_status == "pending")) or 0
    )
    playlist_count = session.scalar(select(func.count(QQPlaylist.dir_id))) or 0

    # Songs in "我喜欢" that are not in any other self-created playlist
    in_other_playlist_subq = (
        select(QQPlaylistSong.song_mid)
        .where(QQPlaylistSong.dir_id != "201")
        .distinct()
    )
    unorganized_liked = (
        session.scalar(
            select(func.count(Song.song_mid)).where(
                Song.is_liked.is_(True),
                Song.song_mid.not_in(in_other_playlist_subq),
            )
        )
        or 0
    )

    # Same title + singer duplicates (different MIDs / versions)
    dup_rows = session.execute(
        select(Song.title, Song.singer_names, func.count(Song.song_mid).label("cnt"))
        .group_by(Song.title, Song.singer_names)
        .having(func.count(Song.song_mid) > 1)
    ).all()

    return {
        "total_songs": total_songs,
        "liked_songs": liked_songs,
        "enriched_songs": enriched_songs,
        "uncategorized_songs": uncategorized_songs,
        "playlist_count": playlist_count,
        "unorganized_liked_songs": unorganized_liked,
        "duplicate_title_groups": len(dup_rows),
        "duplicate_samples": [
            {"title": r.title, "singer_names": r.singer_names, "count": r.cnt}
            for r in dup_rows[:20]
        ],
    }
