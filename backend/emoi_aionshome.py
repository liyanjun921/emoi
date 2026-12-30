"""Connect the authenticated Émoi workspace to a native AionsHome runtime."""

import base64
import binascii
import hashlib
import hmac
import json
import re
import secrets
import time
from urllib.parse import urlsplit

PIN = "53c090292ddd27316c687c52877defddfcc94ac6"
CAPABILITIES = {
    "生活": {
        "/kitchen": "厨房", "/schedule": "日程和例行", "/family-dynamics": "家庭动态", "/moments": "朋友圈",
        "/diary": "日记", "/heart-whispers": "心语", "/gift": "礼物", "/wishes": "许愿池", "/fund": "基金",
        "/lounge-friends": "好友串门", "/lounge-board": "会客室留言板", "/taobao": "购物记录",
    },
    "书房": {
        "/reading": "陪伴阅读", "/theater": "小剧场与小说", "/date-theater": "约会剧场",
        "/english-corner": "英语角", "/doodle-board": "涂鸦板",
    },
    "媒体": {
        "/image-studio": "画图室", "/album": "相册和人物锚点", "/music-station": "点歌台", "/music-box": "作曲与音乐盒",
        "/wallpaper": "动态壁纸", "/pet": "桌宠",
    },
    "游戏": {
        "/undercover": "谁是卧底", "/ghost-forest": "奥罗斯幽林", "/doudizhu": "斗地主", "/liars-dice": "吹牛骰子",
        "/texas-holdem": "德州扑克", "/seeky": "Seeky", "/playground": "娱乐室",
        "/playground/explore": "MCP 探索", "/billiards": "台球",
    },
    "消息与记忆": {
        "/chat": "私聊", "/chatroom": "群聊与 AI 互聊", "/memory": "记忆库",
        "/memory-compression": "记忆压缩", "/worldbook": "世界书", "/user-profile": "用户档案",
        "/qq-social": "QQ 好友与活动", "/xhs-lite": "小红书浏览", "/xhs-lite-logs": "小红书日志",
    },
    "设备和设置": {
        "/health": "健康", "/camera": "摄像头", "/monitor-logs": "监控日志", "/location": "位置",
        "/activity-logs": "设备活动", "/app-supervision": "应用管理", "/tts-test": "语音试听",
        "/hug": "拥抱硬件", "/settings": "服务设置", "/capabilities": "角色能力", "/usage": "用量",
        "/repair": "维修室", "/toys": "密语时刻 · 设备控制",
        "/toys/ankni": "Ankni", "/toys/sosexy": "SoSexy", "/toys/svakom": "SVAKOM",
    },
}
DESTINATIONS = {"/", "/__emoi/bridge"} | {path for group in CAPABILITIES.values() for path in group}
SNAPSHOT_FORMAT = "aionshome-emoi-snapshot-1"
SNAPSHOT_KINDS = {"book": "书籍", "journal": "日记", "memo": "备忘"}
SNAPSHOT_LIMIT = 8 * 1024 * 1024
SNAPSHOT_ENTRIES = 300


def origin(value):
    """Accept a public HTTPS origin without credentials, path, or query."""
    try:
        url = urlsplit(value) if isinstance(value, str) else None
        if (url and url.scheme == "https" and url.hostname and re.fullmatch(r"[a-z0-9.-]+", url.hostname)
                and url.path in ("", "/") and not url.query and not url.fragment):
            port = url.port
            authority = url.hostname if port is None else f"{url.hostname}:{port}"
            if port != 0 and url.netloc == authority:
                return "https://" + (url.hostname if port == 443 else authority)
    except ValueError:
        pass
    return ""


def key_from_relay(secret):
    return hmac.digest(secret.encode(), b"emoi-aionshome-v88-gateway", "sha256")


def encode(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=")


def signed(key, purpose, audience, lifetime, path=""):
    payload = encode(json.dumps(
        {"purpose": purpose, "aud": audience, "exp": int(time.time()) + lifetime,
         "path": path, "id": secrets.token_urlsafe(16)}, separators=(",", ":")
    ).encode())
    proof = encode(hmac.digest(key, payload, "sha256"))
    return (payload + b"." + proof).decode()


def verify(key, token, purpose, audience):
    if not isinstance(token, str) or len(token) > 1100:
        return None
    try:
        payload, got = token.encode("ascii").split(b".")
        if not hmac.compare_digest(got, encode(hmac.digest(key, payload, "sha256"))):
            return None
        obj = json.loads(base64.urlsafe_b64decode(payload + b"=" * (-len(payload) % 4)))
        if (obj["purpose"] == purpose and obj["aud"] == audience and int(time.time()) < obj["exp"]
                and isinstance(obj["id"], str)):
            return obj
    except (TypeError, KeyError, ValueError, UnicodeError, binascii.Error):
        return None
    return None
