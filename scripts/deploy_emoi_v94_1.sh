#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

mode=${1:---check}
case "$mode" in --check|--apply|--rollback) ;; *)
  echo '用法：bash deploy-emoi-v94.1.sh --check | --apply | --rollback 备份目录' >&2
  exit 2
esac
container=emoi-emoi-1
docker_cmd=(docker)
if ! docker inspect "$container" >/dev/null 2>&1; then docker_cmd=(sudo docker); fi
inspect() { "${docker_cmd[@]}" inspect --format "$1" "$container"; }
label() { inspect "{{index .Config.Labels \"$1\"}}"; }
root=$(label com.docker.compose.project.working_dir)
project=$(label com.docker.compose.project)
service=$(label com.docker.compose.service)
configs=$(label com.docker.compose.project.config_files)
if [[ "$project" != emoi || "$service" != emoi || ! -f "$root/web/sw.js" || -z "$configs" ]]; then
  echo '无法识别正在运行的正式 Émoi Compose 项目。' >&2
  exit 2
fi

compose=(compose --project-directory "$root" -p "$project")
IFS=, read -r -a files <<< "$configs"
for file in "${files[@]}"; do
  [[ "$file" == /* ]] || file="$root/$file"
  # Ignore the recovery override from an earlier failed deployment.
  if [[ "$file" == */emoi-deploy/v94.1-*/recovery.compose.yaml ]]; then continue; fi
  compose+=(-f "$file")
done
"${docker_cmd[@]}" "${compose[@]}" config --quiet
state="${XDG_STATE_HOME:-$HOME/.local/state}/emoi-deploy"
mkdir -p "$state"
exec 9>"$state/v94.1.lock"
flock -n 9 || { echo '另一次 v94.1 部署正在执行。' >&2; exit 2; }

scratch=$(mktemp -d)
backup=
source_changed=0
switch_attempted=0
restore_attempted=0

cache_value() { sed -nE 's/^const CACHE = "([^"]+)";$/\1/p' "$1"; }
live_value() { "${docker_cmd[@]}" exec "$container" sed -nE 's/^const CACHE = "([^"]+)";$/\1/p' /app/web/sw.js; }
known() { [[ "$1" == emoi-v94-aions-core || "$1" == emoi-v94-aions-core-glass ]]; }

net_restore() {
  "${docker_cmd[@]}" inspect --format '{{json .NetworkSettings.Networks}}' "$container" > "$scratch/networks-now.json" || return 1
  python3 - "$backup/networks.json" "$scratch/networks-now.json" > "$scratch/networks.tsv" <<'PY' || return 1
import json
import sys
from pathlib import Path
before, after = (json.loads(Path(path).read_text()) or {} for path in sys.argv[1:])
for name, settings in before.items():
    if name not in after:
        print(name, *(settings.get("Aliases") or []), sep="\t")
PY
  while IFS=$'\t' read -r network aliases; do
    options=()
    read -r -a names <<< "$aliases"
    for name in "${names[@]}"; do options+=(--alias "$name"); done
    "${docker_cmd[@]}" network connect "${options[@]}" "$network" "$container" || return 1
  done < "$scratch/networks.tsv"
}

smoke() {
  local source_digest
  source_digest=$(sha256sum "$root/backend/emoi_image_studio.py" | cut -d' ' -f1) || return 1
  "${docker_cmd[@]}" exec -i "$container" python - "$1" "$2" "$source_digest" < "$scratch/smoke.py"
}

wait_ready() {
  local attempt limit=${EMOI_DEPLOY_HEALTH_ATTEMPTS:-60}
  for ((attempt=1; attempt<=limit; attempt++)); do
    if smoke "$1" "$2"; then return 0; fi
    sleep "${EMOI_DEPLOY_HEALTH_INTERVAL:-3}"
  done
  return 1
}

restore() {
  local previous
  previous=$(cat "$backup/version") || return 1
  known "$previous" || return 1
  restore_attempted=1
  if ((source_changed)); then
    git -C "$root" apply --reverse --check "$backup/source.patch" || return 1
    git -C "$root" apply --reverse "$backup/source.patch" || return 1
    source_changed=0
  fi
  if ((switch_attempted)); then
    # Retain the live volume, including writes made before the failed probe.
    "${docker_cmd[@]}" "${compose[@]}" -f "$backup/recovery.compose.yaml" up -d --no-deps --no-build "$service" || return 1
    net_restore || return 1
  fi
  wait_ready "$previous" old
}

