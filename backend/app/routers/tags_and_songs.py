from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import asc, delete, func, select
from sqlalchemy.orm import Session, joinedload

from app.db.database import get_db
from app.db.models import (
    QQPlaylist,
    Song,
    SongDimensionLock,
    SongTag,
    Tag,
    TagDimension,
)
from app.routers.library import _serialize_song
from app.schemas import SongOut, TagDimensionOut, TagOut
from app.services.sync_service import compute_library_overview


router = APIRouter(prefix="/api", tags=["tags-and-songs"])


class SongPatchRequest(BaseModel):
    rating: int | None = Field(default=None, ge=1, le=5)
    clear_rating: bool = False
    notes: str | None = None


class SongDimensionTagsUpdate(BaseModel):
    tag_ids: list[int] = Field(default_factory=list)
    lock: bool = True


class CreateDimensionRequest(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=40)
    is_multi_select: bool = True
    is_ai_managed: bool = False


class UpdateDimensionRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    is_ai_managed: bool | None = None
    is_visible: bool | None = None
    is_multi_select: bool | None = None


class CreateTagRequest(BaseModel):
    dimension_id: str
    name: str = Field(min_length=1, max_length=40)
    color: str | None = None


class UpdateTagRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    color: str | None = None


def _load_song_full(db: Session, song_mid: str) -> Song:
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
    return song


@router.patch("/songs/{song_mid}", response_model=SongOut)
def update_song_meta(
    song_mid: str,
    req: SongPatchRequest,
    db: Session = Depends(get_db),
) -> SongOut:
    song = db.get(Song, song_mid)
    if song is None:
        raise HTTPException(status_code=404, detail="Song not found")

    if req.clear_rating:
        song.rating = None
    elif req.rating is not None:
        song.rating = req.rating

    if req.notes is not None:
        song.notes = req.notes.strip() or None

    db.commit()
    return _serialize_song(_load_song_full(db, song_mid))


@router.put("/songs/{song_mid}/dimensions/{dimension_id}", response_model=SongOut)
def set_song_dimension_tags(
    song_mid: str,
    dimension_id: str,
    req: SongDimensionTagsUpdate,
    db: Session = Depends(get_db),
) -> SongOut:
    song = db.get(Song, song_mid)
    if song is None:
        raise HTTPException(status_code=404, detail="Song not found")

    dim = db.get(TagDimension, dimension_id)
    if dim is None:
        raise HTTPException(status_code=404, detail="Tag dimension not found")

    dim_tags = db.scalars(select(Tag).where(Tag.dimension_id == dimension_id)).all()
    valid_by_id = {t.id: t for t in dim_tags}
    dim_tag_ids = list(valid_by_id.keys())

    requested_ids = [tid for tid in dict.fromkeys(req.tag_ids) if tid in valid_by_id]
    if not dim.is_multi_select and len(requested_ids) > 1:
        requested_ids = requested_ids[:1]

    if dim_tag_ids:
        db.execute(
            delete(SongTag).where(
                SongTag.song_mid == song_mid,
                SongTag.tag_id.in_(dim_tag_ids),
            )
        )

    for tid in requested_ids:
        db.add(
            SongTag(
                song_mid=song_mid,
                tag_id=tid,
                source="manual",
                confidence=1.0,
            )
        )

    # Lock or unlock this dimension for this song
    existing_lock = db.get(SongDimensionLock, (song_mid, dimension_id))
    if req.lock and existing_lock is None:
        db.add(SongDimensionLock(song_mid=song_mid, dimension_id=dimension_id))
    elif not req.lock and existing_lock is not None:
        db.delete(existing_lock)

    db.commit()
    return _serialize_song(_load_song_full(db, song_mid))


@router.post("/songs/{song_mid}/locks/{dimension_id}", response_model=SongOut)
def lock_song_dimension(
    song_mid: str,
    dimension_id: str,
    db: Session = Depends(get_db),
) -> SongOut:
    if db.get(Song, song_mid) is None:
        raise HTTPException(status_code=404, detail="Song not found")
    if db.get(TagDimension, dimension_id) is None:
        raise HTTPException(status_code=404, detail="Dimension not found")
    if db.get(SongDimensionLock, (song_mid, dimension_id)) is None:
        db.add(SongDimensionLock(song_mid=song_mid, dimension_id=dimension_id))
        db.commit()
    return _serialize_song(_load_song_full(db, song_mid))


