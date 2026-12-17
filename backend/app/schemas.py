from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class TagOut(BaseModel):
    id: int
    dimension_id: str
    name: str
    color: str | None = None
    is_builtin: bool
    sort_order: int


class TagDimensionOut(BaseModel):
    id: str
    name: str
    is_multi_select: bool
    is_ai_managed: bool
    is_visible: bool = True
    is_builtin: bool
    sort_order: int
    tags: list[TagOut] = Field(default_factory=list)


class SongTagOut(BaseModel):
    tag_id: int
    dimension_id: str
    name: str
    source: str
    confidence: float | None = None


class SongOut(BaseModel):
    song_mid: str
    song_id: str | None = None
    title: str
    subtitle: str | None = None
    singer_names: str
    album_mid: str | None = None
    album_name: str | None = None
    duration_sec: int | None = None
    release_date: str | None = None
    release_year: int | None = None
    qq_language: str | None = None
    is_liked: bool
    liked_order: int | None = None
    rating: int | None = None
    notes: str | None = None
    ai_status: str
    ai_confidence: float | None = None
    ai_reason: str | None = None
    enriched_at: datetime | None = None
    first_seen_at: datetime
    tags: list[SongTagOut] = Field(default_factory=list)
    locked_dimensions: list[str] = Field(default_factory=list)
    h5_url: str
    desktop_url: str


class SongListResponse(BaseModel):
    total: int
    offset: int
    limit: int
    items: list[SongOut]


class PlaylistOut(BaseModel):
    dir_id: str
    tid: str | None = None
    name: str
    is_liked_playlist: bool
    song_count: int
    last_synced_at: datetime | None = None
    h5_url: str | None = None


class SyncReadOnlyRequest(BaseModel):
    include_playlists: bool = True
    enrich_metadata: bool = True
    enrich_limit: int | None = Field(default=None, ge=1)
    page_size: int = Field(default=100, ge=10, le=500)


class SyncRunOut(BaseModel):
    id: int
    run_type: str
    status: str
    started_at: datetime
    finished_at: datetime | None = None
    stats: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    qq_export_id: str | None = None


class LoginRequest(BaseModel):
    force: bool = False
    login_timeout: int = Field(default=600, ge=60, le=1800)
