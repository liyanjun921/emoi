"""Online music sources for the Émoi jukebox."""
import os
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx


COMMONS_API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "Emoi/44 (personal companion; music catalog)"
PROVIDERS = {"commons", "netease"}


class MetadataText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []

    def handle_data(self, data):
        self.text.append(data)


def _text(value, length):
    return " ".join(value.split())[:length] if isinstance(value, str) else ""


def _plain(value, length):
    parser = MetadataText()
    parser.feed(value[:8000] if isinstance(value, str) else "")
    return _text(" ".join(parser.text), length)


def _https(value, host):
    if not isinstance(value, str) or len(value) > 2000:
        return ""
    try:
        parts = urlsplit(value)
        if parts.scheme == "https" and not parts.username and not parts.password and parts.port in (None, 443) and host(parts.hostname or ""):
            return value
    except ValueError:
        pass
    return ""


def validate_track(data):
    provider, ident = data.get("provider"), data.get("item_id")
    if provider not in ("commons", "netease") or not isinstance(ident, str) or not re.fullmatch(r"[1-9][0-9]{0,17}", ident):
        raise ValueError("在线曲目来源无效")
    return {"provider": provider, "item_id": ident, "artist": _text(data.get("artist"), 180),
            "license": _text(data.get("license"), 100)}


def _commons_tracks(payload):
    pages = payload.get("query", {}).get("pages", [])
    tracks = []
    for page in pages:
        ident = page.get("pageid")
        info = next(iter(page.get("imageinfo", [])), {})
        url = _https(info.get("url"), lambda host: host == "upload.wikimedia.org")
        source = _https(info.get("descriptionurl"), lambda host: host == "commons.wikimedia.org")
        audio = info.get("mediatype") == "AUDIO" or str(info.get("mime", "")).startswith("audio/")
        if not (type(ident) is int and ident > 0 and audio and url and source):
            continue
        meta = info.get("extmetadata", {})
        title = re.sub(r"^File:|\.(?:oga|ogg|opus|flac|mp3|wav)$", "", str(page.get("title", "")), flags=re.I)
        if not title:
            continue
        tracks.append({"provider": "commons", "item_id": str(ident), "title": _text(title, 160),
                       "artist": _plain(meta.get("Artist", {}).get("value"), 180),
                       "license": _plain(meta.get("LicenseShortName", {}).get("value"), 100),
                       "source_url": source, "audio_url": url, "_order": page.get("index", 999)})
    return sorted(tracks, key=lambda track: track.pop("_order"))


def _netease_tracks(rows):
    for track in rows:
        if not isinstance(track, dict):
            continue
        ident = str(track.get("id", ""))
        title = _text(track.get("name"), 160)
        if not title or not re.fullmatch(r"[1-9][0-9]{0,17}", ident):
            continue
        artists = track.get("ar", track.get("artists", []))
        if not isinstance(artists, list):
            artists = []
        artist = _text(track.get("artist"), 180) or _text(" / ".join(
            _text(value.get("name") if isinstance(value, dict) else value, 80) for value in artists[:8]
        ), 180)
        yield {"provider": "netease", "item_id": ident, "title": title, "artist": artist,
               "license": "", "source_url": "https://music.163.com/song?id=" + ident, "audio_url": ""}


class Catalog:
    def __init__(self, netease=None):
        self.netease = (netease if netease is not None else os.environ.get("EMOI_NETEASE_CATALOG_URL", "")).rstrip("/")
        if self.netease:
            parts = urlsplit(self.netease)
            if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
                raise ValueError("网易云曲库服务地址配置不正确")

    def sources(self):
        return ["commons", "netease"] if self.netease else ["commons"]

    async def _read(self, url, params):
        async with httpx.AsyncClient(timeout=9, follow_redirects=False) as client:
            response = await client.get(url, params=params, headers={"User-Agent": USER_AGENT})
            response.raise_for_status()
            return response.json()

    async def commons(self, **selector):
        data = await self._read(COMMONS_API, {"action": "query", "format": "json", "formatversion": 2,
                                             "prop": "imageinfo", "iiprop": "url|mime|mediatype|extmetadata",
                                             "iiextmetadatafilter": "Artist|LicenseShortName", **selector})
        return _commons_tracks(data)

    async def search(self, provider, query):
        if provider == "commons":
            return await self.commons(generator="search", gsrsearch=query + " filetype:audio",
                                      gsrnamespace=6, gsrlimit=10)
        if provider == "netease" and self.netease:
            data = await self._read(self.netease + "/api/music/search", {"q": query, "limit": 10})
            return list(_netease_tracks(data.get("songs", [])[:10]))
        raise ValueError("该曲库尚未连接")

    async def resolve(self, provider, item_id):
        validate_track({"provider": provider, "item_id": item_id})
        if provider == "commons":
            tracks = await self.commons(pageids=item_id)
            return tracks[0] if tracks else None
        if not self.netease:
            raise ValueError("网易云曲库尚未连接")
        data = await self._read(self.netease + "/api/music/detail/" + item_id, {})
        track = next((song for song in _netease_tracks([data]) if song["item_id"] == item_id), None)
        if track:
            track["audio_url"] = _https(data.get("audio_url"), lambda host: host.endswith(".music.126.net"))
            lrc = data.get("lyrics")
            if isinstance(lrc, str) and lrc.strip():
                track["lyrics"] = lrc[:16_000]
        return track