@router.delete("/songs/{song_mid}/locks/{dimension_id}", response_model=SongOut)
def unlock_song_dimension(
    song_mid: str,
    dimension_id: str,
    db: Session = Depends(get_db),
) -> SongOut:
    if db.get(Song, song_mid) is None:
        raise HTTPException(status_code=404, detail="Song not found")
    existing = db.get(SongDimensionLock, (song_mid, dimension_id))
    if existing is not None:
        db.delete(existing)
        db.commit()
    return _serialize_song(_load_song_full(db, song_mid))


@router.post("/tags/dimensions", response_model=TagDimensionOut)
def create_dimension(
    req: CreateDimensionRequest,
    db: Session = Depends(get_db),
) -> TagDimensionOut:
    raw_id = (req.id or "").strip().lower()
    if not raw_id:
        slug = re.sub(r"[^a-z0-9_]+", "_", req.name.lower()).strip("_")
        raw_id = slug or f"dim_{abs(hash(req.name)) % 100000}"
    if db.get(TagDimension, raw_id) is not None:
        raise HTTPException(status_code=409, detail=f"Dimension '{raw_id}' already exists")

    max_order = db.scalar(select(func.max(TagDimension.sort_order))) or 0
    dim = TagDimension(
        id=raw_id,
        name=req.name.strip(),
        is_multi_select=req.is_multi_select,
        is_ai_managed=req.is_ai_managed,
        is_builtin=False,
        sort_order=max_order + 1,
    )
    db.add(dim)
    db.commit()
    return TagDimensionOut(
        id=dim.id,
        name=dim.name,
        is_multi_select=dim.is_multi_select,
        is_ai_managed=dim.is_ai_managed,
        is_visible=dim.is_visible,
        is_builtin=dim.is_builtin,
        sort_order=dim.sort_order,
        tags=[],
    )


@router.patch("/tags/dimensions/{dimension_id}", response_model=TagDimensionOut)
def update_dimension(
    dimension_id: str,
    req: UpdateDimensionRequest,
    db: Session = Depends(get_db),
) -> TagDimensionOut:
    dim = (
        db.scalars(
            select(TagDimension)
            .where(TagDimension.id == dimension_id)
            .options(joinedload(TagDimension.tags))
        )
        .unique()
        .first()
    )
    if dim is None:
        raise HTTPException(status_code=404, detail="Dimension not found")
    if req.name is not None:
        dim.name = req.name.strip()
    if req.is_ai_managed is not None:
        dim.is_ai_managed = req.is_ai_managed
    if req.is_visible is not None:
        dim.is_visible = req.is_visible
    if req.is_multi_select is not None:
        dim.is_multi_select = req.is_multi_select
    db.commit()
    return TagDimensionOut(
        id=dim.id,
        name=dim.name,
        is_multi_select=dim.is_multi_select,
        is_ai_managed=dim.is_ai_managed,
        is_visible=dim.is_visible,
        is_builtin=dim.is_builtin,
        sort_order=dim.sort_order,
        tags=[
            TagOut(
                id=t.id,
                dimension_id=t.dimension_id,
                name=t.name,
                color=t.color,
                is_builtin=t.is_builtin,
                sort_order=t.sort_order,
            )
            for t in sorted(dim.tags, key=lambda x: (x.sort_order, x.id))
        ],
    )


