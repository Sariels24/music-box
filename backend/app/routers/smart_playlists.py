from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import asc, select
from sqlalchemy.orm import Session

from app.adapters.qqmusic_mcp import ReadOnlyGuardError
from app.db.database import get_db
from app.db.models import SmartPlaylist
from app.routers.library import _serialize_song
from app.services.rule_engine import evaluate_smart_playlist, parse_rules_json
from app.services.writeback_service import WritebackService


router = APIRouter(prefix="/api", tags=["smart-playlists"])


def get_writeback_service() -> WritebackService:
    return WritebackService()


class RuleItem(BaseModel):
    field: str
    op: str
    value: Any = None


class SmartPlaylistPayload(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = None
    match_mode: str = Field(default="ALL", pattern="^(ALL|ANY)$")
    rules: list[RuleItem] = Field(default_factory=list)
    auto_include_new: bool = True
    sync_to_qq: bool = False
    keep_original_liked: bool = True


class PreviewRulesRequest(BaseModel):
    match_mode: str = Field(default="ALL", pattern="^(ALL|ANY)$")
    rules: list[RuleItem] = Field(default_factory=list)
    limit: int = Field(default=30, ge=1, le=200)


class SyncPreviewRequest(BaseModel):
    remove_extraneous: bool = False
    max_songs: int = Field(default=500, ge=1, le=2000)


class SyncApplyRequest(BaseModel):
    preview_hash: str = Field(min_length=16)
    remove_extraneous: bool = False
    max_songs: int = Field(default=500, ge=1, le=2000)


def _serialize_smart_playlist(db: Session, sp: SmartPlaylist) -> dict[str, Any]:
    rules = parse_rules_json(sp.rules_json)
    matched_count, _ = evaluate_smart_playlist(db, rules, sp.match_mode, limit=0, with_relations=False)
    return {
        "id": sp.id,
        "name": sp.name,
        "description": sp.description,
        "match_mode": sp.match_mode,
        "rules": rules,
        "auto_include_new": sp.auto_include_new,
        "sync_to_qq": sp.sync_to_qq,
        "keep_original_liked": sp.keep_original_liked,
        "qq_dir_id": sp.qq_dir_id,
        "qq_tid": sp.qq_tid,
        "h5_url": f"https://i2.y.qq.com/a/playlist/{sp.qq_tid}" if sp.qq_tid else None,
        "desktop_url": f"https://y.qq.com/n/ryqq/playlist/{sp.qq_tid}" if sp.qq_tid else None,
        "matched_count": matched_count,
        "last_synced_at": sp.last_synced_at,
        "created_at": sp.created_at,
        "updated_at": sp.updated_at,
    }


@router.get("/smart-playlists")
def list_smart_playlists(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    items = db.scalars(select(SmartPlaylist).order_by(asc(SmartPlaylist.id))).all()
    return [_serialize_smart_playlist(db, sp) for sp in items]


@router.post("/smart-playlists")
def create_smart_playlist(req: SmartPlaylistPayload, db: Session = Depends(get_db)) -> dict[str, Any]:
    name = req.name.strip()
    dup = db.scalar(select(SmartPlaylist).where(SmartPlaylist.name == name))
    if dup is not None:
        raise HTTPException(status_code=409, detail=f"已存在同名智能歌单「{name}」")

    sp = SmartPlaylist(
        name=name,
        description=(req.description or "").strip() or None,
        match_mode=req.match_mode,
        rules_json=json.dumps([r.model_dump() for r in req.rules], ensure_ascii=False),
        auto_include_new=req.auto_include_new,
        sync_to_qq=req.sync_to_qq,
        keep_original_liked=True,  # Always preserve original liked songs
    )
    db.add(sp)
    db.commit()
    db.refresh(sp)
    return _serialize_smart_playlist(db, sp)


@router.post("/smart-playlists/preview-rules")
def preview_smart_playlist_rules(
    req: PreviewRulesRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rules_raw = [r.model_dump() for r in req.rules]
    total, songs = evaluate_smart_playlist(
        db, rules_raw, req.match_mode, limit=req.limit, with_relations=True
    )
    return {
        "total": total,
        "items": [_serialize_song(s) for s in songs],
    }


@router.get("/smart-playlists/{sp_id}")
def get_smart_playlist(
    sp_id: int,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sp = db.get(SmartPlaylist, sp_id)
    if sp is None:
        raise HTTPException(status_code=404, detail="智能歌单不存在")
    rules = parse_rules_json(sp.rules_json)
    total, songs = evaluate_smart_playlist(
        db, rules, sp.match_mode, offset=offset, limit=limit, with_relations=True
    )
    data = _serialize_smart_playlist(db, sp)
    data["total"] = total
    data["songs"] = [_serialize_song(s) for s in songs]
    return data


@router.put("/smart-playlists/{sp_id}")
def update_smart_playlist(
    sp_id: int,
    req: SmartPlaylistPayload,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sp = db.get(SmartPlaylist, sp_id)
    if sp is None:
        raise HTTPException(status_code=404, detail="智能歌单不存在")

    name = req.name.strip()
    if name != sp.name:
        dup = db.scalar(select(SmartPlaylist).where(SmartPlaylist.name == name))
        if dup is not None:
            raise HTTPException(status_code=409, detail=f"已存在同名智能歌单「{name}」")
        sp.name = name

    sp.description = (req.description or "").strip() or None
    sp.match_mode = req.match_mode
    sp.rules_json = json.dumps([r.model_dump() for r in req.rules], ensure_ascii=False)
    sp.auto_include_new = req.auto_include_new
    sp.sync_to_qq = req.sync_to_qq
    sp.keep_original_liked = True
    db.commit()
    db.refresh(sp)
    return _serialize_smart_playlist(db, sp)


@router.delete("/smart-playlists/{sp_id}")
def delete_smart_playlist(sp_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    sp = db.get(SmartPlaylist, sp_id)
    if sp is None:
        raise HTTPException(status_code=404, detail="智能歌单不存在")
    db.delete(sp)
    db.commit()
    return {"deleted": sp_id, "note": "仅删除了 MusicBox 本地规则，未改动 QQ 音乐云端歌单。"}


@router.get("/writeback/status")
async def writeback_status(svc: WritebackService = Depends(get_writeback_service)) -> dict[str, Any]:
    try:
        return await svc.get_write_status()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"检查写入状态失败: {exc}") from exc


@router.post("/writeback/probe")
async def run_writeback_probe(svc: WritebackService = Depends(get_writeback_service)) -> dict[str, Any]:
    try:
        res = await svc.probe_write_capability()
        return {"ok": True, "probe": res}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"写前探针失败（为安全起见未解锁写入）: {exc}") from exc


@router.post("/smart-playlists/{sp_id}/sync-preview")
async def preview_smart_playlist_writeback(
    sp_id: int,
    req: SyncPreviewRequest,
    db: Session = Depends(get_db),
    svc: WritebackService = Depends(get_writeback_service),
) -> dict[str, Any]:
    sp = db.get(SmartPlaylist, sp_id)
    if sp is None:
        raise HTTPException(status_code=404, detail="智能歌单不存在")
    try:
        return await svc.preview_sync(
            db, sp, remove_extraneous=req.remove_extraneous, max_songs=req.max_songs
        )
    except ReadOnlyGuardError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"预览同步差异失败: {exc}") from exc


@router.post("/smart-playlists/{sp_id}/sync-apply")
async def apply_smart_playlist_writeback(
    sp_id: int,
    req: SyncApplyRequest,
    db: Session = Depends(get_db),
    svc: WritebackService = Depends(get_writeback_service),
) -> dict[str, Any]:
    sp = db.get(SmartPlaylist, sp_id)
    if sp is None:
        raise HTTPException(status_code=404, detail="智能歌单不存在")
    try:
        return await svc.apply_sync(
            db,
            sp,
            preview_hash=req.preview_hash,
            remove_extraneous=req.remove_extraneous,
            max_songs=req.max_songs,
        )
    except ReadOnlyGuardError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"同步到 QQ 音乐失败: {exc}") from exc
