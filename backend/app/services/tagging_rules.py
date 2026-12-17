from __future__ import annotations

import re

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import Song, SongDimensionLock, SongTag, Tag


# Verified QQ Music numeric language enum (music.pf_song_detail_svr.get_song_detail_yqq)
_QQ_LANGUAGE_CODE_MAP: dict[str, str] = {
    "0": "国语",
    "1": "粤语",
    "2": "韩语",
    "3": "日语",
    "4": "纯音乐",
    "5": "英语",
    "9": "纯音乐",
}

# Verified QQ Music numeric genre enum mapped into MusicBox built-in genre tags
_QQ_GENRE_CODE_MAP: dict[str, str] = {
    "1": "Pop",
    "2": "古典",
    "3": "Jazz",
    "15": "Soul",
    "20": "R&B",
    "21": "Hip-Hop",
    "23": "民谣",
    "33": "Hip-Hop",
    "34": "R&B",
    "36": "Rock",
    "37": "Pop",  # Soundtrack / OST
    "51": "电子",
}

_LANGUAGE_MAP: dict[str, str] = {
    "国语": "国语",
    "华语": "国语",
    "中文": "国语",
    "普通话": "国语",
    "mandarin": "国语",
    "chinese": "国语",
    "粤语": "粤语",
    "cantonese": "粤语",
    "英语": "英语",
    "英文": "英语",
    "english": "英语",
    "日语": "日语",
    "日文": "日语",
    "japanese": "日语",
    "韩语": "韩语",
    "韩文": "韩语",
    "korean": "韩语",
    "纯音乐": "纯音乐",
    "轻音乐": "纯音乐",
    "instrumental": "纯音乐",
}

_GENRE_TEXT_MAP: dict[str, str] = {
    "pop": "Pop",
    "流行": "Pop",
    "r&b": "R&B",
    "rnb": "R&B",
    "rock": "Rock",
    "摇滚": "Rock",
    "hip-hop": "Hip-Hop",
    "hiphop": "Hip-Hop",
    "rap": "Hip-Hop",
    "说唱": "Hip-Hop",
    "jazz": "Jazz",
    "爵士": "Jazz",
    "folk": "民谣",
    "民谣": "民谣",
    "electronic": "电子",
    "edm": "电子",
    "电子": "电子",
    "classical": "古典",
    "古典": "古典",
    "soul": "Soul",
    "灵魂": "Soul",
    "蓝调": "Soul",
}

_VERSION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Live", re.compile(r"\b(live|现场|演唱会|unplugged)\b", re.IGNORECASE)),
    ("Remix", re.compile(r"\b(remix|mix|dj版|电音版|混音)\b", re.IGNORECASE)),
    ("伴奏", re.compile(r"(伴奏|纯伴奏|\binstrumental\b|\bkaraoke\b|off\s*vocal)", re.IGNORECASE)),
    ("翻唱", re.compile(r"(翻唱|\bcover\b)", re.IGNORECASE)),
]

_HIRAGANA_KATAKANA_RE = re.compile(r"[\u3040-\u309F\u30A0-\u30FF]")
_HANGUL_RE = re.compile(r"[\uAC00-\uD7AF\u1100-\u11FF]")


def derive_decade(release_year: int | None) -> str | None:
    if release_year is None or release_year < 1960 or release_year > 2039:
        return None
    if release_year < 1980:
        return "70s"
    if release_year < 1990:
        return "80s"
    if release_year < 2000:
        return "90s"
    if release_year < 2010:
        return "00s"
    if release_year < 2020:
        return "10s"
    return "20s"


def normalize_language(
    raw_language: str | int | None,
    title: str = "",
    singer_names: str = "",
) -> str | None:
    if raw_language is not None:
        cleaned = str(raw_language).strip()
        if cleaned in _QQ_LANGUAGE_CODE_MAP:
            return _QQ_LANGUAGE_CODE_MAP[cleaned]
        lowered = cleaned.lower()
        if lowered in _LANGUAGE_MAP:
            return _LANGUAGE_MAP[lowered]
        for key, mapped in _LANGUAGE_MAP.items():
            if key in lowered:
                return mapped

    # Free script-based fallback when QQ language is absent
    combined = f"{title} {singer_names}"
    if _HIRAGANA_KATAKANA_RE.search(combined):
        return "日语"
    if _HANGUL_RE.search(combined):
        return "韩语"
    return None


def normalize_genre(raw_genre: str | int | None) -> str | None:
    if raw_genre is None:
        return None
    cleaned = str(raw_genre).strip()
    if not cleaned:
        return None
    if cleaned in _QQ_GENRE_CODE_MAP:
        return _QQ_GENRE_CODE_MAP[cleaned]
    lowered = cleaned.lower()
    if lowered in _GENRE_TEXT_MAP:
        return _GENRE_TEXT_MAP[lowered]
    for key, mapped in _GENRE_TEXT_MAP.items():
        if key in lowered:
            return mapped
    return None


# Well-known Hong Kong / Taiwan / Sinophone-overseas Mandarin artists
# (Used by free deterministic region rules when QQ language == 国语; manual edits & AI can always refine)
_HK_TW_ARTISTS: tuple[str, ...] = (
    "周杰伦", "周传雄", "五月天", "邓紫棋", "林俊杰", "孙燕姿", "田馥甄", "王力宏",
    "刘若英", "陈奕迅", "梁静茹", "张学友", "陶喆", "李圣杰", "郭采洁", "草东没有派对",
    "林忆莲", "杨宗纬", "杨丞琳", "蔡依林", "林宥嘉", "苏打绿", "吴青峰", "张惠妹",
    "张信哲", "伍佰", "齐秦", "罗大佑", "李宗盛", "莫文蔚", "谢霆锋", "Beyond",
    "刘德华", "郭富城", "黎明", "陈小春", "容祖儿", "古巨基", "张国荣", "谭咏麟",
    "梅艳芳", "徐佳莹", "韦礼安", "萧敬腾", "潘玮柏", "吴克群", "飞儿乐团", "S.H.E",
    "信乐团", "动力火车", "张韶涵", "蔡健雅", "陈绮贞", "卢广仲", "告五人", "老王乐队",
    "落日飞车", "A-Lin", "黄丽玲", "戴佩妮", "光良", "品冠", "曹格", "王心凌", "范玮琪",
    "张悬", "安溥", "陈势安", "毕书尽", "周兴哲", "李佳薇", "颜人中", "康姆士", "茄子蛋",
    "郑智化", "任贤齐", "周华健", "辛晓琪", "张宇", "游鸿明", "熊天平", "庾澄庆", "陈升",
    "张震岳", "热狗", "顽童", "瘦子", "邓丽君", "蔡琴", "费玉清", "凤飞飞", "陈百强",
    "许冠杰", "黄家驹", "李克勤", "陈慧娴", "陈慧琳", "郑秀文", "杨千嬅", "卫兰", "方大同",
    "薛凯琪", "谢安琪", "侧田", "林峯", "张敬轩", "周柏豪", "林家谦", "姜涛", "王杰",
    "童安格", "赵传", "姜育恒", "苏芮", "林志炫", "优客李林", "小虎队", "吴奇隆", "苏有朋",
    "孟庭苇", "许茹芸", "许美静", "阿杜", "阿桑", "F.I.R", "南拳妈妈", "棉花糖", "鱼丁糸",
    "八三夭", "麋先生", "傻子与白痴", "甜约翰", "美秀集团", "持修", "9m88", "高尔宣",
    "陈零九", "邱锋泽", "五坚情", "魏如萱", "艾怡良", "家家", "白安", "萧煌奇", "萧亚轩",
    "温岚", "郭静", "范晓萱", "张栋梁", "陈冠希", "Twins", "郑中基", "许志安", "苏永康",
    "梁汉文", "郑伊健", "林子祥", "叶倩文", "卢冠廷", "达明一派", "草蜢", "黄凯芹",
    "周慧敏", "黎瑞恩", "关淑怡", "彭羚", "李玟", "顺子", "纪晓君", "乱弹阿翔",
)

_CJK_RE = re.compile(r"[\u4E00-\u9FFF]")


def derive_region_from_language(
    language: str | None,
    singer_names: str = "",
    title: str = "",
) -> str | None:
    if language == "日语":
        return "日本"
    if language == "韩语":
        return "韩国"
    if language == "粤语":
        return "港台"
    if language == "国语":
        singer_text = singer_names or ""
        for artist in _HK_TW_ARTISTS:
            if artist in singer_text:
                return "港台"
        return "中国大陆"
    if language == "英语":
        combined = f"{title} {singer_names}"
        if _HIRAGANA_KATAKANA_RE.search(combined):
            return "日本"
        if _HANGUL_RE.search(combined):
            return "韩国"
        if not _CJK_RE.search(singer_names or ""):
            return "欧美"
    return None


def derive_tempo_from_bpm(bpm: int | None) -> str | None:
    if not bpm or bpm <= 0:
        return None
    if bpm < 78:
        return "舒缓"
    if bpm <= 105:
        return "中速"
    if bpm <= 135:
        return "轻快"
    return "强烈"


def derive_versions(
    title: str,
    subtitle: str | None = None,
    version_flags: list[str] | None = None,
) -> list[str]:
    text = f"{title} {subtitle or ''}"
    found: list[str] = []

    if version_flags:
        for flag in version_flags:
            low = str(flag).lower()
            if "live" in low and "Live" not in found:
                found.append("Live")
            elif "remix" in low and "Remix" not in found:
                found.append("Remix")
            elif ("伴奏" in low or "instrumental" in low or "accompaniment" in low) and "伴奏" not in found:
                found.append("伴奏")
            elif ("cover" in low or "翻唱" in low) and "翻唱" not in found:
                found.append("翻唱")

    for label, pattern in _VERSION_PATTERNS:
        if label not in found and pattern.search(text):
            found.append(label)

    if not found:
        found.append("原版")
    return found


def apply_rule_tags_for_song(
    session: Session,
    song: Song,
    version_flags: list[str] | None = None,
    bpm: int | None = None,
) -> int:
    """Apply free deterministic rule tags (decade, language, region, genre, tempo, version)
    while strictly honoring manual dimension locks."""
    locked_dims = set(
        session.scalars(
            select(SongDimensionLock.dimension_id).where(SongDimensionLock.song_mid == song.song_mid)
        ).all()
    )

    desired: dict[str, list[str]] = {}
    decade = derive_decade(song.release_year)
    if decade:
        desired["decade"] = [decade]

    lang = normalize_language(song.qq_language, song.title, song.singer_names)
    if lang:
        desired["language"] = [lang]
        region = derive_region_from_language(lang, song.singer_names, song.title)
        if region:
            desired["region"] = [region]

    genre = normalize_genre(song.qq_genre)
    if genre:
        desired["genre"] = [genre]

    tempo = derive_tempo_from_bpm(bpm)
    if tempo:
        desired["tempo"] = [tempo]

    versions = derive_versions(song.title, song.subtitle, version_flags)
    if versions:
        desired["version"] = versions

    applied = 0
    for dim_id, tag_names in desired.items():
        if dim_id in locked_dims:
            continue

        dim_tags = session.scalars(select(Tag).where(Tag.dimension_id == dim_id)).all()
        tag_by_name = {t.name: t for t in dim_tags}
        dim_tag_ids = [t.id for t in dim_tags]

        if dim_tag_ids:
            # Remove only previous rule-generated tags in this dimension; keep AI/manual tags intact.
            session.execute(
                delete(SongTag).where(
                    SongTag.song_mid == song.song_mid,
                    SongTag.tag_id.in_(dim_tag_ids),
                    SongTag.source == "rule",
                )
            )

        for name in tag_names:
            tag = tag_by_name.get(name)
            if tag is None:
                continue
            existing = session.get(SongTag, (song.song_mid, tag.id))
            if existing is None:
                session.add(
                    SongTag(
                        song_mid=song.song_mid,
                        tag_id=tag.id,
                        source="rule",
                        confidence=1.0,
                    )
                )
                applied += 1

    return applied
