from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import asc, desc, exists, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.adapters.qqmusic_mcp import QQMusicMCPAdapter, ReadOnlyGuardError
from app.config import settings
from app.db.database import get_db
from app.db.models import (
    QQPlaylist,
    QQPlaylistSong,
    Song,
    SongTag,
    SyncRun,
    Tag,
    TagDimension,
)
from app.schemas import (
    LoginRequest,
    PlaylistOut,
    SongListResponse,
    SongOut,
    SongTagOut,
    SyncReadOnlyRequest,
    SyncRunOut,
    TagDimensionOut,
    TagOut,
)
from app.services.sync_service import (
    SyncService,
    compute_library_overview,
    export_local_backup,
)


router = APIRouter(prefix="/api", tags=["musicbox"])


def get_mcp_adapter() -> QQMusicMCPAdapter:
    return QQMusicMCPAdapter()


def _serialize_song(song: Song) -> SongOut:
    return SongOut(
        song_mid=song.song_mid,
        song_id=song.song_id,
        title=song.title,
        subtitle=song.subtitle,
        singer_names=song.singer_names,
        album_mid=song.album_mid,
        album_name=song.album_name,
        duration_sec=song.duration_sec,
        release_date=song.release_date,
        release_year=song.release_year,
        qq_language=song.qq_language,
        is_liked=song.is_liked,
        liked_order=song.liked_order,
        rating=song.rating,
        notes=song.notes,
        ai_status=song.ai_status,
        ai_confidence=song.ai_confidence,
        ai_reason=song.ai_reason,
        enriched_at=song.enriched_at,
        first_seen_at=song.first_seen_at,
        tags=[
            SongTagOut(
                tag_id=st.tag_id,
                dimension_id=st.tag.dimension_id,
                name=st.tag.name,
                source=st.source,
                confidence=st.confidence,
            )
            for st in song.song_tags
        ],
        locked_dimensions=[lk.dimension_id for lk in song.dimension_locks],
        h5_url=f"https://i2.y.qq.com/a/song/{song.song_mid}",
        desktop_url=f"https://y.qq.com/n/ryqq/songDetail/{song.song_mid}",
    )


def _serialize_sync_run(run: SyncRun) -> SyncRunOut:
    try:
        stats = json.loads(run.stats_json or "{}")
    except json.JSONDecodeError:
        stats = {}
    return SyncRunOut(
        id=run.id,
        run_type=run.run_type,
        status=run.status,
        started_at=run.started_at,
        finished_at=run.finished_at,
        stats=stats,
        error_message=run.error_message,
        qq_export_id=run.qq_export_id,
    )


@router.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.version,
        "read_only_mode": settings.read_only_mode,
        "db_path": str(settings.db_path),
        "mcp_command": settings.resolve_mcp_command(),
    }


@router.get("/qq/status")
async def qq_status(adapter: QQMusicMCPAdapter = Depends(get_mcp_adapter)) -> dict[str, Any]:
    if not adapter.has_local_session():
        return {
            "ok": True,
            "logged_in": False,
            "needs_login": True,
            "read_only_mode": adapter.read_only_mode,
            "qqmusic": None,
        }
    try:
        status_payload = await adapter.get_status()
        return {
            "ok": True,
            "logged_in": True,
            "needs_login": False,
            "read_only_mode": adapter.read_only_mode,
            "qqmusic": status_payload,
        }
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"qqmusic-mcp unavailable: {exc}") from exc


@router.get("/qq/tools")
async def qq_tools(adapter: QQMusicMCPAdapter = Depends(get_mcp_adapter)) -> dict[str, Any]:
    try:
        tools = await adapter.list_tools()
        return {"count": len(tools), "tools": tools}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Failed to list MCP tools: {exc}") from exc


