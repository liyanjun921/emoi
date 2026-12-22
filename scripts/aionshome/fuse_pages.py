"""Adapt the pinned AionsHome templates during the image build."""
from pathlib import Path
import sys


def replace_once(source, marker, replacement):
    if source.count(marker) != 1:
        raise ValueError(f"Upstream template changed at {marker}")
    return source.replace(marker, replacement, 1)


def fuse(root):
    pages = {}
    for name in ("home", "diary", "reading"):
        target = root / (name + ".html")
        source = target.read_text(encoding="utf-8")
        source = replace_once(source, "</head>", '<link rel="stylesheet" href="/static/fused.css"></head>')
        if name == "home":
            source = replace_once(source, "const APPS = [", """const APPS = [
  { id: 'emoi-diary', name: '日记', icon: '/public/funIcon_0006_日记本.png', url: '/diary' },
  { id: 'emoi-phone', name: '小手机模式', icon: '/static/emoi-lilies.webp', url: '/__emoi/phone' },""")
        else:
            marker, kind, label = (
                ('<div class="diary-tabs">', 'journal', '共享手记') if name == "diary"
                else ('<div class="shelf-head"', 'book', '共享书架'))
            panel = f'<details class="emoi-shared" data-kind="{kind}"><summary>{label}</summary></details>'
            source = replace_once(source, marker, panel + "\n    " + marker)
            source = replace_once(source, "</body>", '<script src="/static/fused.js"></script></body>')
        pages[target] = source
    for target, source in pages.items():
        target.write_text(source, encoding="utf-8")


if __name__ == "__main__":
    fuse(Path(sys.argv[1]))
