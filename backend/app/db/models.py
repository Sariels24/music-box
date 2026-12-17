from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Song(Base):
    __tablename__ = "songs"

    song_mid: Mapped[str] = mapped_column(String(64), primary_key=True)
    song_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    subtitle: Mapped[str | None] = mapped_column(String(255), nullable=True)
    singers_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    singer_names: Mapped[str] = mapped_column(String(512), default="", nullable=False, index=True)
    album_mid: Mapped[str | None] = mapped_column(String(64), nullable=True)
    album_name: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    duration_sec: Mapped[int | None] = mapped_column(Integer, nullable=True)

    release_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    release_year: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    qq_language: Mapped[str | None] = mapped_column(String(64), nullable=True)
    qq_genre: Mapped[str | None] = mapped_column(String(64), nullable=True)
    version_flags_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)

    is_liked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    liked_order: Mapped[int | None] = mapped_column(Integer, nullable=True)

    rating: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    ai_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False, index=True)
    ai_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_tagged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    raw_metadata_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    enriched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    song_tags: Mapped[list["SongTag"]] = relationship(
        back_populates="song",
        cascade="all, delete-orphan",
    )
    dimension_locks: Mapped[list["SongDimensionLock"]] = relationship(
        back_populates="song",
        cascade="all, delete-orphan",
    )
    playlist_memberships: Mapped[list["QQPlaylistSong"]] = relationship(
        back_populates="song",
        cascade="all, delete-orphan",
    )


class QQPlaylist(Base):
    __tablename__ = "qq_playlists"

    dir_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tid: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    is_liked_playlist: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    song_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    raw_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    songs: Mapped[list["QQPlaylistSong"]] = relationship(
        back_populates="playlist",
        cascade="all, delete-orphan",
    )


class QQPlaylistSong(Base):
    __tablename__ = "qq_playlist_songs"

    dir_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("qq_playlists.dir_id", ondelete="CASCADE"),
        primary_key=True,
    )
    song_mid: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("songs.song_mid", ondelete="CASCADE"),
        primary_key=True,
    )
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    playlist: Mapped["QQPlaylist"] = relationship(back_populates="songs")
    song: Mapped["Song"] = relationship(back_populates="playlist_memberships")


class TagDimension(Base):
    __tablename__ = "tag_dimensions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    is_multi_select: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_ai_managed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_visible: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    tags: Mapped[list["Tag"]] = relationship(
        back_populates="dimension",
        cascade="all, delete-orphan",
    )


class Tag(Base):
    __tablename__ = "tags"
    __table_args__ = (UniqueConstraint("dimension_id", "name", name="uq_tag_dimension_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dimension_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("tag_dimensions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    color: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    dimension: Mapped["TagDimension"] = relationship(back_populates="tags")
    song_tags: Mapped[list["SongTag"]] = relationship(
        back_populates="tag",
        cascade="all, delete-orphan",
    )


class SongTag(Base):
    __tablename__ = "song_tags"

    song_mid: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("songs.song_mid", ondelete="CASCADE"),
        primary_key=True,
    )
    tag_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("tags.id", ondelete="CASCADE"),
        primary_key=True,
    )
    source: Mapped[str] = mapped_column(String(16), default="manual", nullable=False)  # rule | ai | manual
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    song: Mapped["Song"] = relationship(back_populates="song_tags")
    tag: Mapped["Tag"] = relationship(back_populates="song_tags")


Index("ix_song_tags_tag_id", SongTag.tag_id)


class SongDimensionLock(Base):
    """Tracks manual user edits at the (song, dimension) level so AI never overwrites them."""

    __tablename__ = "song_dimension_locks"

    song_mid: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("songs.song_mid", ondelete="CASCADE"),
        primary_key=True,
    )
    dimension_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("tag_dimensions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    locked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    song: Mapped["Song"] = relationship(back_populates="dimension_locks")


class SmartPlaylist(Base):
    __tablename__ = "smart_playlists"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    match_mode: Mapped[str] = mapped_column(String(8), default="ALL", nullable=False)  # ALL | ANY
    rules_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    auto_include_new: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sync_to_qq: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    keep_original_liked: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    qq_dir_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    qq_tid: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class SyncRun(Base):
    __tablename__ = "sync_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # sync_readonly | enrich | ai_tag | qq_writeback
    status: Mapped[str] = mapped_column(String(24), default="running", nullable=False, index=True)  # running | completed | failed | cancelled
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    stats_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    qq_export_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    qq_run_id: Mapped[str | None] = mapped_column(String(128), nullable=True)


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_secret: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
