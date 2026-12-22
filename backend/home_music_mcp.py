"""Route explicit music controls to a configured NetEase MCP server."""
import asyncio
import json
import re

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field


TOOLS = {
    "search": "search_songs",
    "playlists": "my_playlists",
    "playlist": "playlist_tracks",
    "recommend": "daily_recommend",
    "history": "play_history",
    "create": "create_playlist",
    "add": "add_to_playlist",
    "remove": "remove_from_playlist",
    "like": "like_song",
    "now": "together_now",
    "connection": "together_realtime_status",
    "play": "together_goto",
    "enqueue": "together_enqueue_next",
    "pause": "together_pause",
    "resume": "together_resume",
    "next": "together_next",
    "leave": "together_leave",
    "message": "together_send_message",
}
ROOM_WRITES = {"play", "enqueue", "pause", "resume", "next", "leave", "message"}
SONG_ACTIONS = {"play", "enqueue", "like", "add", "remove"}
PLAYLIST_ACTIONS = {"playlist", "add", "remove"}


class MusicAction(BaseModel):
    server: str = Field(min_length=1, max_length=32)
    action: str = Field(min_length=1, max_length=16)
    query: str = Field(default="", max_length=120)
    title: str = Field(default="", max_length=80)
    song_id: str = Field(default="", max_length=24)
    playlist_id: str = Field(default="", max_length=24)
    room_id: str = Field(default="", max_length=160)
    text: str = Field(default="", max_length=500)


def arguments(body):
    action = body.action
    if action not in TOOLS:
        raise HTTPException(422, "这项音乐操作不可用")
    ids = (body.song_id, body.playlist_id)
    for needed, value in ((action in SONG_ACTIONS, ids[0]), (action in PLAYLIST_ACTIONS, ids[1])):
        if needed and not re.fullmatch(r"[1-9][0-9]{0,23}", value):
            raise HTTPException(422, "请选择有效的歌曲或歌单")
    if action == "search":
        if not body.query.strip():
            raise HTTPException(422, "请输入歌名或歌手")
        return {"query": body.query.strip(), "limit": 20}
    if action == "create":
        if not body.title.strip():
            raise HTTPException(422, "请为歌单命名")
        return {"name": body.title.strip(), "privacy": "private"}
    if action in {"add", "remove"}:
        return {"playlistId": body.playlist_id, "songIds": [body.song_id]}
    if action in SONG_ACTIONS:
        return {"songId": body.song_id}
    if action == "playlist":
        return {"playlistId": body.playlist_id, "limit": 100}
    if action in {"playlists", "recommend", "history"}:
        return {"limit": 40}
    if action == "message":
        if not body.text.strip():
            raise HTTPException(422, "请输入聊天室消息")
        return {"text": body.text.strip()}
    return {}


def advertised(server):
    names = {tool.name for tool in server.tools}
    return {action: "netease_" + suffix for action, suffix in TOOLS.items() if "netease_" + suffix in names}


def decode_result(response):
    value = getattr(response, "structuredContent", None)
    if not value:
        for item in getattr(response, "content", []):
            if item.type == "text" and len(item.text) <= 160_000:
                try:
                    value = json.loads(item.text)
                    break
                except ValueError:
                    continue
    if isinstance(value, dict) and set(value) == {"result"}:
        value = value["result"]
    if getattr(response, "isError", False) or not isinstance(value, dict) or value.get("ok") is False:
        raise HTTPException(502, "网易云未确认操作，请刷新状态后再试")
    return value


def music_view(action, value):
    song = ("id", "name", "artist", "durationMs", "reason")
    playlist = ("id", "name", "owned", "privacy", "trackCount")

    def fields(data, keys):
        return {key: data[key] for key in keys if isinstance(data, dict) and key in data
                and (data[key] is None or type(data[key]) in (str, bool, int, float))}

    def rows(key):
        result = value.get(key)
        return result[:100] if isinstance(result, list) else []

    if action in {"search", "playlist", "recommend"}:
        return {"songs": [item for row in rows("songs") if (item := fields(row, song))]}
    if action == "playlists":
        return {"playlists": [item for row in rows("playlists") if (item := fields(row, playlist))]}
    if action == "history":
        return {"records": [{"song": fields(row.get("song"), song)} for row in rows("records") if isinstance(row, dict)]}
    if action == "now":
        return {**fields(value, ("inRoom", "roomId", "playStatus", "progressMs", "durationMs", "observedAt")),
                "song": fields(value.get("song"), song) or None,
                "lyric": fields(value.get("lyric"), ("current",))}
    if action == "connection":
        return {**fields(value, ("connected", "roomId")),
                "lastChatMessage": fields(value.get("lastChatMessage"), ("category", "senderNick", "text")) or None}
    if action == "create":
        return {"playlist": fields(value.get("playlist"), playlist)}
    return fields(value, ("ok", "confirmed", "roomId", "songId", "playlistId", "liked",
                          "playStatus", "ended", "alreadyOut", "messageId"))


def register(app, manager, check_auth):
    def services():
        return {key: advertised(server) for key, server in manager.servers.items() if server.status == "online"
                and {"search", "now"} & advertised(server).keys()}

    async def call(server, tool, args, timeout=15):
        try:
            result = await asyncio.wait_for(server.call(tool, args), timeout=timeout)
        except Exception:
            raise HTTPException(502, "网易云连接未返回结果，请检查 MCP 后刷新") from None
        return decode_result(result)

    @app.get("/loop/netease/capabilities")
    def capabilities(request: Request):
        check_auth(request)
        return {"servers": [{"name": key, "actions": list(actions)} for key, actions in services().items()]}

    writes = asyncio.Lock()

    @app.post("/loop/netease/action")
    async def control(request: Request, body: MusicAction):
        check_auth(request)
        args = arguments(body)
        tool_map = services().get(body.server, {})
        action = body.action
        if action not in tool_map:
            raise HTTPException(503, "所选网易云 MCP 未连接或没有这项功能")
        server = manager.servers[body.server]
        if action not in ROOM_WRITES:
            result = await call(server, tool_map[action], args)
            if action in {"add", "remove", "like"} and result.get("ok") is not True:
                raise HTTPException(502, "网易云没有确认歌单操作")
            if action == "create" and not music_view(action, result)["playlist"].get("id"):
                raise HTTPException(502, "网易云没有返回新歌单编号")
            return music_view(action, result)
        if not body.room_id or "now" not in tool_map:
            raise HTTPException(409, "请先刷新网易云一起听房间")
        if writes.locked():
            raise HTTPException(409, "一起听正在处理上一项操作")
        async with writes:
            current = await call(server, tool_map["now"], {}, timeout=6)
            if current.get("inRoom") is not True or current.get("roomId") != body.room_id:
                raise HTTPException(409, "一起听房间已变化，请刷新后操作")
            result = await call(server, tool_map[action], args, timeout=21)
            if action in {"play", "pause", "resume", "next", "enqueue"} and (
                result.get("confirmed") is not True or result.get("roomId") != body.room_id
            ):
                raise HTTPException(502, "一起听未确认此操作，请刷新播放状态")
            if action == "message" and (result.get("ok") is not True or result.get("roomId") != body.room_id):
                raise HTTPException(502, "网易云未确认聊天室消息")
            if action == "leave" and not (result.get("ended") is True or result.get("alreadyOut") is True):
                raise HTTPException(502, "网易云未确认离开房间")
            return music_view(action, result)
