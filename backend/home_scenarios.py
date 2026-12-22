"""AionsHome scenarios adapted to a contact and a Tidal Echo workspace."""
import json
import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

try:
    from .home_kitchen import MEALS
    from .vendor.aionshome import living_models as models
except ImportError:
    from home_kitchen import MEALS
    from vendor.aionshome import living_models as models


KINDS = {"ingredient", "meal_plan", "english_pack", "date_scene", "routine", "theater_card"}
DATE_ASSETS = {
    "backgrounds": [{"id": name} for name in ("背景-客厅", "背景-雨窗", "背景-花园", "背景-夜色")],
    "states": [{"id": name} for name in ("平静", "交谈", "微笑", "道别")],
    "default_background": models.DEFAULT_BACKGROUND_ID,
    "default_state": models.DEFAULT_STATE_ID,
}
DATE_BACKGROUNDS = {item["id"] for item in DATE_ASSETS["backgrounds"]}
DATE_STATES = {item["id"] for item in DATE_ASSETS["states"]}
DATE_MESSAGE_LIMIT = 25
APPROXIMATE_QUANTITIES = {"少量", "一些", "一点", "大半", "小半"}


def _text(value, limit, *, required=True):
    if not isinstance(value, str) or len(value) > limit or required and not value.strip():
        raise ValueError(f"请填写 {limit} 字以内的内容" if required else f"内容不能超过 {limit} 字")
    return value.strip()


def _format(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _date_content(content):
    value = json.loads(content)
    if not isinstance(value, dict) or not isinstance(value.get("turns"), list):
        raise ValueError("约会记录格式不正确")
    fields = {"prompt": 1200, "outline": 1600, "opening": 600, "ending_trigger": 400, "summary": 500}
    output = {key: _text(value.get(key, ""), length, required=False) for key, length in fields.items()}
    output["turns"] = []
    for index, turn in enumerate(value["turns"]):
        expected = "assistant" if index % 2 == 0 else "user"
        if not isinstance(turn, dict) or turn.get("role") != expected or index >= DATE_MESSAGE_LIMIT:
            raise ValueError("约会对话顺序或长度不正确")
        output["turns"].append({"role": expected, "content": _text(turn.get("content"), 600)})
    if output["turns"] and len(output["turns"]) % 2 != 1:
        raise ValueError("约会记录需要完整保存双方的这一轮")
    return output


def _routine(data):
    target, weekday = data.get("date", ""), data.get("weekday")
    parent = _text(data.get("rule_id", ""), 64, required=False)
    start, end = data.get("start", ""), data.get("end", "")
    skipped = data.get("skipped") is True
    if not isinstance(target, str) or bool(target) == (weekday is not None) or (
        weekday is not None and (type(weekday) is not int or not 0 <= weekday <= 6)
    ):
        raise ValueError("请选择每周星期或某个日期")
    if parent and not target or skipped and not parent:
        raise ValueError("临时调整需要对应一条周例行")
    if not all(isinstance(value, str) and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value) for value in (start, end)) or start >= end:
        raise ValueError("请选择当天的起止时间，结束须晚于开始")
    return {"date": target, "weekday": weekday, "rule_id": parent, "start": start, "end": end, "skipped": skipped}


def normalize(kind, content, data):
    if kind == "ingredient":
        amount = _text(data.get("amount"), 24)
        number = models.amount_value(amount)
        if number is None and amount not in APPROXIMATE_QUANTITIES:
            raise ValueError("数量可填写数字、半或少量")
        storage = data.get("storage", "fridge")
        if storage not in ("fridge", "freezer", "pantry"):
            raise ValueError("请选择冷藏、冷冻或常温")
        return content, {"amount": models.amount_text(number) if number is not None else amount,
                         "unit": _text(data.get("unit", ""), 12, required=False), "storage": storage}
    if kind == "routine":
        return content, _routine(data)
    if kind == "theater_card":
        return _text(content, 3000), {"player_role": _text(data.get("player_role", ""), 80, required=False)}
    contact_id = _text(data.get("contact_id"), 64)
    if kind == "meal_plan":
        options = {"contact_id": contact_id}
        if "day" in data or "slot" in data:
            if not isinstance(data.get("day"), str) or data.get("slot") not in tuple(MEALS):
                raise ValueError("请选择日期与餐次")
            options.update(day=date.fromisoformat(data["day"]).isoformat(), slot=data["slot"])
        return _text(content, 6000), options
    if kind == "english_pack":
        try:
            cards = models.parse_generation_payload(content, {"user", "aion"})
        except models.EnglishCornerValidationError as exc:
            raise ValueError("模型未返回完整的三张双语卡，请重试") from exc
        for card in cards["cards"]:
            if len(card["title"]) > 100 or len(card["vocabulary"]) > 8 or any(
                len(text) > 360 for entry in card["utterances"] + card["vocabulary"] for text in entry.values()
            ):
                raise ValueError("模型返回的英语卡片太长，请重新生成")
        learned = data.get("learned", {})
        if not isinstance(learned, dict) or any(key not in ("0", "1", "2") for key in learned):
            raise ValueError("学习进度格式不正确")
        timeline = {}
        for key, value in learned.items():
            stamp = datetime.fromisoformat(_text(value, 38))
            if not stamp.tzinfo or not 1970 <= stamp.year <= 2100:
                raise ValueError("学习时间格式不正确")
            timeline[key] = stamp.isoformat()
        return _format(cards), {"contact_id": contact_id, "learned": timeline}
    if kind == "date_scene":
        stage, background, state = data.get("stage"), data.get("background"), data.get("state")
        if stage not in ("outline", "active", "finished") or background not in DATE_BACKGROUNDS or state not in DATE_STATES:
            raise ValueError("约会舞台状态不正确")
        story = _date_content(content)
        if not all(story[key] for key in ("outline", "opening", "ending_trigger")):
            raise ValueError("约会大纲、开场及结束契机不能留空")
        if (stage == "outline") == bool(story["turns"]) or (stage == "finished") != bool(story["summary"]):
            raise ValueError("约会的对话或小结与当前阶段不一致")
        music = _text(data.get("music", ""), 80, required=False)
        result = {"contact_id": contact_id, "stage": stage, "background": background,
                  "state": state, "end_ready": data.get("end_ready") is True, "music": music}
        if data.get("music_track"):
            result["music_track"] = _text(data["music_track"], 96)
        if "theater" in data:
            result["theater"] = theater_snapshot(data["theater"])
        return _format(story), result
    raise ValueError("无效的生活页类型")