@router.post("/qq/login")
async def qq_login(
    req: LoginRequest,
    adapter: QQMusicMCPAdapter = Depends(get_mcp_adapter),
) -> dict[str, Any]:
    try:
        return await adapter.trigger_login(force=req.force, login_timeout=req.login_timeout)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to trigger qqmusic-mcp login: {exc}") from exc


@router.post("/sync/readonly", response_model=SyncRunOut)
async def sync_readonly(
    req: SyncReadOnlyRequest,
    db: Session = Depends(get_db),
    adapter: QQMusicMCPAdapter = Depends(get_mcp_adapter),
) -> SyncRunOut:
    service = SyncService(adapter)
    try:
        run = await service.run_readonly_sync(
            db,
            include_playlists=req.include_playlists,
            enrich_metadata=req.enrich_metadata,
            enrich_limit=req.enrich_limit,
            page_size=req.page_size,
        )
        return _serialize_sync_run(run)
    except ReadOnlyGuardError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Read-only sync failed: {exc}") from exc


@router.get("/sync/runs", response_model=list[SyncRunOut])
def list_sync_runs(
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[SyncRunOut]:
    runs = db.scalars(select(SyncRun).order_by(desc(SyncRun.started_at)).limit(limit)).all()
    return [_serialize_sync_run(r) for r in runs]


@router.get("/songs", response_model=SongListResponse)
def list_songs(
    q: str | None = Query(default=None, description="Search title, singer, or album"),
    is_liked: bool | None = None,
    ai_status: str | None = None,
    playlist_dir_id: str | None = None,
    year_min: int | None = None,
    year_max: int | None = None,
    rating_min: int | None = Query(default=None, ge=1, le=5),
    tag_filters: list[str] | None = Query(
        default=None,
        description="Dimension tag filters in 'dim:tag1,tag2' format (AND across dims, OR within a dim)",
    ),
    exclude_tags: list[str] | None = Query(
        default=None,
        description="Excluded dimension tags in 'dim:tag1,tag2' format",
    ),
    sort: str = Query(default="liked_order", pattern="^(liked_order|recent|year_desc|year_asc|title|rating_desc)$"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> SongListResponse:
    stmt = select(Song)

    if q and q.strip():
        like_pat = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Song.title.ilike(like_pat),
                Song.singer_names.ilike(like_pat),
                Song.album_name.ilike(like_pat),
            )
        )

    if is_liked is not None:
        stmt = stmt.where(Song.is_liked.is_(is_liked))

    if ai_status:
        stmt = stmt.where(Song.ai_status == ai_status)

    if playlist_dir_id:
        if playlist_dir_id == "201":
            stmt = stmt.where(Song.is_liked.is_(True))
        else:
            stmt = stmt.where(
                exists().where(
                    QQPlaylistSong.song_mid == Song.song_mid,
                    QQPlaylistSong.dir_id == playlist_dir_id,
                )
            )

    if year_min is not None:
        stmt = stmt.where(Song.release_year >= year_min)
    if year_max is not None:
        stmt = stmt.where(Song.release_year <= year_max)
    if rating_min is not None:
        stmt = stmt.where(Song.rating >= rating_min)

    if tag_filters:
        for raw_filter in tag_filters:
            if ":" not in raw_filter:
                continue
            dim_id, raw_names = raw_filter.split(":", 1)
            names = [n.strip() for n in raw_names.split(",") if n.strip()]
            if not names:
                continue
            stmt = stmt.where(
                exists().where(
                    SongTag.song_mid == Song.song_mid,
                    SongTag.tag_id == Tag.id,
                    Tag.dimension_id == dim_id.strip(),
                    Tag.name.in_(names),
                )
            )

    if exclude_tags:
        for raw_filter in exclude_tags:
            if ":" not in raw_filter:
                continue
            dim_id, raw_names = raw_filter.split(":", 1)
            names = [n.strip() for n in raw_names.split(",") if n.strip()]
            if not names:
                continue
            stmt = stmt.where(
                ~exists().where(
                    SongTag.song_mid == Song.song_mid,
                    SongTag.tag_id == Tag.id,
                    Tag.dimension_id == dim_id.strip(),
                    Tag.name.in_(names),
                )
            )

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    if sort == "recent":
        stmt = stmt.order_by(desc(Song.first_seen_at), asc(Song.title))
    elif sort == "year_desc":
        stmt = stmt.order_by(desc(Song.release_year).nullslast(), asc(Song.title))
    elif sort == "year_asc":
        stmt = stmt.order_by(asc(Song.release_year).nullslast(), asc(Song.title))
    elif sort == "title":
        stmt = stmt.order_by(asc(Song.title))
    elif sort == "rating_desc":
        stmt = stmt.order_by(desc(Song.rating).nullslast(), asc(Song.title))
    else:
        stmt = stmt.order_by(asc(Song.liked_order).nullslast(), desc(Song.first_seen_at))

    songs = (
        db.scalars(
            stmt.options(
                joinedload(Song.song_tags).joinedload(SongTag.tag),
                joinedload(Song.dimension_locks),
            )
            .offset(offset)
            .limit(limit)
        )
        .unique()
        .all()
    )

    return SongListResponse(
        total=total,
        offset=offset,
        limit=limit,
        items=[_serialize_song(s) for s in songs],
    )


@router.get("/songs/{song_mid}", response_model=SongOut)
def get_song(song_mid: str, db: Session = Depends(get_db)) -> SongOut:
    song = (
        db.scalars(
            select(Song)
            .where(Song.song_mid == song_mid)
            .options(
                joinedload(Song.song_tags).joinedload(SongTag.tag),
                joinedload(Song.dimension_locks),
            )
        )
        .unique()
        .first()
    )
    if song is None:
        raise HTTPException(status_code=404, detail="Song not found")
    return _serialize_song(song)


@router.get("/playlists", response_model=list[PlaylistOut])
def list_playlists(db: Session = Depends(get_db)) -> list[PlaylistOut]:
    playlists = db.scalars(
        select(QQPlaylist).order_by(desc(QQPlaylist.is_liked_playlist), asc(QQPlaylist.name))
    ).all()
    return [
        PlaylistOut(
            dir_id=p.dir_id,
            tid=p.tid,
            name=p.name,
            is_liked_playlist=p.is_liked_playlist,
            song_count=p.song_count,
            last_synced_at=p.last_synced_at,
            h5_url=f"https://i2.y.qq.com/a/playlist/{p.tid}" if p.tid else None,
        )
        for p in playlists
    ]


@router.get("/tags/dimensions", response_model=list[TagDimensionOut])
def list_tag_dimensions(db: Session = Depends(get_db)) -> list[TagDimensionOut]:
    dims = (
        db.scalars(
            select(TagDimension)
            .options(joinedload(TagDimension.tags))
            .order_by(asc(TagDimension.sort_order))
        )
        .unique()
        .all()
    )
    return [
        TagDimensionOut(
            id=d.id,
            name=d.name,
            is_multi_select=d.is_multi_select,
            is_ai_managed=d.is_ai_managed,
            is_visible=d.is_visible,
            is_builtin=d.is_builtin,
            sort_order=d.sort_order,
            tags=[
                TagOut(
                    id=t.id,
                    dimension_id=t.dimension_id,
                    name=t.name,
                    color=t.color,
                    is_builtin=t.is_builtin,
                    sort_order=t.sort_order,
                )
                for t in sorted(d.tags, key=lambda x: (x.sort_order, x.id))
            ],
        )
        for d in dims
    ]


@router.get("/analytics/overview")
def analytics_overview(db: Session = Depends(get_db)) -> dict[str, Any]:
    return compute_library_overview(db)


@router.post("/backups/export")
def create_backup(db: Session = Depends(get_db)) -> dict[str, Any]:
    return export_local_backup(db)
