from __future__ import annotations

import asyncio
import json
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.adapters.qqmusic_mcp import QQMusicMCPAdapter
from app.db.database import SessionLocal
from app.db.models import AppSetting, SmartPlaylist, Song, SyncRun, utcnow
from app.services.sync_service import SyncService, normalize_song_payload, upsert_song_from_payload
from app.services.writeback_service import WritebackService


_SCHED_KEYS = {
    "enabled": "schedule.enabled",
    "interval_minutes": "schedule.interval_minutes",
    "auto_enrich": "schedule.auto_enrich",
    "auto_sync_smart_playlists": "schedule.auto_sync_smart_playlists",
}


def load_schedule_config(db: Session) -> dict[str, Any]:
    def _get(k: str, default: str) -> str:
        row = db.get(AppSetting, k)
        return row.value if row is not None else default

    interval_str = _get(_SCHED_KEYS["interval_minutes"], "360")
    return {
        "enabled": _get(_SCHED_KEYS["enabled"], "false").lower() == "true",
        "interval_minutes": max(15, min(10080, int(interval_str) if interval_str.isdigit() else 360)),
        "auto_enrich": _get(_SCHED_KEYS["auto_enrich"], "true").lower() == "true",
        "auto_sync_smart_playlists": _get(_SCHED_KEYS["auto_sync_smart_playlists"], "false").lower() == "true",
    }


def save_schedule_config(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    def _set(k: str, v: str) -> None:
        row = db.get(AppSetting, k)
        if row is None:
            db.add(AppSetting(key=k, value=v, is_secret=False))
        else:
            row.value = v
            row.updated_at = utcnow()

    if "enabled" in payload and payload["enabled"] is not None:
        _set(_SCHED_KEYS["enabled"], "true" if payload["enabled"] else "false")
    if "interval_minutes" in payload and payload["interval_minutes"] is not None:
        val = max(15, min(10080, int(payload["interval_minutes"])))
        _set(_SCHED_KEYS["interval_minutes"], str(val))
    if "auto_enrich" in payload and payload["auto_enrich"] is not None:
        _set(_SCHED_KEYS["auto_enrich"], "true" if payload["auto_enrich"] else "false")
    if "auto_sync_smart_playlists" in payload and payload["auto_sync_smart_playlists"] is not None:
        _set(_SCHED_KEYS["auto_sync_smart_playlists"], "true" if payload["auto_sync_smart_playlists"] else "false")
    db.commit()
    return load_schedule_config(db)


class AutoSyncScheduler:
    """Lightweight asyncio periodic scheduler for incremental MusicBox automation."""

    def __init__(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self.last_run_at: str | None = None
        self.last_summary: dict[str, Any] | None = None
        self.running_pipeline: bool = False

    def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                with SessionLocal() as db:
                    cfg = load_schedule_config(db)
                wait_sec = cfg["interval_minutes"] * 60 if cfg["enabled"] else 60
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=wait_sec)
                    break
                except asyncio.TimeoutError:
                    pass

                with SessionLocal() as db:
                    cfg = load_schedule_config(db)
                if cfg["enabled"] and not self.running_pipeline:
                    await self.run_pipeline_once()
            except asyncio.CancelledError:
                break
            except Exception:
                await asyncio.sleep(60)

    async def run_pipeline_once(self) -> dict[str, Any]:
        """Run: incremental QQ readonly sync -> free metadata enrich (up to 50 new) -> optional smart playlist sync."""
        if self.running_pipeline:
            raise RuntimeError("自动化同步流水线正在运行中。")

        self.running_pipeline = True
        summary: dict[str, Any] = {
            "readonly_sync": None,
            "enriched_new": 0,
            "smart_playlists_synced": [],
            "errors": [],
        }
        try:
            adapter = QQMusicMCPAdapter(read_only_mode=True)
            if not adapter.has_local_session():
                summary["errors"].append("未检测到 QQ 音乐本地登录态，已跳过同步。")
                return summary

            with SessionLocal() as db:
                cfg = load_schedule_config(db)
                sync_svc = SyncService(adapter)
                run = await sync_svc.run_readonly_sync(
                    db, include_playlists=True, enrich_metadata=False
                )
                summary["readonly_sync"] = json.loads(run.stats_json or "{}")

                if cfg["auto_enrich"]:
                    mids = list(
                        db.scalars(
                            select(Song.song_mid)
                            .where(or_(Song.enriched_at.is_(None), Song.qq_language.is_(None)))
                            .order_by(Song.is_liked.desc(), Song.first_seen_at.desc())
                            .limit(50)
                        ).all()
                    )
                    if mids:
                        async with adapter.session():
                            for mid in mids:
                                try:
                                    detail = await adapter.get_song_detail(mid)
                                    norm = normalize_song_payload(detail)
                                    if norm:
                                        upsert_song_from_payload(db, norm, mark_enriched=True)
                                        summary["enriched_new"] += 1
                                except Exception as err:
                                    summary["errors"].append(f"enrich {mid}: {err}")
                                await asyncio.sleep(0.05)
                        db.commit()

                if cfg["auto_sync_smart_playlists"]:
                    wb = WritebackService()
                    st = await wb.get_write_status()
                    if st.get("write_enabled"):
                        sps = db.scalars(
                            select(SmartPlaylist).where(
                                SmartPlaylist.sync_to_qq.is_(True),
                                SmartPlaylist.auto_include_new.is_(True),
                            )
                        ).all()
                        for sp in sps:
                            try:
                                prev = await wb.preview_sync(db, sp, remove_extraneous=False)
                                if prev["add_count"] > 0 or prev["will_create_playlist"]:
                                    applied = await wb.apply_sync(
                                        db,
                                        sp,
                                        preview_hash=prev["preview_hash"],
                                        remove_extraneous=False,
                                    )
                                    summary["smart_playlists_synced"].append(applied)
                            except Exception as err:
                                summary["errors"].append(f"sync {sp.name}: {err}")
                    else:
                        summary["errors"].append("未通过写前探针，已跳过自动回写 QQ 歌单。")

                auto_run = SyncRun(
                    run_type="auto_pipeline",
                    status="completed" if not summary["errors"] else "completed",
                    started_at=utcnow(),
                    finished_at=utcnow(),
                    stats_json=json.dumps(summary, ensure_ascii=False),
                    error_message="; ".join(summary["errors"]) if summary["errors"] else None,
                )
                db.add(auto_run)
                db.commit()

            self.last_run_at = utcnow().isoformat()
            self.last_summary = summary
            return summary
        finally:
            self.running_pipeline = False


auto_scheduler = AutoSyncScheduler()