def completed_scenes(db, since):
    rows = db.execute("""
        SELECT id,title,json_extract(data,'$.theater') IS NOT NULL AS theater,
               coalesce(json_extract(data,'$.completed_at'),updated_at) AS completed
        FROM emoi_workspace WHERE kind='date_scene' AND scope='shared' AND deleted=0
          AND json_extract(data,'$.stage')='finished'
          AND coalesce(json_extract(data,'$.completed_at'),updated_at)>=?
    """, (since,))
    return [{"kind": "theater_complete" if row["theater"] else "date_complete", "source_id": row["id"],
             "timestamp": datetime.fromisoformat(row["completed"]).timestamp(),
             "title": ("完成小剧场 · " if row["theater"] else "完成约会 · ") + row["title"],
             "detail": "", "attachments": []} for row in rows]


def project_routine(rows, day):
    weekly, overrides = [], {}
    for row in rows:
        data = row["data"]
        item = {"id": row["id"], "start": data["start"], "end": data["end"], "content": row["title"]}
        if data["weekday"] == day.weekday():
            weekly.append(item)
        if data["date"] == day.isoformat():
            parent = data["rule_id"]
            overrides.setdefault(parent or row["id"], None if data["skipped"] else {
                **item, "origin": "weekly" if parent else "date",
            })
    return models._merge(weekly, overrides)


def family_milestones(packs, zone_name, since=None, until=None):
    zone = ZoneInfo(zone_name)
    floor = (since or datetime.now(timezone.utc) - timedelta(days=30)).timestamp()
    ceiling = until.timestamp() if until else float("inf")
    events = []
    for pack in packs:
        for index, stamp in pack["data"].get("learned", {}).items():
            timestamp = datetime.fromisoformat(stamp).timestamp()
            if floor <= timestamp < ceiling:
                events.append((timestamp, f"{pack['id']}:{index}"))
    groups = []
    for stamp, source in sorted(events):
        if not groups or stamp - groups[-1]["timestamp"] > models.SESSION_GAP_SECONDS:
            groups.append({"kind": "english_card_learned", "timestamp": stamp, "source_ids": [], "count": 0})
        group = groups[-1]
        group["timestamp"] = stamp
        group["source_ids"].append(source)
        group["count"] += 1
    items = models.build_user_timeline_items(list(reversed(groups[-50:])), "我")
    for item in items:
        item["time"] = datetime.fromtimestamp(item["timestamp"], zone).isoformat()
    return items


def english_messages(person, topic, history):
    return [
        {"role": "system", "content": (
            f"你是 {person['name']}。根据主题创作三张中英双语日常口语学习卡，语句自然有趣，难度适中。"
            "只返回 JSON：{\"cards\":[{\"title\":\"小标题\",\"utterances\":[{\"speaker\":\"user 或 aion\","
            "\"english\":\"英文\",\"translation\":\"中译\"}],\"vocabulary\":[{\"term\":\"词\",\"ipa\":\"音标\","
            "\"part_of_speech\":\"词性\",\"meaning\":\"中文释义\"}]}]}。"
            "每张恰好 2 或 3 句对话，至少 1 个、最多 8 个词汇。aion 代表当前联系人。"
        ) + "\n角色资料：" + person["persona"]},
        {"role": "user", "content": "练习主题：" + topic + ("\n以下是获准参考的近期原会话片段：\n" + history if history else "")},
    ]


