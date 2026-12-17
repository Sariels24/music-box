from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import asc, delete, or_, select
from sqlalchemy.orm import Session

from app.adapters.qqmusic_mcp import QQMusicMCPAdapter
from app.db.database import SessionLocal, get_db
from app.db.models import Song, SongTag, SyncRun, utcnow
from app.services.ai_service import (
    ai_job_manager,
    call_openai_compatible_chat,
    load_ai_config,
    save_ai_config,
)
from app.services.sync_service import normalize_song_payload, upsert_song_from_payload


router = APIRouter(prefix="/api", tags=["ai-and-jobs"])


class AIConfigUpdateRequest(BaseModel):
    provider_preset: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    clear_api_key: bool = False
    model: str | None = None
    batch_size: int | None = Field(default=None, ge=1, le=30)
    concurrency: int | None = Field(default=None, ge=1, le=5)
    custom_prompt: str | None = None


class AITagStartRequest(BaseModel):
    scope: str = Field(
        default="liked_pending",
        pattern="^(liked_pending|pending|needs_review|failed|all_liked|all|song_mids)$",
    )
    song_mids: list[str] | None = None
    limit: int | None = Field(default=None, ge=1, le=5000)


class EnrichStartRequest(BaseModel):
    max_songs: int | None = Field(default=None, ge=1, le=10000)
    scope: str = Field(default="unenriched", pattern="^(unenriched|liked_only|all)$")


@dataclass
class EnrichJobState:
    status: str = "idle"
    total: int = 0
    processed: int = 0
    enriched: int = 0
    errors: int = 0
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "total": self.total,
            "processed": self.processed,
            "enriched": self.enriched,
            "errors": self.errors,
            "error": self.error,
        }


class EnrichJobManager:
    def __init__(self) -> None:
        self.state = EnrichJobState()
        self._task: asyncio.Task[None] | None = None
        self._cancel = False

    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    def cancel(self) -> bool:
        if not self.is_running():
            return False
        self._cancel = True
        return True

    def start(self, max_songs: int | None = None, scope: str = "unenriched") -> dict[str, Any]:
        if self.is_running():
            raise RuntimeError("元数据补全任务正在运行中。")
        self._cancel = False
        self.state = EnrichJobState(status="running")
        self._task = asyncio.create_task(self._run(max_songs, scope))
        return self.state.to_dict()

    async def _run(self, max_songs: int | None, scope: str) -> None:
        adapter = QQMusicMCPAdapter(read_only_mode=True)
        run_id: int | None = None
        try:
            with SessionLocal() as db:
                stmt = select(Song.song_mid)
                if scope == "liked_only":
                    stmt = stmt.where(
                        Song.is_liked.is_(True),
                        or_(Song.enriched_at.is_(None), Song.qq_language.is_(None)),
                    )
                elif scope == "unenriched":
                    stmt = stmt.where(
                        or_(Song.enriched_at.is_(None), Song.qq_language.is_(None))
                    )
                stmt = stmt.order_by(Song.is_liked.desc(), asc(Song.liked_order).nullslast(), asc(Song.title))
                if max_songs:
                    stmt = stmt.limit(max_songs)
                target_mids = list(db.scalars(stmt).all())

                if not target_mids:
                    self.state = EnrichJobState(status="completed", total=0)
                    return

                run = SyncRun(run_type="enrich", status="running", started_at=utcnow())
                db.add(run)
                db.commit()
                run_id = run.id

            self.state.total = len(target_mids)

            async with adapter.session():
                chunk_size = 15
                for start in range(0, len(target_mids), chunk_size):
                    if self._cancel:
                        self.state.status = "cancelled"
                        break
                    chunk = target_mids[start : start + chunk_size]
                    details: list[tuple[str, dict[str, Any] | None, Exception | None]] = []
                    for mid in chunk:
                        if self._cancel:
                            break
                        try:
                            detail = await adapter.get_song_detail(mid)
                            details.append((mid, detail, None))
                        except Exception as err:
                            details.append((mid, None, err))
                        await asyncio.sleep(0.05)

                    with SessionLocal() as db:
                        for mid, detail, err in details:
                            self.state.processed += 1
                            if err is not None or not isinstance(detail, dict):
                                self.state.errors += 1
                                if err is not None:
                                    self.state.error = str(err)
                                continue
                            norm = normalize_song_payload(detail)
                            if not norm:
                                continue
                            upsert_song_from_payload(db, norm, mark_enriched=True)
                            self.state.enriched += 1
                        db.commit()

            if self.state.status == "running":
                self.state.status = "completed"
        except Exception as exc:
            self.state.status = "failed"
            self.state.error = str(exc)
        finally:
            if run_id is not None:
                with SessionLocal() as db:
                    run = db.get(SyncRun, run_id)
                    if run is not None:
                        run.status = self.state.status
                        run.finished_at = utcnow()
                        run.error_message = self.state.error
                        run.stats_json = json.dumps(self.state.to_dict(), ensure_ascii=False)
                        db.commit()


