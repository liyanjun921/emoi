#!/usr/bin/env bash
set -euo pipefail

if (( $# != 4 )) || [[ "$1" != --check && "$1" != --apply ]]; then
  echo '用法：scripts/v96-rollback.sh --check|--apply 旧版源码目录 Compose项目名 旧版已固定的镜像标签' >&2
  exit 2
fi

mode=$1
old=$(realpath -- "$2")
project=$3
image=$4
[[ "$project" =~ ^[a-z0-9][a-z0-9_-]*$ ]] || exit 2
[[ "$image" =~ ^[a-zA-Z0-9._/:@-]+$ ]] || exit 2
[[ -f "$old/compose.emoi.yaml" && -f "$old/web/sw.js" && -s "$old/.env" ]] || exit 2
release_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
baseline=v95
if grep -Eq '^const CACHE = "emoi-v96\.1-integration(-glass)?";$' "$release_dir/web/sw.js"; then
  baseline=v96
fi
grep -Fxq "const CACHE = \"emoi-${baseline}-integration\";" "$old/web/sw.js" ||
  grep -Fxq "const CACHE = \"emoi-${baseline}-integration-glass\";" "$old/web/sw.js"
docker image inspect --format '{{.Id}}' "$image"
override=$(mktemp)
trap 'rm -f -- "$override"' EXIT
printf 'services:\n  emoi:\n    image: "%s"\n    pull_policy: never\n' "$image" > "$override"
compose=(docker compose --project-directory "$old" --env-file "$old/.env" -p "$project" -f "$old/compose.emoi.yaml" -f "$override")
"${compose[@]}" config --quiet
old_id=$(docker image inspect --format '{{.Id}}' "$image")
container=$("${compose[@]}" ps -q emoi)
[[ -n "$container" ]] || { echo '找不到待回滚的运行实例' >&2; exit 2; }
desired_volume=$("${compose[@]}" config --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["volumes"]["emoi_data"]["name"])')
live_volume=$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' "$container")
[[ -n "$live_volume" && "$live_volume" == "$desired_volume" ]] || { echo '数据卷不匹配，已停止' >&2; exit 2; }
if [[ "$mode" == --check ]]; then
  echo "PASS ${baseline} 源码、Compose、回滚镜像及现用命名卷一致"
  exit 0
fi
"${compose[@]}" up -d --no-deps --no-build --wait --wait-timeout 330 emoi
restored=$("${compose[@]}" ps -q emoi)
[[ "$(docker inspect --format '{{.Image}}' "$restored")" == "$old_id" ]]
"${compose[@]}" exec -T emoi python -c "import json,urllib.request;assert json.load(urllib.request.urlopen('http://127.0.0.1:8080/readyz',timeout=5))['ok']"
echo "PASS 已恢复 ${baseline} 容器及 /readyz，保留现用数据卷"
