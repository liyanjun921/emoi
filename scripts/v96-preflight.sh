#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd -- "$root"

if (( $# > 1 )); then
  echo '用法：scripts/v96-preflight.sh [已制作的 SQLite 备份文件]' >&2
  exit 2
fi

sha256sum --quiet --strict -c RELEASE.sha256
python3 - "$@" <<'PY'
import json
from pathlib import Path
import sqlite3
import sys

release = json.loads(Path("RELEASE.json").read_text())
version = release["version"]
if version not in {"v96", "v96.1"} or release["theme"] not in {"standard", "clear"}:
    sys.exit("FAIL 发布包版本或主题不正确")
expected = f"emoi-{version}-integration" + ("-glass" if release["theme"] == "clear" else "")
if f'const CACHE = "{expected}";' not in Path("web/sw.js").read_text():
    sys.exit("FAIL Service Worker 与发布包版本不一致")
print(f"PASS 文件校验与缓存版本 {expected} · {release['commit']}")
if len(sys.argv) > 1:
    backup = Path(sys.argv[1]).resolve(strict=True)
    with sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True) as db:
        if db.execute("PRAGMA quick_check").fetchall() != [("ok",)] or db.execute("PRAGMA foreign_key_check").fetchone():
            sys.exit("FAIL SQLite 快照完整性检查未通过")
    print("PASS SQLite 快照 quick_check")
else:
    print("NOT TESTED SQLite 快照未提供")
PY
echo 'NOT TESTED 正式容器、媒体备份、模型和生产 /readyz 需在目标服务器预检'