def meal_messages(person, notes, stock, slot=None):
    inventory = [{"食材": item["title"], "数量": item["data"]["amount"], "单位": item["data"]["unit"],
                  "类别": models.guess_category(item["title"])} for item in stock]
    return [
        {"role": "system", "content": f"你是 {person['name']}。根据厨房库存设计一道{MEALS.get(slot, '家常餐')}，写明用量、预计时间和步骤。"
         "以库存食材为主；缺的食材明确标出。第一行只写菜名，随后输出可读的简短中文菜谱。"},
        {"role": "user", "content": "偏好：" + notes + "\n现有库存：" + _format(inventory)},
    ]


def theater_snapshot(value):
    if not isinstance(value, dict):
        raise ValueError("角色卡格式不正确")
    return {"id": _text(value.get("id"), 64), "name": _text(value.get("name"), 160),
            "persona": _text(value.get("persona"), 3000),
            "player_role": _text(value.get("player_role", ""), 80, required=False)}


def date_messages(person, operation, prompt, row, theater=None):
    role = row["data"].get("theater") if row else theater
    who = {"partner_name": role["name"] if role else person["name"],
           "user_name": role["player_role"] or "我" if role else "我"}
    context = {**who, "persona": role["persona"] if role else person["persona"], "assets": DATE_ASSETS}
    if role:
        return theater_messages(operation, prompt, row, context)
    if operation == "outline":
        return [{"role": "system", "content": models.build_outline_prompt(user_prompt=prompt, **context)},
                {"role": "user", "content": "请生成约会大纲。"}]
    story = json.loads(row["content"])
    session = {**story, "title": row["title"]}
    if operation == "finish":
        return [{"role": "user", "content": models.build_end_prompt(session=session, messages=story["turns"], **who)}]
    return [{"role": "system", "content": models.build_reply_prompt(session=session, **context)},
            *story["turns"], {"role": "user", "content": prompt}]


def theater_messages(operation, prompt, row, context):
    system = (
        f'这是一个独立的原创小剧场。你出演「{context["partner_name"]}」，用户出演「{context["user_name"]}」。'
        "遵循角色卡和本场已经发生的剧情。让用户自己决定她的台词和行动。"
        f'角色卡：{context["persona"]}。'
    )
    if operation == "outline":
        system += (
            '输出 JSON，含 title（剧名）、outline（大纲）、opening（角色开场）、ending_trigger（收场契机）、'
            'background（背景-客厅、背景-雨窗、背景-花园、背景-夜色之一）及 state（平静、交谈、微笑、道别之一）。'
        )
        return [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    story = json.loads(row["content"])
    system += " 本场大纲：" + story["outline"]
    if operation == "finish":
        system += ' 根据本场剧情收尾并输出 JSON，字段 title 和 summary。'
        prompt = "请写出本场小结。"
    else:
        system += " 直接输出本轮剧情和角色台词，600 字以内。"
    return [{"role": "system", "content": system}, *story["turns"], {"role": "user", "content": prompt}]


def date_result(contact_id, operation, prompt, row, answer, theater=None):
    data = {**row["data"]} if row else {"contact_id": contact_id}
    if theater:
        data["theater"] = theater
    title = row["title"] if row else ""
    story = json.loads(row["content"]) if row else {}
    if operation == "outline":
        raw = models._extract_json_object(answer)
        if not raw or not all(isinstance(raw.get(key), str) and raw[key].strip() for key in ("title", "outline", "opening", "ending_trigger")):
            raise ValueError("模型没有返回完整的约会大纲，请重试")
        outline = models.parse_outline_payload(answer, DATE_ASSETS)
        title = outline["title"]
        story = {"prompt": prompt, "outline": outline["outline"][:1600], "opening": outline["opening"][:600],
                 "ending_trigger": outline["ending_trigger"][:400], "turns": []}
        data.update(stage="outline", background=outline["background"], state=outline["state"])
    elif operation == "start":
        story["turns"].append({"role": "assistant", "content": story["opening"]})
        data["stage"] = "active"
    elif operation == "reply":
        speech, commands = models.extract_stage_commands(answer)
        story["turns"].extend([{"role": "user", "content": prompt},
                               {"role": "assistant", "content": _text(speech[:600], 600)}])
        if commands["background"] in DATE_BACKGROUNDS:
            data["background"] = commands["background"]
        if commands["state"] in DATE_STATES:
            data["state"] = commands["state"]
        if commands["music"]:
            data["music"] = commands["music"][-1][:80]
        data["end_ready"] = commands["end_ready"]
    elif operation == "finish":
        final = models.parse_end_payload(answer, title, "")
        story["summary"] = _text(final["summary"][:500], 500)
        title = final["title"]
        data["stage"] = "finished"
    return {"kind": "date_scene", "scope": "shared", "title": title, "content": _format(story), "data": data}
