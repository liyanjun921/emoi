"""Exercise the release CLI against an isolated Compose command shim and real v94 SQLite.

Usage: python tests/run_v941_deploy_faults.py RELEASE BASELINE_REF GLASS_REPOSITORY
"""
from pathlib import Path
import os
import sqlite3
import subprocess
import sys
import tempfile
import tarfile


DOCKER = r'''#!__PYTHON__
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import urllib.request
from urllib.error import HTTPError

root = Path(os.environ["EMOI_FAULT_SOURCE"])
runtime = root.parent / "live"
db = Path(os.environ["RELAY_DB"])
case = os.environ["EMOI_FAULT_CASE"]
args = sys.argv[1:]
stage = args[0]
if stage == "inspect":
    fmt = args[args.index("--format")+1] if "--format" in args else ""
    values = {
        ".working_dir": str(root), ".project": "emoi", ".service": "emoi",
        ".config_files": str(root / "compose.emoi.yaml"),
        ".Image": "sha256:test-" + ("new" if "v94.1" in (runtime / "sw.js").read_text() else "old"),
        ".State.Status": "running", ".NetworkSettings": "{}",
    }
    for key, val in values.items():
        if key in fmt:
            if key == ".project" and ".working_dir" in fmt:
                continue
            print(val)
            break
    sys.exit(0)

if stage == "logs":
    print("fixture failure-log marker")
    sys.exit(0)
if stage == "tag":
    sys.exit(0)

if stage == "compose":
    if "config" in args:
        sys.exit(0)
    if "build" in args:
        sys.exit(1 if case == "build" else 0)
    assert "up" in args, args
    rollback = any(value.endswith("recovery.compose.yaml") for value in args)
    if rollback:
        path = next(Path(value) for value in args if value.endswith("recovery.compose.yaml"))
        image = json.loads(path.read_text())["services"]["emoi"]
        assert "emoi-v94-recovery:" in image["image"]
        assert image["volumes"][0]["target"] == "/app/backend/emoi_guest_visits.py"
        (root.parent / "used-recovery-image").touch()
    if not rollback and case == "start":
        sys.exit(1)
    shutil.copy(root / "web/sw.js", runtime)
    shutil.copy(root / "backend/emoi_image_studio.py", runtime)
    if not rollback:
        if case != "migration":
            subprocess.run([sys.executable, "-c",
                "import os; from backend.emoi_contacts import init,connect; "
                "from backend.emoi_image_studio import init as jobs; "
                "p=os.environ['RELAY_DB']; init(p); db=connect(p); jobs(db); db.commit()"],
                cwd=root, check=True)
        with sqlite3.connect(db) as data:
            data.execute("INSERT INTO retention_probe VALUES(?)", ("after-up",))
    sys.exit(0)

if stage == "exec":
    if "sed" in args:
        print(next(line.split('"')[1] for line in (runtime / "sw.js").read_text().splitlines()
                   if line.startswith("const CACHE =")))
        sys.exit(0)

    def fixture_http(request, timeout):
        path = urllib.request.urlparse(request.full_url).path
        if path == "/readyz":
            if new and case == "ready":
                raise HTTPError(request.full_url, 503, "fixture readiness failure", {}, None)
            return io.BytesIO(b'{"ok":true}')
        if not request.headers.get("Authorization"):
            raise HTTPError(request.full_url, 401, "owner required", {}, None)
        if new and case == "business":
            raise HTTPError(request.full_url, 500, "fixture smoke failure", {}, None)
        keys = {"moments":"posts", "jobs":"jobs", "lounge-friends":"friends"}
        field = path.rsplit("/", 1)[-1]
        return io.BytesIO(json.dumps({keys.get(field, field): []}).encode())

    code = sys.stdin.read()
    if "source_digest" in code:
        new = "v94.1" in (runtime / "sw.js").read_text()
        urllib.request.urlopen = fixture_http
        code = code.replace("/app/web/sw.js", str(runtime / "sw.js")).replace(
                            "/app/backend/emoi_image_studio.py", str(runtime / "emoi_image_studio.py"))
    sys.argv = ["-"] + args[args.index("python")+2:]
    exec(compile(code, "fixture-python", "exec"), {"__name__": "__main__"})
'''


