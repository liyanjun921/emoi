"""Extract the spine text from an unencrypted EPUB without unpacking it to disk."""
import io
import posixpath
import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit
from zipfile import BadZipFile, ZipFile

from fastapi import HTTPException
from zlib import error as DecompressionError

MAX_UPLOAD = 16 * 1024 * 1024
MAX_EXPANDED = 12 * 1024 * 1024
MAX_MEMBER = 2 * 1024 * 1024
MAX_SPINE = 500
MAX_CONTENT = 1_000_000
MAX_IMAGES = 160
IMAGE_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}

OPF = "{http://www.idpf.org/2007/opf}"
CONTAINER = "{urn:oasis:names:tc:opendocument:xmlns:container}"
DC = "{http://purl.org/dc/elements/1.1/}"


def _text(data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    return data.decode("utf-8-sig")


def _xml(data):
    text = _text(data)
    if "\x00" in text or re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", text, re.I):
        raise ValueError("EPUB 目录包含不支持的 XML 声明")
    return ET.fromstring(text)


def _member_path(base, href):
    parts = urlsplit(href)
    path = unquote(parts.path)
    if parts.scheme or parts.netloc or parts.query or not path or path.startswith("/") or "\\" in path or "\x00" in path:
        raise ValueError("EPUB 含有无效的内部文件路径")
    result = posixpath.normpath(posixpath.join(base, path))
    if result in {".", ".."} or result.startswith("../"):
        raise ValueError("EPUB 文件路径超出书籍目录")
    return result


class _Chapter(HTMLParser):
    _BLOCKS = {"p", "li", "blockquote", "div", "section", "article", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "br", "tr"}
    _SKIP = {"head", "script", "style", "svg", "noscript", "template"}

    def __init__(self, keep_images=False):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.excluded = []
        self.keep_images = keep_images

    def handle_starttag(self, tag, attrs):
        tag = tag.split(":")[-1]
        if tag in self._SKIP:
            self.excluded.append(tag)
        if self.excluded:
            return
        if tag == "img" and self.keep_images:
            attributes = dict(attrs)
            self.parts.append((attributes.get("src"), attributes.get("alt") or ""))
        if tag in self._BLOCKS:
            self.parts.append("\n\n")
        if tag in {"h1", "h2", "h3"}:
            self.parts.append("# ")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        tag = tag.split(":")[-1]
        if self.excluded:
            if self.excluded[-1] == tag:
                self.excluded.pop()
            return
        if tag in self._BLOCKS:
            self.parts.append("\n\n")

    def handle_data(self, data):
        if not self.excluded:
            self.parts.append(re.sub(r"\s+", " ", data))

    def sections(self):
        block = []
        for part in self.parts:
            if isinstance(part, str):
                block.append(part)
            else:
                yield from self._paragraphs(block)
                block.clear()
                yield part
        yield from self._paragraphs(block)

    @staticmethod
    def _paragraphs(parts):
        return (line.strip() for line in re.split(r"\n\n+", "".join(parts)) if line.strip() not in {"", "#"})


def extract_epub(raw, detailed=False):
    try:
        return _extract_epub(raw, detailed)
    except (BadZipFile, ET.ParseError, KeyError, RuntimeError, DecompressionError, EOFError) as exc:
        raise ValueError("无法读取 EPUB，请检查文件格式或加密状态") from exc
    except UnicodeDecodeError as exc:
        raise ValueError("EPUB 文字编码不受支持") from exc


def _extract_epub(raw, detailed):
    if not raw or len(raw) > MAX_UPLOAD:
        raise ValueError("请选择不超过 16 MB 的 EPUB")
    remaining = MAX_EXPANDED
    with ZipFile(io.BytesIO(raw)) as archive:
        members = archive.infolist()
        if len(members) > 5000:
            raise ValueError("EPUB 文件数量超出导入限制")
        if len({item.filename for item in members}) != len(members):
            raise ValueError("EPUB 包含重名文件")

        def read(path):
            nonlocal remaining
            item = archive.getinfo(path)
            if item.flag_bits & 1:
                raise ValueError("暂不支持加密 EPUB")
            limit = min(MAX_MEMBER, remaining)
            if item.file_size > limit:
                raise ValueError("EPUB 正文超出导入限制")
            with archive.open(item) as stream:
                data = stream.read(limit + 1)
            if len(data) > limit:
                raise ValueError("EPUB 正文超出导入限制")
            remaining -= len(data)
            return data

        container = _xml(read("META-INF/container.xml"))
        rootfile = container.find(f".//{CONTAINER}rootfile")
        if rootfile is None or not rootfile.get("full-path"):
            raise ValueError("EPUB 缺少目录")
        package = _member_path("", rootfile.get("full-path"))
        opf = _xml(read(package))
        title = (opf.findtext(f".//{DC}title") or "").strip()[:160]
        manifest = {item.get("id"): item for item in opf.findall(f"./{OPF}manifest/{OPF}item")}
        base = posixpath.dirname(package)
        navigation = _navigation(read, base, manifest) if detailed else {}
        image_types = {}
        if detailed:
            for item in manifest.values():
                if item.get("media-type") in IMAGE_TYPES:
                    try:
                        image_types[_member_path(base, item.get("href", ""))] = item.get("media-type")
                    except ValueError:
                        continue
        images, placements, chapters = {}, [], []
        spine = opf.findall(f"./{OPF}spine/{OPF}itemref")
        if not spine or len(spine) > MAX_SPINE:
            raise ValueError("EPUB 章节数超出导入限制，或书籍缺少有效阅读顺序")
        paragraphs = []
        size = 0
        for ref in spine:
            item = manifest.get(ref.get("idref"))
            if item is None or item.get("media-type") not in {"application/xhtml+xml", "text/html"} or ref.get("linear") == "no":
                continue
            href = _member_path(base, item.get("href") or "")
            chapter = _Chapter(keep_images=detailed)
            chapter.feed(_text(read(href)))
            chapter.close()
            index = len(paragraphs)
            for section in chapter.sections():
                if isinstance(section, tuple):
                    source, alt = section
                    if not source or len(placements) >= MAX_IMAGES:
                        continue
                    try:
                        path = _member_path(posixpath.dirname(href), source)
                    except ValueError:
                        continue
                    mime = image_types.get(path)
                    if not mime:
                        continue
                    if path not in images:
                        try:
                            data = read(path)
                        except (KeyError, ValueError):
                            continue
                        if not _image_signature(data, mime):
                            continue
                        images[path] = (data, mime)
                    placements.append({"path": path, "after": len(paragraphs) - 1, "alt": alt[:180]})
                    continue
                size += len(section) + 2
                if size > MAX_CONTENT:
                    raise ValueError("这本书超过 100 万字，请在导入前分卷")
                paragraphs.append(section)
            if len(paragraphs) > index:
                name = navigation.get(href) or (paragraphs[index][2:] if paragraphs[index].startswith("# ") else "")
                chapters.append({"index": index, "title": name[:130] or f"第 {len(chapters) + 1} 节"})
        if not paragraphs:
            raise ValueError("这本 EPUB 没有可导入的正文")
        result = {"title": title, "content": "\n\n".join(paragraphs)}
        if detailed:
            cover = next((item for item in manifest.values() if "cover-image" in (item.get("properties") or "").split()), None)
            if cover is None:
                cover_meta = opf.find(f".//{OPF}meta[@name='cover']")
                cover = manifest.get(cover_meta.get("content")) if cover_meta is not None else None
            cover_path = ""
            if cover is not None:
                try:
                    path = _member_path(base, cover.get("href", ""))
                    mime = image_types.get(path)
                    if mime:
                        data = images[path][0] if path in images else read(path)
                        if _image_signature(data, mime):
                            cover_path = path
                            images[path] = (data, mime)
                except (KeyError, ValueError):
                    pass
            result.update(chapters=chapters, assets=images, placements=placements, cover=cover_path)
        return result


def _navigation(read, base, manifest):
    item = next((item for item in manifest.values() if "nav" in (item.get("properties") or "").split()), None)
    ncx = item is None
    if ncx:
        item = next((item for item in manifest.values() if item.get("media-type") == "application/x-dtbncx+xml"), None)
    if item is None:
        return {}
    try:
        path = _member_path(base, item.get("href") or "")
        doc = _xml(read(path))
    except (ValueError, KeyError, ET.ParseError):
        return {}
    links = []
    if ncx:
        for point in doc.findall(".//{*}navPoint"):
            content = point.find("{*}content")
            if content is not None:
                links.append((content.get("src"), point.findtext("{*}navLabel/{*}text")))
    else:
        nav = next((nav for nav in doc.findall(".//{*}nav")
                    if "toc" in nav.get("{http://www.idpf.org/2007/ops}type", "").split()), None)
        if nav is not None:
            links = [(link.get("href"), " ".join("".join(link.itertext()).split())) for link in nav.findall(".//{*}a")]
    result = {}
    for href, label in links:
        if href and label and label.strip():
            try:
                result.setdefault(_member_path(posixpath.dirname(path), href), label.strip())
            except ValueError:
                continue
    return result


def _image_signature(data, mime):
    if mime == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if mime == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if mime == "image/gif":
        return data.startswith((b"GIF87a", b"GIF89a"))
    return data.startswith(b"RIFF") and data[8:12] == b"WEBP"


async def read_upload(request):
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_UPLOAD:
            raise HTTPException(413, "请选择不超过 16 MB 的 EPUB")
        data.extend(chunk)
    return data


def validate_layout(value, paragraphs):
    invalid = HTTPException(422, "EPUB 目录或插图索引无效")
    if not isinstance(value, dict) or set(value) != {"chapters", "images", "cover"}:
        raise invalid
    chapters, images, cover = value["chapters"], value["images"], value["cover"]
    if not isinstance(chapters, list) or not 1 <= len(chapters) <= MAX_SPINE or not isinstance(images, list) or len(images) > MAX_IMAGES:
        raise invalid
    indices = []
    for row in chapters:
        if (not isinstance(row, dict) or set(row) != {"index", "title"} or type(row["index"]) is not int
                or not 0 <= row["index"] < paragraphs or not isinstance(row["title"], str)
                or not 1 <= len(row["title"]) <= 130):
            raise invalid
        indices.append(row["index"])
    if indices[0] != 0 or indices != sorted(set(indices)):
        raise invalid

    def is_image(ident):
        return isinstance(ident, str) and re.fullmatch(r"att-[A-Za-z0-9_-]{14}\.(?:png|jpg|gif|webp)", ident)

    if cover != "" and not is_image(cover):
        raise invalid
    for row in images:
        if (not isinstance(row, dict) or set(row) != {"file", "after", "alt"} or not is_image(row["file"])
                or type(row["after"]) is not int or not -1 <= row["after"] < paragraphs
                or not isinstance(row["alt"], str) or len(row["alt"]) > 180):
            raise invalid