finish() {
  local rc=$?
  trap - EXIT INT TERM
  if ((rc && source_changed && !restore_attempted)); then
    {
      echo "部署失败，开始恢复原源码与镜像。备份 $backup"
      "${docker_cmd[@]}" logs --tail 150 "$container" > "$backup/candidate-container.log" 2>&1 || true
      if restore; then
        echo "EMOI_V94_1_AUTO_ROLLBACK=YES 备份 $backup"
      else
        echo "EMOI_V94_1_AUTO_ROLLBACK=NO 请保留 $backup 内的备份和故障日志"
      fi
    } >> "$backup/deploy.log" 2>&1
    tail -2 "$backup/deploy.log" >&2
  fi
  rm -rf -- "$scratch"
  exit "$rc"
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# The release builder injects the payload before the next line.
# EMBED_V94_1_PAYLOAD

cat > "$scratch/smoke.py" <<'PY'
import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

expected, stage, source_digest = sys.argv[1:]
cache = 'const CACHE = ' + json.dumps(expected) + ';'
if cache not in Path("/app/web/sw.js").read_text():
    sys.exit("容器静态资源版本不一致")
runtime = Path("/app/backend/emoi_image_studio.py")
assert hashlib.sha256(runtime.read_bytes()).hexdigest() == source_digest, "容器后端资源与源码不一致"
base = "http://127.0.0.1:" + os.getenv("PORT", "8080")

def fetch(path, token=None):
    headers = {"Authorization": "Bearer " + token} if token else {}
    with urlopen(Request(base + path, headers=headers), timeout=5) as response:
        return json.load(response)

db_path = Path(os.getenv("RELAY_DB", "/data/emoi.db")).resolve().as_uri()
with sqlite3.connect(db_path + "?mode=ro", uri=True, timeout=6) as db:
    assert db.execute("PRAGMA quick_check").fetchall() == [("ok",)], "SQLite 检查失败"
    messages = {row[1] for row in db.execute("PRAGMA table_info(emoi_v2_messages)")}
    assert {"id", "created_at", "conversation_id", "attachment", "scene_round"} <= messages, "消息迁移缺失"
    if stage == "new":
        jobs = {row[1] for row in db.execute("PRAGMA table_info(emoi_image_jobs)")}
        assert {"lease_id", "lease_until", "dispatch_started"} <= jobs, "生图队列迁移缺失"
        assert not db.execute("SELECT 1 FROM emoi_lounge_friends WHERE authorization<>'' LIMIT 1").fetchone()
        db.execute("SELECT credential_cipher FROM emoi_lounge_friends LIMIT 0")
if stage == "preflight":
    sys.exit(0)
assert fetch("/readyz").get("ok") is True
token = os.environ["RELAY_SECRET"]
checks = {"contacts": "contacts", "conversations": "conversations", "moments": "posts"}
if stage == "new":
    checks.update({"image-studio/jobs": "jobs", "lounge-friends": "friends"})
for endpoint, field in checks.items():
    path = "/relay/emoi/v2/" + endpoint
    assert isinstance(fetch(path, token)[field], list), "关键业务接口异常: " + endpoint
    try:
        fetch(path)
    except HTTPError as error:
        assert error.code == 401, "鉴权返回异常: " + endpoint
    else:
        raise RuntimeError("业务接口缺少鉴权: " + endpoint)
PY

cache=$(cache_value "$root/web/sw.js")
live=$(live_value)
printf '源码版本 %s，容器资源版本 %s\n' "$cache" "$live"
printf '容器状态 %s，镜像 %s\n' "$(inspect '{{.State.Status}}')" "$(inspect '{{.Image}}')"

if [[ "$mode" == --rollback ]]; then
  backup=$(realpath "${2:?请提供 v94.1 部署输出的备份目录}")
  [[ -s "$backup/source.patch" && -s "$backup/recovery.compose.yaml" && -s "$backup/emoi.db" ]]
  [[ "$cache" == "$live" && "$cache" == emoi-v94.1-aions-core* ]]
  [[ "$root" == "$(cat "$backup/source-root")" ]]
  git -C "$root" apply --reverse --check "$backup/source.patch"
  smoke "$cache" preflight >> "$backup/manual-rollback.log" 2>&1
  source_changed=1
  switch_attempted=1
  if restore >> "$backup/manual-rollback.log" 2>&1; then
    echo "EMOI_V94_1_ROLLBACK=YES 备份 $backup"
    exit 0
  fi
  echo "EMOI_V94_1_ROLLBACK=NO 日志 $backup/manual-rollback.log" >&2
  exit 1
fi

variant=plain; expected=emoi-v94.1-aions-core
if [[ "$cache" == *-glass ]]; then variant=glass; expected+=-glass; fi
patch_file="$scratch/$variant.patch"
[[ -s "$patch_file" && -s "$scratch/vault.py" ]]
if [[ "$cache" == "$expected" && "$live" == "$expected" ]]; then
  git -C "$root" apply --reverse --check "$patch_file"
  smoke "$cache" new
  echo "EMOI_V94_1_CHECK=YES $expected 已运行"
  [[ "$mode" != --apply ]] || echo "EMOI_V94_1_READY=YES $expected"
  exit 0
fi
if ! known "$cache" || [[ "$cache" != "$live" ]]; then
  echo 'EMOI_V94_1_CHECK=INCOMPATIBLE 仅接受源码和容器一致的 v94 标准版或清透版。' >&2
  exit 2
fi
git -C "$root" apply --check "$patch_file"
smoke "$cache" old
printf 'Git %s，工作区变更 %s 项\n' "$(git -C "$root" rev-parse --short HEAD 2>/dev/null || printf 无)" \
  "$(git -C "$root" status --porcelain 2>/dev/null | wc -l)"
echo "EMOI_V94_1_CHECK=YES $expected"
[[ "$mode" == --apply ]] || exit 0

backup=$(mktemp -d "$state/v94.1-$(date +%Y%m%d)-XXXXXX")
echo "部署备份与日志 $backup"
cp "$patch_file" "$backup/source.patch"
printf '%s\n' "$cache" > "$backup/version"
printf '%s\n' "$root" > "$backup/source-root"
inspect '{{json .NetworkSettings.Networks}}' > "$backup/networks.json"
old_image=$(inspect '{{.Image}}')
recovery_image="emoi-v94-recovery:${backup##*-}"
"${docker_cmd[@]}" tag "$old_image" "$recovery_image"
printf '%s\n' "$old_image" > "$backup/old-image-id"
# The v94 service can read this additive schema. Its old guest transport is
# deliberately unavailable on recovery, even if the owner visits its old page.
cat > "$backup/guest_disabled.py" <<'PY'
def init(db):
    pass

def register(*args, **kwargs):
    pass
PY
python3 - "$backup" "$recovery_image" <<'PY' > "$backup/recovery.compose.yaml"
import json
import sys
from pathlib import Path
backup, image = sys.argv[1:]
print(json.dumps({"services": {"emoi": {
    "image": image, "pull_policy": "never",
    "volumes": [{"type": "bind", "source": str(Path(backup) / "guest_disabled.py"),
                 "target": "/app/backend/emoi_guest_visits.py", "read_only": True}]
}}}))
PY
chmod 644 "$backup/guest_disabled.py"
tar --exclude=.git --exclude="$backup" --exclude="${state#"$root"/}" \
    -czf "$backup/source-before.tar.gz" -C "$root" .
gzip -t "$backup/source-before.tar.gz"

cat > "$scratch/snapshot.py" <<'PY'
import sqlite3
import sys
import tempfile
from pathlib import Path

source = Path(os.getenv("RELAY_DB", "/data/emoi.db")).resolve()
with tempfile.TemporaryDirectory() as tmp:
    snapshot = Path(tmp) / "emoi.db"
    with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=15) as old:
        with sqlite3.connect(snapshot) as copy:
            old.backup(copy)
            encrypt_legacy(copy)
            copy.commit()
            # Remove old freelist bytes from the portable snapshot.
            copy.execute("VACUUM")
            assert copy.execute("PRAGMA quick_check").fetchall() == [("ok",)]
            assert not copy.execute("SELECT 1 FROM emoi_lounge_friends WHERE authorization<>'' LIMIT 1").fetchone()
    with snapshot.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            sys.stdout.buffer.write(chunk)