def case_run(release, source_repo, baseline, flavor, case):
    with tempfile.TemporaryDirectory(prefix="emoi-v941-fault-") as tmp:
        base = Path(tmp)
        source, live, bin_dir = (base / name for name in ("checkout", "live", "bin"))
        for folder in (source, live, bin_dir):
            folder.mkdir()
        data = subprocess.check_output(["git", "-C", str(source_repo), "archive", baseline])
        archive = base / "base.tar"
        archive.write_bytes(data)
        with tarfile.open(archive) as tar:
            tar.extractall(source, filter="data")
        subprocess.run(["git", "init", "-q", str(source)], check=True)
        for file in (source / "web/sw.js", source / "backend/emoi_image_studio.py"):
            (live / file.name).write_bytes(file.read_bytes())
        (source / "unrelated-local-edit.txt").write_text("must remain")
        uploads = base / "uploads"
        uploads.mkdir()
        (uploads / "old-media.png").write_bytes(b"unchanged")
        script = bin_dir / "docker"
        script.write_text(DOCKER.replace("__PYTHON__", sys.executable))
        script.chmod(0o700)
        db = base / "main.db"
        env = {**os.environ, "PATH": str(bin_dir) + os.pathsep + os.environ["PATH"],
               "EMOI_FAULT_SOURCE": str(source), "EMOI_FAULT_CASE": case,
               "RELAY_DB": str(db), "RELAY_UPLOAD_DIR": str(uploads), "RELAY_SECRET": "fixture-secret",
               "XDG_STATE_HOME": str(base / "state"), "EMOI_DEPLOY_HEALTH_ATTEMPTS": "1",
               "EMOI_DEPLOY_HEALTH_INTERVAL": "0", "EMOI_LOUNGE_KEY": ""}
        subprocess.run([sys.executable, "-c",
            "import os; from backend.emoi_contacts import init,connect; from backend.emoi_image_studio import init as jobs;"
            "p=os.environ['RELAY_DB']; init(p); db=connect(p); jobs(db); db.commit()"],
            cwd=source, env=env, check=True)
        with sqlite3.connect(db) as sql:
            sql.execute("CREATE TABLE retention_probe(note TEXT)")
            sql.execute("INSERT INTO retention_probe VALUES('before')")
            sql.execute("""INSERT INTO emoi_lounge_friends(id,name,url,authorization)
                         VALUES('old', 'Lounge', 'https://lounge.example/mcp', 'v94-raw-backup-token')""")
        check = subprocess.run(["bash", str(release), "--check"], env=env, capture_output=True, text=True)
        assert check.returncode == 0, (case, check.stdout, check.stderr)
        result = subprocess.run(["bash", str(release), "--apply"], env=env, capture_output=True, text=True)
        backup, = (base / "state/emoi-deploy").glob("v94.1-20*")
        assert (backup / "source-before.tar.gz").is_file()
        assert b"v94-raw-backup-token" not in (backup / "emoi.db").read_bytes()
        with tarfile.open(backup / "media-config.tar.gz") as bundle:
            assert bundle.extractfile("uploads/old-media.png").read() == b"unchanged"
        assert (source / "unrelated-local-edit.txt").read_text() == "must remain"
        if case == "success":
            assert result.returncode == 0 and "EMOI_V94_1_READY=YES" in result.stdout, (result.stdout, result.stderr)
            repeat = subprocess.run(["bash", str(release), "--apply"], env=env, capture_output=True, text=True)
            assert repeat.returncode == 0 and "已运行" in repeat.stdout, (repeat.stdout, repeat.stderr)
            assert len(list((base / "state/emoi-deploy").glob("v94.1-20*"))) == 1
            manual = subprocess.run(["bash", str(release), "--rollback", str(backup)], env=env,
                                    capture_output=True, text=True)
            assert manual.returncode == 0 and "EMOI_V94_1_ROLLBACK=YES" in manual.stdout, (manual.stdout, manual.stderr)
        else:
            assert result.returncode != 0 and "EMOI_V94_1_AUTO_ROLLBACK=YES" in result.stderr, (
                result.stdout, result.stderr, (backup / "deploy.log").read_text())
            assert (backup / "candidate-container.log").is_file()
        assert "v94.1" not in (live / "sw.js").read_text()
        assert (source / "web/sw.js").read_bytes() == (live / "sw.js").read_bytes()
        if case != "build":
            assert (base / "used-recovery-image").exists()
        with sqlite3.connect(db) as sql:
            wanted = ["before"] if case in ("build", "start") else ["before", "after-up"]
            assert [r[0] for r in sql.execute("SELECT note FROM retention_probe")] == wanted
            assert sql.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        print("PASS", flavor, case, flush=True)


if __name__ == "__main__":
    script, baseline, glass = sys.argv[1:]
    for flavor, repo, version in (("plain", Path.cwd(), baseline), ("glass", Path(glass).resolve(), "HEAD")):
        for case in ("success", "build", "start", "ready", "migration", "business"):
            case_run(Path(script).resolve(), repo, version, flavor, case)