@router.delete("/tags/dimensions/{dimension_id}")
def delete_dimension(dimension_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    dim = db.get(TagDimension, dimension_id)
    if dim is None:
        raise HTTPException(status_code=404, detail="Dimension not found")
    if dim.is_builtin:
        raise HTTPException(status_code=400, detail="内置维度不能删除，可增删其中的标签。")
    db.delete(dim)
    db.commit()
    return {"deleted": dimension_id}


@router.post("/tags", response_model=TagOut)
def create_tag(req: CreateTagRequest, db: Session = Depends(get_db)) -> TagOut:
    dim = db.get(TagDimension, req.dimension_id)
    if dim is None:
        raise HTTPException(status_code=404, detail="Dimension not found")
    name = req.name.strip()
    dup = db.scalar(
        select(Tag).where(Tag.dimension_id == req.dimension_id, Tag.name == name)
    )
    if dup is not None:
        raise HTTPException(status_code=409, detail="该维度下已存在同名标签")

    max_order = (
        db.scalar(select(func.max(Tag.sort_order)).where(Tag.dimension_id == req.dimension_id)) or 0
    )
    tag = Tag(
        dimension_id=req.dimension_id,
        name=name,
        color=req.color,
        is_builtin=False,
        sort_order=max_order + 1,
    )
    db.add(tag)
    db.commit()
    db.refresh(tag)
    return TagOut(
        id=tag.id,
        dimension_id=tag.dimension_id,
        name=tag.name,
        color=tag.color,
        is_builtin=tag.is_builtin,
        sort_order=tag.sort_order,
    )


@router.patch("/tags/{tag_id}", response_model=TagOut)
def update_tag(tag_id: int, req: UpdateTagRequest, db: Session = Depends(get_db)) -> TagOut:
    tag = db.get(Tag, tag_id)
    if tag is None:
        raise HTTPException(status_code=404, detail="Tag not found")
    if req.name is not None:
        new_name = req.name.strip()
        if new_name != tag.name:
            dup = db.scalar(
                select(Tag).where(Tag.dimension_id == tag.dimension_id, Tag.name == new_name)
            )
            if dup is not None:
                raise HTTPException(status_code=409, detail="该维度下已存在同名标签")
            tag.name = new_name
    if req.color is not None:
        tag.color = req.color or None
    db.commit()
    db.refresh(tag)
    return TagOut(
        id=tag.id,
        dimension_id=tag.dimension_id,
        name=tag.name,
        color=tag.color,
        is_builtin=tag.is_builtin,
        sort_order=tag.sort_order,
    )


@router.delete("/tags/{tag_id}")
def delete_tag(tag_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    tag = db.get(Tag, tag_id)
    if tag is None:
        raise HTTPException(status_code=404, detail="Tag not found")
    db.delete(tag)
    db.commit()
    return {"deleted": tag_id}


@router.get("/analytics/details")
def analytics_details(db: Session = Depends(get_db)) -> dict[str, Any]:
    overview = compute_library_overview(db)

    ai_status_rows = db.execute(
        select(Song.ai_status, func.count(Song.song_mid)).group_by(Song.ai_status)
    ).all()
    ai_status_counts = {row[0]: row[1] for row in ai_status_rows}

    # Tag distribution grouped by dimension
    dims = db.scalars(select(TagDimension).order_by(asc(TagDimension.sort_order))).all()
    tag_count_rows = db.execute(
        select(Tag.dimension_id, Tag.name, func.count(SongTag.song_mid))
        .join(SongTag, SongTag.tag_id == Tag.id)
        .group_by(Tag.dimension_id, Tag.name)
        .order_by(func.count(SongTag.song_mid).desc())
    ).all()

    dist_map: dict[str, list[dict[str, Any]]] = {d.id: [] for d in dims}
    for dim_id, tag_name, cnt in tag_count_rows:
        dist_map.setdefault(dim_id, []).append({"name": tag_name, "count": cnt})

    distributions = [
        {"dimension_id": d.id, "dimension_name": d.name, "items": dist_map.get(d.id, [])}
        for d in dims
    ]

    # Top singers
    singer_rows = db.execute(
        select(Song.singer_names, func.count(Song.song_mid).label("cnt"))
        .where(Song.singer_names != "")
        .group_by(Song.singer_names)
        .order_by(func.count(Song.song_mid).desc())
        .limit(15)
    ).all()
    top_singers = [{"name": r.singer_names, "count": r.cnt} for r in singer_rows]

    # Playlists summary
    playlists = db.scalars(
        select(QQPlaylist).order_by(QQPlaylist.is_liked_playlist.desc(), QQPlaylist.song_count.desc())
    ).all()
    playlist_stats = [
        {"dir_id": p.dir_id, "name": p.name, "song_count": p.song_count, "is_liked": p.is_liked_playlist}
        for p in playlists
    ]

    locked_songs_count = (
        db.scalar(select(func.count(func.distinct(SongDimensionLock.song_mid)))) or 0
    )

    return {
        "overview": overview,
        "ai_status_counts": ai_status_counts,
        "locked_songs_count": locked_songs_count,
        "distributions": distributions,
        "top_singers": top_singers,
        "playlists": playlist_stats,
    }