PY
cat "$scratch/vault.py" "$scratch/snapshot.py" | "${docker_cmd[@]}" exec -i "$container" python - > "$backup/emoi.db.partial"
[[ -s "$backup/emoi.db.partial" ]]
mv "$backup/emoi.db.partial" "$backup/emoi.db"
"${docker_cmd[@]}" exec -i "$container" python - <<'PY' > "$backup/media-config.tar.gz.partial"
import os
import sys
import tarfile
from pathlib import Path

sources = {"uploads": Path(os.getenv("RELAY_UPLOAD_DIR", "/data/uploads")),
           "api_loop.config.json": Path(os.getenv("LOOP_CONFIG", "/data/api_loop.config.json")),
           "brain_target": Path(os.getenv("RELAY_BRAIN_FILE", "/data/brain_target"))}
with tarfile.open(fileobj=sys.stdout.buffer, mode="w|gz") as archive:
    for label, source in sources.items():
        if source.exists():
            archive.add(source, arcname=label)
PY
gzip -t "$backup/media-config.tar.gz.partial"
mv "$backup/media-config.tar.gz.partial" "$backup/media-config.tar.gz"

git -C "$root" apply "$backup/source.patch"
source_changed=1
"${docker_cmd[@]}" "${compose[@]}" build "$service" >> "$backup/deploy.log" 2>&1
switch_attempted=1
"${docker_cmd[@]}" "${compose[@]}" up -d --no-deps --no-build "$service" >> "$backup/deploy.log" 2>&1
net_restore >> "$backup/deploy.log" 2>&1
wait_ready "$expected" new >> "$backup/deploy.log" 2>&1
source_changed=0
printf 'EMOI_V94_1_READY=YES %s\n' "$expected"
printf 'EMOI_V94_1_BACKUP=%s\n' "$backup"
