"""Original tabletop adventures using the shared Émoi contact model."""
import hashlib
import hmac
import json

from fastapi import HTTPException


APPROACHES = {
    "observe": "观察",
    "improvise": "应变",
    "connect": "交涉",
}
MAX_ROUNDS = 6
SUCCESS_TARGET = 3
CAMPAIGN_ROUNDS = 14
ITEMS = {"notebook": "笔记本", "tea": "随身茶"}
CHAPTERS = ("抵达", "深入", "归途")


def campaign(name, background):
    return {"name": name, "background": background, "chapter": 0, "step": 0, "strain": 0,
            "items": {"notebook": 1, "tea": 1}}


def resolve_turn(data, body):
    state = data.get("campaign")
    free = body.action_text.strip()
    if free:
        if not state or body.choice is not None or body.approach not in APPROACHES:
            raise HTTPException(422, "自定行动需要选择检定方式")
        option = {"text": free, "approach": body.approach}
    elif body.choice is not None:
        option = data["choices"][body.choice]
    else:
        raise HTTPException(422, "请选择一个行动")
    used = body.item
    if used and (not state or used not in ITEMS or not state["items"].get(used)):
        raise HTTPException(422, "该道具已用完或不可用")
    face = roll(data["seed"], body.version)
    bonus = (3 if option["approach"] == data["focus"] else 0) + (3 if used == "notebook" else 0)
    target = 12 + state["chapter"] if state else 12
    success = face + bonus >= target
    successes = data["successes"] + int(success)
    turn = {"action": option["text"], "face": face, "bonus": bonus, "success": success}
    if state:
        turn.update(target=target, approach=option["approach"])
        if used:
            turn["item"] = ITEMS[used]
            state["items"][used] -= 1
            if used == "tea":
                state["strain"] = max(0, state["strain"] - 2)
        if success:
            state["step"] += 1
            if state["step"] == 2:
                state["chapter"] += 1
                state["step"] = 0
                if state["chapter"] < len(CHAPTERS):
                    state["items"]["notebook"] += 1
                    turn["new_chapter"] = CHAPTERS[state["chapter"]]
        else:
            state["strain"] += 1
        finished = state["chapter"] == len(CHAPTERS)
        exhausted = state["strain"] >= 5 or len(data["turns"]) + 1 >= CAMPAIGN_ROUNDS
    else:
        finished = successes >= SUCCESS_TARGET
        exhausted = len(data["turns"]) + 1 >= MAX_ROUNDS
    winner = "owner" if finished else "contact" if exhausted else None
    return turn, successes, winner


def roll(seed, version):
    digest = hmac.digest(bytes.fromhex(seed), str(version).encode(), hashlib.sha256)
    return int.from_bytes(digest, "big") % 20 + 1


def parse_scene(raw, finished):
    def line(value, limit):
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValueError("invalid scene text")
        return value.strip()

    try:
        raw = raw.strip()
        if raw.startswith("```json\n") and raw.endswith("```"):
            raw = raw[8:-3].strip()
        obj = json.loads(raw)
        if not isinstance(obj, dict):
            raise ValueError("scene must be an object")
        story = line(obj.get("story"), 1000)
        if finished:
            return {"story": story, "choices": []}
        options = obj.get("choices")
        if not isinstance(options, list) or len(options) != 3 or any(not isinstance(option, dict) for option in options):
            raise ValueError("expected three options")
        choices = [{"text": line(option.get("text"), 100), "approach": line(option.get("approach"), 12)} for option in options]
        if {choice["approach"] for choice in choices} != APPROACHES.keys() or len({choice["text"] for choice in choices}) != 3:
            raise ValueError("choices must have distinct approaches and text")
        return {"story": story, "choices": choices}
    except ValueError:
        raise HTTPException(502, "主持人没有返回可用的剧情，请重试") from None


async def narrate(ask, person, topic, focus, opening="", turns=(), finished=False, sheet=None, outcome=None):
    system = (
        "你是 Émoi 桌游的主持人，名字是" + person["name"] + "。即兴创作一段原创短篇冒险，"
        "默认背景是雨停后的海边小站，玩家可通过主题指定其他背景。按玩家做出的行动推进，"
        "尊重服务器提供的掷骰结果。不要替玩家选择、掷骰、设分或执行应用动作。"
        "只输出 JSON 对象：story 是 1000 字以内的简体中文剧情。"
        "进行中时，choices 必须含三个对象，每项包含 100 字以内的 text 和 approach，"
        "三项 approach 分别是 observe（观察）、improvise（应变）、connect（交涉）。"
        "结束时 choices 为空数组，story 写出结局。"
    )
    context = {"主持人角色资料": person["persona"][:2000], "主题": topic, "玩家擅长": APPROACHES[focus], "开场": opening, "已发生的行动": turns,
               "阶段": "结局" if finished else "续写" if turns else "开场"}
    if sheet:
        context["角色卡"] = sheet
        context["服务器判定"] = outcome
        context["冒险章节"] = CHAPTERS[min(sheet["chapter"], len(CHAPTERS)-1)]
        system += "以服务器记录的章节、道具和疲劳状态为准。检定失败也要推动局面。"
    response = await ask(person, [{"role": "system", "content": system},
                                  {"role": "user", "content": json.dumps(context, ensure_ascii=False)}])
    return parse_scene(response, finished)
