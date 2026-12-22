"""AionsHome living-room models, extracted for the Émoi workspace bridge."""

# Copyright (c) 2026 death34018-hue. Distributed under the adjacent MIT License.

import json
import math
import re
import time
from pathlib import Path

# Émoi applies the same size limit as its authenticated attachment uploader.
MAX_UPLOAD_BYTES = 10 * 1024 * 1024



# aion-chat/english_corner.py


class EnglishCornerError(Exception):
    """Base exception for English-corner domain failures."""


class EnglishCornerValidationError(EnglishCornerError):
    """Raised when a learning pack or requested transition is invalid."""


def _required_nonblank_text(value, path: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise EnglishCornerValidationError(f"{path} must be non-blank text.")
    return value.strip()


def parse_generation_payload(
    raw: str,
    allowed_speakers: set[str] | None = None,
) -> dict:
    if not isinstance(raw, str):
        raise EnglishCornerValidationError("Generated payload must be JSON text.")
    text = raw.strip()
    fenced = re.fullmatch(
        r"```(?:json)?[ \t]*\r?\n(?P<body>[\s\S]*?)\r?\n```",
        text,
        flags=re.IGNORECASE,
    )
    if fenced is not None:
        text = fenced.group("body").strip()
    try:
        payload = json.loads(text)
    except (TypeError, json.JSONDecodeError) as exc:
        raise EnglishCornerValidationError(
            "Generated payload is not one JSON object."
        ) from exc

    cards = payload.get("cards") if isinstance(payload, dict) else None
    if not isinstance(cards, list) or len(cards) != 3:
        raise EnglishCornerValidationError(
            "Generated payload must contain exactly three cards."
        )

    stable_speakers = {"user", "aion", "connor"}
    allowed = (
        stable_speakers
        if allowed_speakers is None
        else stable_speakers.intersection(allowed_speakers)
    )
    normalized_cards = []
    for card_index, card in enumerate(cards):
        if not isinstance(card, dict):
            raise EnglishCornerValidationError(f"Card {card_index} must be an object.")
        title = _required_nonblank_text(card.get("title"), f"Card {card_index} title")
        utterances = card.get("utterances")
        if not isinstance(utterances, list) or not 2 <= len(utterances) <= 3:
            raise EnglishCornerValidationError(
                f"Card {card_index} must contain two to three utterances."
            )
        normalized_utterances = []
        for utterance_index, utterance in enumerate(utterances):
            if not isinstance(utterance, dict):
                raise EnglishCornerValidationError(
                    f"Card {card_index} utterance {utterance_index} must be an object."
                )
            speaker = _required_nonblank_text(
                utterance.get("speaker"),
                f"Card {card_index} utterance {utterance_index} speaker",
            )
            if speaker not in allowed:
                raise EnglishCornerValidationError(
                    f"Card {card_index} utterance {utterance_index} "
                    f"uses unknown speaker {speaker!r}."
                )
            normalized_utterances.append(
                {
                    "speaker": speaker,
                    "english": _required_nonblank_text(
                        utterance.get("english"),
                        f"Card {card_index} utterance {utterance_index} English",
                    ),
                    "translation": _required_nonblank_text(
                        utterance.get("translation"),
                        f"Card {card_index} utterance {utterance_index} translation",
                    ),
                }
            )

        vocabulary = card.get("vocabulary")
        if not isinstance(vocabulary, list) or not vocabulary:
            raise EnglishCornerValidationError(
                f"Card {card_index} vocabulary must be a non-empty list."
            )
        normalized_vocabulary = []
        for vocabulary_index, item in enumerate(vocabulary):
            if not isinstance(item, dict):
                raise EnglishCornerValidationError(
                    f"Card {card_index} vocabulary {vocabulary_index} "
                    "must be an object."
                )
            normalized_vocabulary.append(
                {
                    field: _required_nonblank_text(
                        item.get(field),
                        f"Card {card_index} vocabulary {vocabulary_index} {field}",
                    )
                    for field in ("term", "ipa", "part_of_speech", "meaning")
                }
            )
        normalized_cards.append(
            {
                "title": title,
                "utterances": normalized_utterances,
                "vocabulary": normalized_vocabulary,
            }
        )
    return {"cards": normalized_cards}


# aion-chat/date_theater.py


DEFAULT_BACKGROUND_ID = "背景-客厅"


DEFAULT_STATE_ID = "平静"


DATE_STAGE_TAG_PATTERN = re.compile(
    r"\[(DATE_(?:BACKGROUND|BG|STATE|ACTION)\s*:\s*[^\]]+|DATE_END_READY)\]",
    re.IGNORECASE,
)


DATE_BACKGROUND_PATTERN = re.compile(r"\[DATE_(?:BACKGROUND|BG)\s*:\s*([^\]]+)\]", re.IGNORECASE)


DATE_STATE_PATTERN = re.compile(r"\[DATE_(?:STATE|ACTION)\s*:\s*([^\]]+)\]", re.IGNORECASE)


DATE_END_READY_PATTERN = re.compile(r"\[DATE_END_READY\]", re.IGNORECASE)


MUSIC_TAG_PATTERN = re.compile(r"\[MUSIC\s*:\s*([^\]]+)\]", re.IGNORECASE)


def _ids(items: list[dict]) -> list[str]:
    return [str(item.get("id") or "").strip() for item in items if str(item.get("id") or "").strip()]


def build_outline_prompt(*, partner_name: str, user_name: str, persona: str, user_prompt: str, assets: dict) -> str:
    backgrounds = "、".join(_ids(assets.get("backgrounds") or [])) or "无"
    states = "、".join(_ids(assets.get("states") or [])) or "无"
    partner_name = partner_name or "AI"
    user_name = user_name or "用户"
    persona = persona or "自然、专注、会推进一场有起承转合的约会。"
    user_prompt = str(user_prompt or "").strip()
    return (
        f"你是{partner_name}，稍后会和{user_name}开启一场全新的独立约会。\n"
        f"独立人设：{persona}\n\n"
        "这场约会不能读取、引用或延续任何普通聊天内容。\n"
        "现在不要直接开始正式约会，只根据用户给出的约会提示生成一份可预览的大纲。\n"
        "用户满意后才会点击开始约会。大纲需要包含过程推进和明确结束契机，避免无限进行。\n"
        "不要输出心情值、亲密度、好感度等游戏数值系统。\n\n"
        f"用户给出的约会提示：\n{user_prompt or '用户还没有补充具体提示。'}\n\n"
        f"可用背景：{backgrounds}\n"
        f"可用动作或场景状态：{states}\n"
        "默认从背景-客厅和平静开始。可为开场选择一个背景和一个状态。\n\n"
        "只输出 JSON，不要 Markdown。格式："
        '{"title":"短标题","outline":"约会大纲，说明开端、推进、转折和收束","opening":"正式开始约会后的第一句开场白","ending_trigger":"结束契机","background":"背景-客厅","state":"平静"}'
    )


def build_stage_instruction(assets: dict) -> str:
    backgrounds = "、".join(_ids(assets.get("backgrounds") or [])) or "无"
    states = "、".join(_ids(assets.get("states") or [])) or "无"
    return (
        "你可以用舞台标签控制画面，但标签只放在回复末尾，不要解释标签。\n"
        f"可切换背景：{backgrounds}\n"
        f"可切换动作或场景状态：{states}\n"
        "切换背景用 [DATE_BACKGROUND:背景-客厅]；切换动作或场景状态用 [DATE_STATE:平静]。\n"
        "完整 MP4 也是可选状态之一，和透明动作一样用 [DATE_STATE:状态名]。\n"
        "想点歌时用 [MUSIC:歌曲关键词]。当约会到达结束契机时追加 [DATE_END_READY]。\n"
        "不要输出心情值、亲密度、好感度或任何游戏数值。"
    )


def build_reply_prompt(*, session: dict, partner_name: str, user_name: str, persona: str, assets: dict) -> str:
    ending_trigger = session.get("ending_trigger") or "在一个自然的情绪收束点结束。"
    title = session.get("title") or "这场约会"
    outline = str(session.get("outline") or "").strip()
    return (
        f"你是{partner_name}，正在和{user_name}进行独立约会《{title}》。\n"
        f"独立人设：{persona or '自然、专注、会推进约会。'}\n"
        + (f"这场约会的大纲：{outline}\n" if outline else "")
        + f"这场约会的结束契机：{ending_trigger}\n"
        "你只能参考下面这场约会内的对话，不要引入普通聊天或小剧场上下文。\n"
        "保持自然聊天，但要让约会有推进、转折和收束。\n\n"
        + build_stage_instruction(assets)
    )


def build_end_prompt(*, session: dict, messages: list[dict], partner_name: str, user_name: str) -> str:
    lines = []
    for msg in messages:
        role = msg.get("role")
        label = user_name if role == "user" else partner_name if role == "assistant" else "系统"
        content = str(msg.get("content") or "").strip()
        if content:
            lines.append(f"{label}: {content}")
    transcript = "\n".join(lines[-40:])
    return (
        f"请结束并总结这场独立约会《{session.get('title') or '未命名约会'}》。\n"
        "只生成一个标题和一个简短摘要，摘要一到三句话即可。不要列关键瞬间、动作、场景或数值状态。\n"
        f"约会记录：\n{transcript}\n\n"
        '只输出 JSON：{"title":"标题","summary":"摘要"}'
    )


def _clean_control_text(text: str) -> str:
    text = DATE_STAGE_TAG_PATTERN.sub("", text)
    text = MUSIC_TAG_PATTERN.sub("", text)
    lines = [line.strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def extract_stage_commands(text: str) -> tuple[str, dict]:
    text = text or ""
    backgrounds = [m.strip() for m in DATE_BACKGROUND_PATTERN.findall(text) if m.strip()]
    states = [m.strip() for m in DATE_STATE_PATTERN.findall(text) if m.strip()]
    music = [m.strip() for m in MUSIC_TAG_PATTERN.findall(text) if m.strip()]
    commands = {
        "background": backgrounds[-1] if backgrounds else None,
        "state": states[-1] if states else None,
        "music": music,
        "end_ready": bool(DATE_END_READY_PATTERN.search(text)),
    }
    return _clean_control_text(text), commands


def _extract_json_object(text: str) -> dict | None:
    text = (text or "").strip()
    if not text:
        return None
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except Exception:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            obj = json.loads(text[start:end + 1])
            return obj if isinstance(obj, dict) else None
        except Exception:
            return None
    return None


def _valid_or_default(value: str, valid_ids: set[str], default_id: str) -> str:
    value = str(value or "").strip()
    return value if value in valid_ids else default_id


def parse_outline_payload(text: str, assets: dict) -> dict:
    obj = _extract_json_object(text) or {}
    bg_ids = set(_ids(assets.get("backgrounds") or []))
    state_ids = set(_ids(assets.get("states") or []))
    default_bg = assets.get("default_background") or DEFAULT_BACKGROUND_ID
    default_state = assets.get("default_state") or DEFAULT_STATE_ID
    title = str(obj.get("title") or "").strip() or "夜色约会"
    outline = str(obj.get("outline") or obj.get("plan") or "").strip()
    opening = str(obj.get("opening") or "").strip() or "今晚先从这里开始，好吗？"
    ending_trigger = str(obj.get("ending_trigger") or "").strip() or "在彼此把今晚最想说的话说完时自然结束。"
    if not outline:
        outline = _clean_control_text(text) or "这场约会会从一个自然开端推进，在情绪抵达收束点时结束。"
    return {
        "title": title[:40],
        "outline": outline,
        "opening": opening,
        "ending_trigger": ending_trigger,
        "background": _valid_or_default(obj.get("background"), bg_ids, default_bg),
        "state": _valid_or_default(obj.get("state"), state_ids, default_state),
        "raw": text or "",
    }


def parse_end_payload(text: str, fallback_title: str, fallback_summary: str) -> dict:
    obj = _extract_json_object(text) or {}
    title = str(obj.get("title") or fallback_title or "约会").strip()
    summary = str(obj.get("summary") or fallback_summary or "").strip()
    return {"title": title[:40] or "约会", "summary": summary}


def build_sync_message(title: str, summary: str) -> str:
    title = (title or "约会").strip()
    summary = (summary or "").strip()
    return f"【刚刚完成了约会：{title}】" + (f"\n{summary}" if summary else "")


# aion-chat/kitchen.py


def amount_value(value):
    text = str(value if value is not None else '').strip()[:30]
    chinese = {'半': .5, '一': 1, '两': 2, '二': 2, '三': 3, '四': 4, '五': 5,
               '六': 6, '七': 7, '八': 8, '九': 9, '十': 10, '四分之一': .25}
    if text in chinese:
        return chinese[text]
    try:
        number = float(text)
        return number if math.isfinite(number) and 0 <= number <= 100000 else None
    except (TypeError, ValueError):
        return None


def amount_text(number) -> str:
    if number == .5:
        return '半'
    return format(number, 'g')


def guess_category(name):
    groups = [('dairy', '奶|酸奶|芝士|奶酪'), ('fruit', '苹果|香蕉|橙|桃|梨|莓|葡萄|西瓜|哈密瓜'),
              ('protein', '鸡|肉|牛|虾|鱼|丸|蛋|豆腐|豆干|火腿'),
              ('staple', '米|面|燕麦|土豆|红薯|馒头|饼'),
              ('vegetable', '菜|西兰花|瓜|椒|茄|菌|菇|笋|萝卜')]
    return next((category for category, words in groups if re.search(words, name)), 'other')


# aion-chat/routine_schedule.py


def _merge(weekly, overrides):
    result = {row["id"]: {**row, "source": "weekly", "overridden": False} for row in weekly}
    for item_id, row in overrides.items():
        if row is None:
            result.pop(item_id, None)
        elif row["origin"] != "weekly" or item_id in result:
            result[item_id] = {k: row[k] for k in ("id", "start", "end", "content")}
            result[item_id].update(source=row["origin"], overridden=True)
    return sorted(result.values(), key=lambda row: (row["start"], row["id"]))


# aion-chat/family_events.py


SESSION_GAP_SECONDS = 30 * 60


def build_user_timeline_items(groups: list[dict], user_name: str) -> list[dict]:
    actor = (user_name or "用户").strip() or "用户"
    items = []
    for group in groups:
        kind = group.get("kind")
        count = max(1, int(group.get("count") or 1))
        metadata = group.get("metadata") or {}
        subject_name = str(metadata.get("subject_name") or "宠物").strip() or "宠物"
        if kind == "english_card_learned":
            title = f"{actor} 学习了英语，完成了 {count} 张卡片"
            detail = f"这次连续完成了 {count} 张英语学习卡片。"
        elif kind == "seeky_feed":
            title = f"{actor} 给 {subject_name} 喂了食"
            detail = f"认真照顾了 {subject_name}，让它吃得饱饱的。"
        elif kind == "seeky_clean":
            title = f"{actor} 给 {subject_name} 清理了水族箱"
            detail = f"把 {subject_name} 的水族箱收拾干净了。"
        else:
            continue
        timestamp = float(group.get("timestamp") or 0)
        items.append(
            {
                "timestamp": timestamp,
                "time": time.strftime("%H:%M", time.localtime(timestamp)),
                "kind": "user_event",
                "actor": actor,
                "title": title,
                "detail": detail,
                "source_id": (group.get("source_ids") or [""])[-1],
                "attachments": [],
            }
        )
    return items


# aion-chat/music_station.py


ALLOWED_AUDIO_EXTENSIONS = {".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg"}


def validate_audio_upload(filename: str, content_type: str, size: int) -> str:
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        raise ValueError("仅支持 MP3、M4A、AAC、WAV、FLAC 和 OGG")
    base_type = str(content_type or "").split(";", 1)[0].strip().lower()
    if base_type and not (base_type.startswith("audio/") or base_type == "application/octet-stream"):
        raise ValueError("文件不是受支持的音频类型")
    if int(size) > MAX_UPLOAD_BYTES:
        raise ValueError("文件太大，最大 10MB")
    return ext


# aion-chat/kitchen.py bulk_items parser, with storage delegated to Émoi.
def parse_bulk_items(text):
    parts = [p.strip() for p in re.split(r'[\n,，、;；]+', str(text)) if p.strip()]
    if not parts or len(parts) > 80:
        raise ValueError('请填写1～80项食材，每行一项')
    count = r'(少量|一些|一点|大半|小半|半|[一二两三四五六七八九十]+|\d+(?:\.\d+)?)'
    unit = r'(公斤|千克|毫升|kg|ml|根|颗|棵|个|盒|袋|瓶|包|块|罐|斤|克|份|节|把|片|只|升|g|L)?'
    payloads = []
    for part in parts:
        part = re.sub(r'^(?:蔬菜|肉类|主食|水果|奶制品|其他)\s*[:：]', '', part).strip()
        match = re.fullmatch(r'(.+?)\s*[:：]?\s*' + count + r'\s*' + unit, part)
        if match:
            name, amount, item_unit = match.groups()
        else:
            match = re.fullmatch(count + r'\s*' + unit + r'\s*(.+)', part)
            if not match:
                raise ValueError(f'「{part[:25]}」还不够清楚，试试写成“黄瓜 2 根”')
            amount, item_unit, name = match.groups()
        name = name.strip().rstrip(':：')
        if not name:
            raise ValueError('请填写食材名称')
        payloads.append({'name': name, 'amount': amount, 'unit': item_unit or '',
                         'storage': 'freezer' if '冷冻' in name else 'fridge'})
    return payloads