enrich_job_manager = EnrichJobManager()


@router.get("/settings/ai")
def get_ai_settings(db: Session = Depends(get_db)) -> dict[str, Any]:
    return load_ai_config(db, include_secret=False)


@router.put("/settings/ai")
def update_ai_settings(req: AIConfigUpdateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    return save_ai_config(db, req.model_dump(exclude_none=True))


@router.post("/settings/ai/test")
async def test_ai_settings(db: Session = Depends(get_db)) -> dict[str, Any]:
    cfg = load_ai_config(db, include_secret=True)
    if not cfg["base_url"] or not cfg["model"]:
        raise HTTPException(status_code=400, detail="请先配置 Base URL 和 Model。")
    try:
        res = await call_openai_compatible_chat(
            base_url=cfg["base_url"],
            api_key=cfg["api_key"],
            model=cfg["model"],
            system_prompt="You are a connectivity check assistant. Respond strictly in JSON.",
            user_prompt='Return exactly: {"ok": true, "message": "connected"}',
            timeout_sec=30.0,
        )
        return {"ok": True, "model": cfg["model"], "response": res["parsed"], "usage": res["usage"]}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"模型连接测试失败: {exc}") from exc


@router.post("/ai/tag/start")
async def start_ai_tagging(req: AITagStartRequest) -> dict[str, Any]:
    try:
        return ai_job_manager.start(
            scope=req.scope,
            song_mids=req.song_mids,
            limit=req.limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/ai/tag/status")
def get_ai_tagging_status() -> dict[str, Any]:
    return ai_job_manager.state.to_dict()


@router.post("/ai/tag/cancel")
def cancel_ai_tagging() -> dict[str, Any]:
    cancelled = ai_job_manager.request_cancel()
    return {"cancel_requested": cancelled, "state": ai_job_manager.state.to_dict()}


@router.post("/ai/tags/reset")
def reset_ai_tags(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Clear only AI-generated tags so user can re-run with improved prompt/taxonomy.
    Preserves all manual tags, dimension locks, and free deterministic rule tags."""
    if ai_job_manager.is_running():
        raise HTTPException(status_code=409, detail="请先停止正在运行的 AI 分类任务。")
    deleted = db.execute(delete(SongTag).where(SongTag.source == "ai")).rowcount or 0
    songs = db.scalars(select(Song).where(Song.ai_status != "pending")).all()
    for s in songs:
        s.ai_status = "pending"
        s.ai_confidence = None
        s.ai_reason = None
        s.ai_tagged_at = None
    db.commit()
    return {"deleted_ai_tags": deleted, "reset_songs": len(songs)}


@router.post("/sync/enrich/start")
async def start_enrichment(req: EnrichStartRequest) -> dict[str, Any]:
    try:
        return enrich_job_manager.start(max_songs=req.max_songs, scope=req.scope)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/sync/enrich/status")
def get_enrichment_status() -> dict[str, Any]:
    return enrich_job_manager.state.to_dict()


@router.post("/sync/enrich/cancel")
def cancel_enrichment() -> dict[str, Any]:
    cancelled = enrich_job_manager.cancel()
    return {"cancel_requested": cancelled, "state": enrich_job_manager.state.to_dict()}
