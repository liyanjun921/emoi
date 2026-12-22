"""EPUB conversion preserves reading order and rejects malformed package data."""
import io
import unittest
from zipfile import ZipFile

from backend.emoi_epub import extract_epub


def sample_epub(package=None, first_chapter=None, extra=None):
    container = '''<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
      <rootfiles><rootfile full-path="OPS/content.opf" /></rootfiles>
    </container>'''
    opf = '''<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/">
      <metadata><dc:title>海边手记</dc:title></metadata>
      <manifest>
        <item id="b" href="Text/second.xhtml" media-type="application/xhtml+xml"/>
        <item id="a" href="Text/%E9%9B%A8.xhtml#start" media-type="application/xhtml+xml"/>
      </manifest>
      <spine><itemref idref="a"/><itemref idref="b"/></spine>
    </package>'''
    first = '<html><head><title>不能显示</title></head><body><h1>先到海边</h1><p>雨停了。</p><script>隐藏脚本</script></body></html>'
    second = '<html><body><h2>后来</h2><p>灯亮了。</p></body></html>'
    stream = io.BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("META-INF/container.xml", container)
        archive.writestr("OPS/content.opf", package or opf)
        for path, data in (extra or {}).items():
            archive.writestr(path, data)
        archive.writestr("OPS/Text/雨.xhtml", first_chapter or first)
        archive.writestr("OPS/Text/second.xhtml", second)
    return stream.getvalue()


class EpubTests(unittest.TestCase):
    def test_extracts_plain_text_in_spine_order(self):
        self.assertEqual(extract_epub(sample_epub()), {
            "title": "海边手记",
            "content": "# 先到海边\n\n雨停了。\n\n# 后来\n\n灯亮了。",
        })

    def test_rich_epub_preserves_spine_navigation_placed_images_and_cover(self):
        basic = sample_epub()
        with ZipFile(io.BytesIO(basic)) as archive:
            package = archive.read("OPS/content.opf").decode().replace("</manifest>", """
               <item id="toc" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
               <item id="cover" href="Art/rain.png" media-type="image/png" properties="cover-image"/>
               <item id="bad" href="Art/bad.png" media-type="image/png"/>
            </manifest>""")
        navigation = """<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
          <body><nav epub:type="toc"><ol><li><a href="Text/雨.xhtml#start">首章</a></li></ol></nav></body>
        </html>"""
        chapter = """<html><body><p>到站。</p><img src="../Art/rain.png" alt="雨"/>
                     <img src="https://outside.invalid/remote.png"/><img src="../Art/bad.png"/>
                     <p>望向窗外。</p></body></html>"""
        png = b"\x89PNG\r\n\x1a\nfixture"
        book = extract_epub(sample_epub(package, chapter, {"OPS/nav.xhtml": navigation,
                            "OPS/Art/rain.png": png, "OPS/Art/bad.png": b"<script>bad</script>"}), True)
        self.assertEqual(book["chapters"], [{"index": 0, "title": "首章"}, {"index": 2, "title": "后来"}])
        self.assertEqual(book["placements"], [{"path": "OPS/Art/rain.png", "after": 0, "alt": "雨"}])
        self.assertEqual(book["cover"], "OPS/Art/rain.png")
        self.assertEqual(book["assets"], {"OPS/Art/rain.png": (png, "image/png")})

    def test_invalid_archives_and_xml_are_rejected(self):
        for payload in (b"broken", sample_epub("<broken>"), sample_epub("<!DOCTYPE package []><package/>")):
            with self.subTest(payload=payload[:10]), self.assertRaises(ValueError):
                extract_epub(payload)
