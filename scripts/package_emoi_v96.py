"""Package a tagged Émoi v96-series source in both themes, with per-file checksums."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--version", choices=("v96", "v96.1"), default="v96")
    args = parser.parse_args()
    output = args.destination.resolve()
    output.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).resolve().parents[1]
    commit = subprocess.check_output(["git", "rev-parse", args.version + "^{commit}"], cwd=source, text=True).strip()
    for theme, name in (("standard", "Standard"), ("clear", "Clear")):
        with tempfile.TemporaryDirectory(prefix="emoi-v96-package-") as directory:
            root = Path(directory) / f"Emoi-{args.version}-{name}"
            root.mkdir()
            with subprocess.Popen(["git", "archive", commit], cwd=source, stdout=subprocess.PIPE) as archive:
                with tarfile.open(fileobj=archive.stdout, mode="r|") as files:
                    files.extractall(root, filter="data")
                if archive.wait():
                    raise RuntimeError(f"Unable to export {args.version}")
            if theme == "clear":
                subprocess.run(["git", "apply", "scripts/themes/emoi-v96-clear.patch"], cwd=root, check=True)
            release = {"version": args.version, "status": "partial", "commit": commit, "theme": theme}
            (root / "RELEASE.json").write_text(json.dumps(release, indent=2) + "\n")
            manifest = []
            for path in sorted(root.rglob("*")):
                if path.is_file():
                    with path.open("rb") as payload:
                        digest = hashlib.file_digest(payload, "sha256").hexdigest()
                    manifest.append(f"{digest}  {path.relative_to(root).as_posix()}\n")
            (root / "RELEASE.sha256").write_text("".join(manifest))
            filename = output / (root.name + ".tar.gz")
            with tarfile.open(filename, "w:gz") as archive:
                archive.add(root, arcname=root.name)
            print(filename)


if __name__ == "__main__":
    main()
