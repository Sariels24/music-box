from __future__ import annotations

import json
from typing import Any

from sqlalchemy import and_, asc, desc, exists, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.db.models import QQPlaylistSong, Song, SongTag, Tag


def _build_rule_condition(rule: dict[str, Any]):
    field = str(rule.get("field") or "").strip()
    op = str(rule.get("op") or "").strip()
    value = rule.get("value")

    if not field or not op:
        return None

    # Dimension tag filters: field == "tag:<dimension_id>"
    if field.startswith("tag:"):
        dim_id = field[4:].strip()
        if not dim_id:
            return None
        names = (
            [str(v).strip() for v in value if str(v).strip()]
            if isinstance(value, list)
            else ([str(value).strip()] if value is not None and str(value).strip() else [])
        )
        if not names:
            return None

        if op == "in":
            return exists().where(
                SongTag.song_mid == Song.song_mid,
                SongTag.tag_id == Tag.id,
                Tag.dimension_id == dim_id,
                Tag.name.in_(names),
            )
        if op == "all_in":
            return and_(
                *[
                    exists().where(
                        SongTag.song_mid == Song.song_mid,
                        SongTag.tag_id == Tag.id,
                        Tag.dimension_id == dim_id,
                        Tag.name == name,
                    )
                    for name in names
                ]
            )
        if op == "not_in":
            return ~exists().where(
                SongTag.song_mid == Song.song_mid,
                SongTag.tag_id == Tag.id,
                Tag.dimension_id == dim_id,
                Tag.name.in_(names),
            )
        return None

    if field == "year":
        if op == "between" and isinstance(value, list) and len(value) == 2:
            conds = []
            if value[0] is not None and str(value[0]).strip() != "":
                conds.append(Song.release_year >= int(value[0]))
            if value[1] is not None and str(value[1]).strip() != "":
                conds.append(Song.release_year <= int(value[1]))
            return and_(*conds) if conds else None
        if op == "gte" and value is not None and str(value).strip() != "":
            return Song.release_year >= int(value)
        if op == "lte" and value is not None and str(value).strip() != "":
            return Song.release_year <= int(value)
        return None

    if field in ("singer", "title", "album"):
        col = {
            "singer": Song.singer_names,
            "title": Song.title,
            "album": Song.album_name,
        }[field]
        text = str(value or "").strip()
        if not text:
            return None
        if op == "contains":
            return col.ilike(f"%{text}%")
        if op == "not_contains":
            return or_(col.is_(None), ~col.ilike(f"%{text}%"))
        return None

    if field == "rating":
        if value is None or str(value).strip() == "":
            return None
        num = int(value)
        if op == "gte":
            return Song.rating >= num
        if op == "lte":
            return Song.rating <= num
        if op == "eq":
            return Song.rating == num
        return None

    if field == "is_liked":
        flag = bool(value) if not isinstance(value, str) else value.lower() in ("true", "1", "yes")
        return Song.is_liked.is_(flag)

    if field == "playlist":
        dir_ids = (
            [str(v).strip() for v in value if str(v).strip()]
            if isinstance(value, list)
            else ([str(value).strip()] if value is not None and str(value).strip() else [])
        )
        if not dir_ids:
            return None
        in_conds = []
        for d in dir_ids:
            if d == "201":
                in_conds.append(Song.is_liked.is_(True))
            else:
                in_conds.append(
                    exists().where(
                        QQPlaylistSong.song_mid == Song.song_mid,
                        QQPlaylistSong.dir_id == d,
                    )
                )
        combined = or_(*in_conds)
        return ~combined if op == "not_in" else combined

    if field == "duration_sec":
        if op == "between" and isinstance(value, list) and len(value) == 2:
            conds = []
            if value[0] is not None and str(value[0]).strip() != "":
                conds.append(Song.duration_sec >= int(value[0]))
            if value[1] is not None and str(value[1]).strip() != "":
                conds.append(Song.duration_sec <= int(value[1]))
            return and_(*conds) if conds else None
        if op == "gte" and value is not None:
            return Song.duration_sec >= int(value)
        if op == "lte" and value is not None:
            return Song.duration_sec <= int(value)

    return None


def build_smart_playlist_query(rules: list[dict[str, Any]], match_mode: str = "ALL"):
    stmt = select(Song)
    conds = []
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        cond = _build_rule_condition(rule)
        if cond is not None:
            conds.append(cond)

    if conds:
        if match_mode.upper() == "ANY":
            stmt = stmt.where(or_(*conds))
        else:
            stmt = stmt.where(and_(*conds))
    return stmt


def evaluate_smart_playlist(
    db: Session,
    rules: list[dict[str, Any]],
    match_mode: str = "ALL",
    *,
    limit: int | None = None,
    offset: int = 0,
    with_relations: bool = True,
) -> tuple[int, list[Song]]:
    base_stmt = build_smart_playlist_query(rules, match_mode)
    total = db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0

    stmt = base_stmt.order_by(
        Song.is_liked.desc(),
        asc(Song.liked_order).nullslast(),
        desc(Song.release_year).nullslast(),
        asc(Song.title),
    )
    if with_relations:
        stmt = stmt.options(
            joinedload(Song.song_tags).joinedload(SongTag.tag),
            joinedload(Song.dimension_locks),
        )
    if offset:
        stmt = stmt.offset(offset)
    if limit is not None:
        stmt = stmt.limit(limit)

    songs = list(db.scalars(stmt).unique().all())
    return total, songs


def parse_rules_json(rules_json: str | None) -> list[dict[str, Any]]:
    try:
        parsed = json.loads(rules_json or "[]")
        return parsed if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []
