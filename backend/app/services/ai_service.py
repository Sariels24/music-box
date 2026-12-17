from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import json
import re
from typing import Any

import httpx
from sqlalchemy import asc, delete, select
from sqlalchemy.orm import Session, joinedload

from app.db.database import SessionLocal
from app.db.models import (
    AppSetting,
    Song,
    SongDimensionLock,
    SongTag,
    SyncRun,
    Tag,
    TagDimension,
    utcnow,
)
from app.utils.dpapi import mask_secret, protect_secret, unprotect_secret


AI_PROVIDER_PRESETS: list[dict[str, str]] = [
    {
        "id": "deepseek",
        "name": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
    },
    {
        "id": "dashscope",
        "name": "通义千问 (DashScope)",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "default_model": "qwen-plus",
    },
    {
        "id": "gemini",
        "name": "Google Gemini (OpenAI 兼容)",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "default_model": "gemini-2.5-flash",
    },
    {
        "id": "openai",
        "name": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
    },
    {
        "id": "ollama",
        "name": "本地 Ollama",
        "base_url": "http://127.0.0.1:11434/v1",
        "default_model": "qwen2.5:7b",
    },
]

_SETTING_KEYS = {
    "provider_preset": "ai.provider_preset",
    "base_url": "ai.base_url",
    "api_key": "ai.api_key",
    "model": "ai.model",
    "batch_size": "ai.batch_size",
    "concurrency": "ai.concurrency",
    "custom_prompt": "ai.custom_prompt",
}


def _get_setting(db: Session, key: str, default: str = "") -> str:
    row = db.get(AppSetting, key)
    return row.value if row is not None else default


def _set_setting(db: Session, key: str, value: str, *, is_secret: bool = False) -> None:
    row = db.get(AppSetting, key)
    if row is None:
        row = AppSetting(key=key, value=value, is_secret=is_secret)
        db.add(row)
    else:
        row.value = value
        row.is_secret = is_secret
        row.updated_at = utcnow()


def load_ai_config(db: Session, *, include_secret: bool = False) -> dict[str, Any]:
    raw_secret = _get_setting(db, _SETTING_KEYS["api_key"], "")
    plaintext_key = ""
    if raw_secret:
        try:
            plaintext_key = unprotect_secret(raw_secret)
        except Exception:
            plaintext_key = ""

    batch_size_str = _get_setting(db, _SETTING_KEYS["batch_size"], "15")
    concurrency_str = _get_setting(db, _SETTING_KEYS["concurrency"], "2")

    cfg: dict[str, Any] = {
        "provider_preset": _get_setting(db, _SETTING_KEYS["provider_preset"], "deepseek"),
        "base_url": _get_setting(db, _SETTING_KEYS["base_url"], "https://api.deepseek.com/v1"),
        "model": _get_setting(db, _SETTING_KEYS["model"], "deepseek-chat"),
        "has_api_key": bool(plaintext_key),
        "api_key_masked": mask_secret(plaintext_key) if plaintext_key else "",
        "batch_size": max(1, min(30, int(batch_size_str) if batch_size_str.isdigit() else 15)),
        "concurrency": max(1, min(5, int(concurrency_str) if concurrency_str.isdigit() else 2)),
        "custom_prompt": _get_setting(db, _SETTING_KEYS["custom_prompt"], ""),
        "presets": AI_PROVIDER_PRESETS,
    }
    if include_secret:
        cfg["api_key"] = plaintext_key
    return cfg


def save_ai_config(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    for field_name in ("provider_preset", "base_url", "model", "custom_prompt"):
        if field_name in payload and payload[field_name] is not None:
            _set_setting(db, _SETTING_KEYS[field_name], str(payload[field_name]).strip())

    if "batch_size" in payload and payload["batch_size"] is not None:
        bs = max(1, min(30, int(payload["batch_size"])))
        _set_setting(db, _SETTING_KEYS["batch_size"], str(bs))

    if "concurrency" in payload and payload["concurrency"] is not None:
        cc = max(1, min(5, int(payload["concurrency"])))
        _set_setting(db, _SETTING_KEYS["concurrency"], str(cc))

    if payload.get("clear_api_key"):
        _set_setting(db, _SETTING_KEYS["api_key"], "", is_secret=True)
    elif payload.get("api_key"):
        raw_key = str(payload["api_key"]).strip()
        if raw_key and "****" not in raw_key:
            encrypted = protect_secret(raw_key)
            _set_setting(db, _SETTING_KEYS["api_key"], encrypted, is_secret=True)

    db.commit()
    return load_ai_config(db, include_secret=False)


def _extract_json_block(text: str) -> Any:
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        # Try finding outermost JSON object/array
        for start_ch, end_ch in (("{", "}"), ("[", "]")):
            s_idx = cleaned.find(start_ch)
            e_idx = cleaned.rfind(end_ch)
            if s_idx != -1 and e_idx > s_idx:
                try:
                    return json.loads(cleaned[s_idx : e_idx + 1])
                except json.JSONDecodeError:
                    continue
        raise


def build_tagging_prompt(
    songs_batch: list[dict[str, Any]],
    taxonomy: list[dict[str, Any]],
    custom_prompt: str = "",
) -> tuple[str, str]:
    dim_lines = []
    for dim in taxonomy:
        mode = "多选(1-3个)" if dim["is_multi_select"] else "单选(1个)"
        tags_str = "、".join(dim["tags"])
        dim_lines.append(f'- {dim["id"]}（{dim["name"]}，{mode}）：[{tags_str}]')

    active_dim_ids = {d["id"] for d in taxonomy}
    has_subjective = bool(active_dim_ids.intersection({"mood", "scene"}))

    example_tags: dict[str, list[str]] = {}
    if "decade" in active_dim_ids:
        example_tags["decade"] = ["00s"]
    if "language" in active_dim_ids:
        example_tags["language"] = ["国语"]
    if "region" in active_dim_ids:
        example_tags["region"] = ["港台"]
    if "genre" in active_dim_ids:
        example_tags["genre"] = ["R&B", "抒情/Ballad"]
    if "tempo" in active_dim_ids:
        example_tags["tempo"] = ["中速"]
    if "version" in active_dim_ids:
        example_tags["version"] = ["原版"]
    if "mood" in active_dim_ids:
        example_tags["mood"] = ["深情/虐恋"]
    if "scene" in active_dim_ids:
        example_tags["scene"] = ["深夜独处"]
    example_json = json.dumps(
        {
            "items": [
                {
                    "song_mid": "...",
                    "tags": example_tags,
                    "confidence": 0.92,
                    "reason": "简短中文分类依据",
                }
            ]
        },
        ensure_ascii=False,
    )

    subjective_rules = (
        "\n- 对于情绪/场景维度：宁缺毋滥（1~2个最鲜明标签），严禁把「伤感」「治愈」「怀旧」当万能默认词，"
        "也不要把所有慢歌机械归为「学习」（学习时很多人喜欢有稳定律动/提神的流行/摇滚/电音/ACG）。"
        if has_subjective
        else ""
    )

    system_prompt = (
        "你是专注客观音乐属性的私人音乐库分类助手。根据歌曲名称、歌手、专辑、发行年份、BPM 与已有元数据，"
        "严格只在下方列出的「已启用维度」内打标签，绝不输出未启用维度。\n"
        "核心打标原则：\n"
        "1. 只能从每个维度的可选标签列表中选择，严禁自造标签。\n"
        "2. 重点做好客观/半客观细分：\n"
        "   - 风格（genre，多选，可给 1~4 个具体标签）：**严禁把 `Pop` 当成每首歌的默认占位符**！只有纯粹主流流行、没有更具体风格时才选 `Pop`。请尽量从「音乐曲风 + 文化/载体属性」两个角度同时打标，例如：\n"
        "     * 许嵩《天龙八部之宿敌》→ `[\"国风/古风\", \"OST/原声\", \"R&B\"]`（不要用 Pop 占坑）\n"
        "     * 《INTERNET OVERDOSE》→ `[\"ACG/二次元\", \"OST/原声\", \"电子\"]`\n"
        "     * 许嵩《玫瑰花的葬礼》→ `[\"抒情/Ballad\", \"R&B\", \"Hip-Hop\"]`\n"
        "     * 张学友《如果这都不算爱》→ `[\"Rock\", \"抒情/Ballad\"]`\n"
        "     * 动画/二次元游戏曲同时标 `ACG/二次元` 与 `OST/原声` 再叠加具体曲风（如 `Rock`/`电子`/`抒情/Ballad`/`轻音乐`）。\n"
        "   - 节奏（tempo，单选）：若提供了 bpm>0，严格参照 BPM（<78 舒缓，78~105 中速，106~135 轻快，>135 强烈）；若 bpm 缺失，按原曲实际编曲速度准确判断。\n"
        "   - 地区（region，单选）：按歌手/乐队真实所属地区精准区分中国大陆、港台、日本、韩国、欧美。\n"
        f"   - 年代/语种/版本：若发行年份或语种已明确，严格遵循客观事实。{subjective_rules}\n"
        "3. 对确实不熟悉的冷门曲目不要硬猜，留空不确定维度并在 confidence 给出 <0.65。\n"
        "4. 只输出合法 JSON，格式示例：\n"
        f"{example_json}\n\n"
        "当前已启用的标签维度：\n" + "\n".join(dim_lines)
    )
    if custom_prompt.strip():
        system_prompt += f"\n\n用户补充偏好：\n{custom_prompt.strip()}"

    user_prompt = json.dumps({"songs": songs_batch}, ensure_ascii=False)
    return system_prompt, user_prompt


async def call_openai_compatible_chat(
    *,
    base_url: str,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    timeout_sec: float = 90.0,
) -> dict[str, Any]:
    url = base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    body: dict[str, Any] = {
        "model": model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    async with httpx.AsyncClient(timeout=timeout_sec) as client:
        resp = await client.post(url, headers=headers, json=body)
        if resp.status_code >= 400:
            snippet = resp.text[:400]
            raise RuntimeError(f"LLM API HTTP {resp.status_code}: {snippet}")
        data = resp.json()

    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("LLM API returned empty choices.")
    content = (choices[0].get("message") or {}).get("content") or ""
    parsed = _extract_json_block(content)
    return {
        "parsed": parsed,
        "usage": data.get("usage") or {},
    }


def apply_ai_result_to_song(
    db: Session,
    song: Song,
    result_item: dict[str, Any],
    tag_lookup: dict[tuple[str, str], Tag],
    dim_info: dict[str, TagDimension],
) -> dict[str, Any]:
    """Persist AI tags for one song while strictly honoring SongDimensionLock."""
    locked_dims = set(
        db.scalars(
            select(SongDimensionLock.dimension_id).where(SongDimensionLock.song_mid == song.song_mid)
        ).all()
    )

    tags_dict = result_item.get("tags") or {}
    confidence_raw = result_item.get("confidence")
    try:
        confidence = max(0.0, min(1.0, float(confidence_raw))) if confidence_raw is not None else 0.8
    except (TypeError, ValueError):
        confidence = 0.8

    reason = str(result_item.get("reason") or "").strip()[:300] or None

    applied_count = 0
    skipped_locked_dims = 0

    for dim_id, raw_vals in tags_dict.items():
        dim = dim_info.get(dim_id)
        if dim is None or not dim.is_ai_managed:
            continue
        if dim_id in locked_dims:
            skipped_locked_dims += 1
            continue

        if isinstance(raw_vals, str):
            val_list = [raw_vals.strip()] if raw_vals.strip() else []
        elif isinstance(raw_vals, list):
            val_list = [str(v).strip() for v in raw_vals if str(v).strip()]
        else:
            continue

        valid_tags: list[Tag] = []
        for name in val_list:
            tag = tag_lookup.get((dim_id, name))
            if tag is not None and tag not in valid_tags:
                valid_tags.append(tag)

        if not valid_tags:
            continue
        if not dim.is_multi_select:
            valid_tags = valid_tags[:1]

        # Keep manual tags always; keep deterministic rule tags on objective dims (decade/language)
        dim_tag_ids = [t.id for (d_id, _), t in tag_lookup.items() if d_id == dim_id]
        protected_sources = ("manual", "rule") if dim_id in ("decade", "language") else ("manual",)
        existing_protected = db.scalars(
            select(SongTag).where(
                SongTag.song_mid == song.song_mid,
                SongTag.tag_id.in_(dim_tag_ids),
                SongTag.source.in_(protected_sources),
            )
        ).all()
        if existing_protected and not dim.is_multi_select:
            continue

        # Clear previous AI (and refinable rule) tags in this unlocked dimension
        clear_sources = ("ai",) if dim_id in ("decade", "language") else ("ai", "rule")
        db.execute(
            delete(SongTag).where(
                SongTag.song_mid == song.song_mid,
                SongTag.tag_id.in_(dim_tag_ids),
                SongTag.source.in_(clear_sources),
            )
        )

        for tag in valid_tags:
            existing = db.get(SongTag, (song.song_mid, tag.id))
            if existing is None:
                db.add(
                    SongTag(
                        song_mid=song.song_mid,
                        tag_id=tag.id,
                        source="ai",
                        confidence=confidence,
                    )
                )
                applied_count += 1

    song.ai_confidence = confidence
    song.ai_reason = reason
    song.ai_tagged_at = utcnow()
    song.ai_status = "needs_review" if confidence < 0.65 else "tagged"

    return {
        "song_mid": song.song_mid,
        "title": song.title,
        "applied_tags": applied_count,
        "skipped_locked_dims": skipped_locked_dims,
        "confidence": confidence,
        "ai_status": song.ai_status,
    }


@dataclass
class AITaggingJobState:
    status: str = "idle"  # idle | running | completed | cancelled | failed
    sync_run_id: int | None = None
    total: int = 0
    processed: int = 0
    succeeded: int = 0
    failed: int = 0
    skipped_locked_dims: int = 0
    current_batch: int = 0
    total_batches: int = 0
    error: str | None = None
    recent_results: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "sync_run_id": self.sync_run_id,
            "total": self.total,
            "processed": self.processed,
            "succeeded": self.succeeded,
            "failed": self.failed,
            "skipped_locked_dims": self.skipped_locked_dims,
            "current_batch": self.current_batch,
            "total_batches": self.total_batches,
            "error": self.error,
            "recent_results": self.recent_results[-20:],
        }


class AITaggingJobManager:
    """Manages one active background AI batch-tagging job with pause/cancel support."""

    def __init__(self) -> None:
        self.state = AITaggingJobState()
        self._task: asyncio.Task[None] | None = None
        self._cancel_requested = False

    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    def request_cancel(self) -> bool:
        if not self.is_running():
            return False
        self._cancel_requested = True
        return True

    def start(
        self,
        *,
        scope: str = "liked_pending",
        song_mids: list[str] | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        if self.is_running():
            raise RuntimeError("已有 AI 分类任务正在运行中，请等待完成或先取消。")

        with SessionLocal() as db:
            cfg = load_ai_config(db, include_secret=True)
            if not cfg["base_url"] or not cfg["model"]:
                raise ValueError("请先在设置中填写大模型 Base URL 和 Model 名称。")
            if not cfg["api_key"] and "127.0.0.1" not in cfg["base_url"] and "localhost" not in cfg["base_url"]:
                raise ValueError("请先在设置中填写 API Key（本地 Ollama 除外）。")

            stmt = select(Song.song_mid)
            if song_mids:
                stmt = stmt.where(Song.song_mid.in_(song_mids))
            elif scope == "liked_pending":
                stmt = stmt.where(Song.is_liked.is_(True), Song.ai_status.in_(("pending", "failed")))
            elif scope == "pending":
                stmt = stmt.where(Song.ai_status.in_(("pending", "failed")))
            elif scope == "needs_review":
                stmt = stmt.where(Song.ai_status == "needs_review")
            elif scope == "failed":
                stmt = stmt.where(Song.ai_status == "failed")
            elif scope == "all_liked":
                stmt = stmt.where(Song.is_liked.is_(True))
            # else scope == "all"

            stmt = stmt.order_by(asc(Song.liked_order).nullslast(), asc(Song.title))
            if limit:
                stmt = stmt.limit(limit)

            target_mids = list(db.scalars(stmt).all())
            if not target_mids:
                self.state = AITaggingJobState(status="completed", total=0)
                return self.state.to_dict()

            run = SyncRun(run_type="ai_tag", status="running", started_at=utcnow())
            db.add(run)
            db.commit()
            run_id = run.id

        batch_size = cfg["batch_size"]
        total_batches = (len(target_mids) + batch_size - 1) // batch_size
        self._cancel_requested = False
        self.state = AITaggingJobState(
            status="running",
            sync_run_id=run_id,
            total=len(target_mids),
            total_batches=total_batches,
        )
        self._task = asyncio.create_task(self._run_job(run_id, target_mids, cfg))
        return self.state.to_dict()

    async def _run_job(self, run_id: int, target_mids: list[str], cfg: dict[str, Any]) -> None:
        batch_size = cfg["batch_size"]
        try:
            with SessionLocal() as db:
                dims = (
                    db.scalars(
                        select(TagDimension)
                        .where(TagDimension.is_ai_managed.is_(True))
                        .options(joinedload(TagDimension.tags))
                        .order_by(asc(TagDimension.sort_order))
                    )
                    .unique()
                    .all()
                )
                taxonomy = [
                    {
                        "id": d.id,
                        "name": d.name,
                        "is_multi_select": d.is_multi_select,
                        "tags": [t.name for t in sorted(d.tags, key=lambda x: (x.sort_order, x.id))],
                    }
                    for d in dims
                    if d.tags
                ]

            for batch_idx, start in enumerate(range(0, len(target_mids), batch_size), start=1):
                if self._cancel_requested:
                    self.state.status = "cancelled"
                    break

                self.state.current_batch = batch_idx
                chunk_mids = target_mids[start : start + batch_size]

                with SessionLocal() as db:
                    songs = (
                        db.scalars(
                            select(Song)
                            .where(Song.song_mid.in_(chunk_mids))
                            .options(joinedload(Song.song_tags).joinedload(SongTag.tag))
                        )
                        .unique()
                        .all()
                    )
                    song_map = {s.song_mid: s for s in songs}
                    songs_payload = []
                    for mid in chunk_mids:
                        s = song_map.get(mid)
                        if s is None:
                            continue
                        existing_tags: dict[str, list[str]] = {}
                        for st in s.song_tags:
                            if st.source in ("rule", "manual"):
                                # Skip QQ Music's overly coarse rule-level 'Pop' hint so the LLM doesn't anchor on Pop
                                if st.source == "rule" and st.tag.dimension_id == "genre" and st.tag.name == "Pop":
                                    continue
                                existing_tags.setdefault(st.tag.dimension_id, []).append(st.tag.name)
                        bpm_val = None
                        try:
                            raw_meta = json.loads(s.raw_metadata_json or "{}")
                            if isinstance(raw_meta, dict) and raw_meta.get("bpm"):
                                bpm_int = int(raw_meta["bpm"])
                                if bpm_int > 0:
                                    bpm_val = bpm_int
                        except Exception:
                            bpm_val = None
                        songs_payload.append(
                            {
                                "song_mid": s.song_mid,
                                "title": s.title,
                                "singer": s.singer_names,
                                "album": s.album_name or "",
                                "release_year": s.release_year,
                                "bpm": bpm_val,
                                "existing_tags": existing_tags,
                            }
                        )

                sys_prompt, user_prompt = build_tagging_prompt(
                    songs_payload, taxonomy, cfg.get("custom_prompt", "")
                )

                try:
                    llm_resp = await call_openai_compatible_chat(
                        base_url=cfg["base_url"],
                        api_key=cfg["api_key"],
                        model=cfg["model"],
                        system_prompt=sys_prompt,
                        user_prompt=user_prompt,
                    )
                    parsed = llm_resp["parsed"]
                    items = parsed.get("items") if isinstance(parsed, dict) else parsed
                    if not isinstance(items, list):
                        raise ValueError("LLM JSON response missing 'items' list.")

                    item_by_mid = {
                        str(it.get("song_mid")): it
                        for it in items
                        if isinstance(it, dict) and it.get("song_mid")
                    }

                    with SessionLocal() as db:
                        all_dims = {d.id: d for d in db.scalars(select(TagDimension)).all()}
                        all_tags = {(t.dimension_id, t.name): t for t in db.scalars(select(Tag)).all()}

                        for mid in chunk_mids:
                            song = db.get(Song, mid)
                            if song is None:
                                continue
                            self.state.processed += 1
                            item = item_by_mid.get(mid)
                            if item is None:
                                song.ai_status = "failed"
                                song.ai_reason = "模型未返回该曲目结果"
                                self.state.failed += 1
                                continue
                            summary = apply_ai_result_to_song(db, song, item, all_tags, all_dims)
                            self.state.succeeded += 1
                            self.state.skipped_locked_dims += summary["skipped_locked_dims"]
                            self.state.recent_results.append(summary)
                        db.commit()

                except Exception as batch_err:
                    with SessionLocal() as db:
                        for mid in chunk_mids:
                            song = db.get(Song, mid)
                            if song is not None:
                                song.ai_status = "failed"
                                song.ai_reason = str(batch_err)[:280]
                            self.state.processed += 1
                            self.state.failed += 1
                        db.commit()
                    self.state.error = str(batch_err)

            if self.state.status == "running":
                self.state.status = "completed"

            with SessionLocal() as db:
                run = db.get(SyncRun, run_id)
                if run is not None:
                    run.status = self.state.status
                    run.finished_at = utcnow()
                    run.error_message = self.state.error
                    run.stats_json = json.dumps(self.state.to_dict(), ensure_ascii=False)
                    db.commit()

        except Exception as exc:
            self.state.status = "failed"
            self.state.error = str(exc)
            with SessionLocal() as db:
                run = db.get(SyncRun, run_id)
                if run is not None:
                    run.status = "failed"
                    run.finished_at = utcnow()
                    run.error_message = str(exc)
                    run.stats_json = json.dumps(self.state.to_dict(), ensure_ascii=False)
                    db.commit()


ai_job_manager = AITaggingJobManager()
