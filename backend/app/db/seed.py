from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Tag, TagDimension


DEFAULT_DIMENSIONS: list[dict] = [
    {
        "id": "decade",
        "name": "年代",
        "is_multi_select": False,
        "is_ai_managed": True,
        "sort_order": 1,
        "tags": ["70s", "80s", "90s", "00s", "10s", "20s"],
    },
    {
        "id": "language",
        "name": "语种",
        "is_multi_select": False,
        "is_ai_managed": True,
        "sort_order": 2,
        "tags": ["国语", "粤语", "英语", "日语", "韩语", "纯音乐"],
    },
    {
        "id": "region",
        "name": "地区",
        "is_multi_select": False,
        "is_ai_managed": True,
        "sort_order": 3,
        "tags": ["中国大陆", "港台", "欧美", "日本", "韩国"],
    },
    {
        "id": "genre",
        "name": "风格",
        "is_multi_select": True,
        "is_ai_managed": True,
        "sort_order": 4,
        "tags": [
            "Pop",
            "R&B",
            "Rock",
            "Hip-Hop",
            "Jazz",
            "民谣",
            "电子",
            "古典",
            "Soul",
            "ACG/二次元",
            "国风/古风",
            "OST/原声",
            "City Pop",
            "轻音乐",
            "独立/Indie",
            "抒情/Ballad",
            "金属/硬核",
        ],
    },
    {
        "id": "mood",
        "name": "情绪",
        "is_multi_select": True,
        "is_ai_managed": False,
        "is_visible": False,
        "sort_order": 5,
        "tags": [
            "开心",
            "伤感",
            "治愈",
            "孤独",
            "浪漫",
            "怀旧",
            "热血",
            "燃/高能",
            "史诗/宏大",
            "青春/元气",
            "温柔/松暖",
            "慵懒/松弛",
            "潇洒/律动",
            "空灵/迷幻",
            "微丧/致郁",
            "深情/虐恋",
            "暗黑/病娇",
        ],
    },
    {
        "id": "scene",
        "name": "场景",
        "is_multi_select": True,
        "is_ai_managed": False,
        "is_visible": False,
        "sort_order": 6,
        "tags": [
            "开车",
            "学习",
            "睡前",
            "运动",
            "散步",
            "旅行",
            "深夜独处",
            "通勤",
            "雨天",
            "打游戏/提神",
            "放空发呆",
            "BGM背景音",
        ],
    },
    {
        "id": "tempo",
        "name": "节奏",
        "is_multi_select": False,
        "is_ai_managed": True,
        "sort_order": 7,
        "tags": ["舒缓", "中速", "轻快", "强烈"],
    },
    {
        "id": "version",
        "name": "版本",
        "is_multi_select": True,
        "is_ai_managed": True,
        "sort_order": 8,
        "tags": ["原版", "Live", "翻唱", "Remix", "伴奏"],
    },
    {
        "id": "custom",
        "name": "私人标签",
        "is_multi_select": True,
        "is_ai_managed": False,
        "sort_order": 9,
        "tags": [],
    },
]


def seed_default_taxonomy(session: Session) -> None:
    """Idempotently seed built-in dimensions and tags without overwriting user edits."""
    for dim_spec in DEFAULT_DIMENSIONS:
        dim = session.get(TagDimension, dim_spec["id"])
        if dim is None:
            dim = TagDimension(
                id=dim_spec["id"],
                name=dim_spec["name"],
                is_multi_select=dim_spec["is_multi_select"],
                is_ai_managed=dim_spec["is_ai_managed"],
                is_visible=dim_spec.get("is_visible", True),
                is_builtin=True,
                sort_order=dim_spec["sort_order"],
            )
            session.add(dim)
            session.flush()

        existing_names = set(
            session.scalars(select(Tag.name).where(Tag.dimension_id == dim.id)).all()
        )
        for idx, tag_name in enumerate(dim_spec["tags"], start=1):
            if tag_name not in existing_names:
                session.add(
                    Tag(
                        dimension_id=dim.id,
                        name=tag_name,
                        is_builtin=True,
                        sort_order=idx,
                    )
                )

    session.commit()
