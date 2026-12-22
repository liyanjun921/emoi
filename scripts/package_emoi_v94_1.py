"""Build one CLI release carrying both visual variants of the same repair."""
import argparse
import base64
import gzip
from pathlib import Path
import subprocess


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("baseline", help="Git commit for the standard v94 workspace")
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    repository = Path(__file__).resolve().parents[1]
    patch = subprocess.check_output([
        "git", "diff", "--binary", args.baseline, "--", "backend", "web", "emoi.env.example"
    ], cwd=repository)
    old = b'-const CACHE = "emoi-v94-aions-core";'
    new = b'+const CACHE = "emoi-v94.1-aions-core";'
    if patch.count(old) != 1 or patch.count(new) != 1:
        raise SystemExit("Source diff is missing the expected v94 version transition")
    glass = patch.replace(old, old.replace(b'";', b'-glass";')).replace(new, new.replace(b'";', b'-glass";'))
    payloads = {"plain.patch": patch, "glass.patch": glass,
                "vault.py": (repository / "backend/emoi_lounge_vault.py").read_bytes()}
    shell = (repository / "scripts/deploy_emoi_v94_1.sh").read_text()
    lines = []
    for index, (name, data) in enumerate(payloads.items(), 1):
        marker = f"V941_RELEASE_{index}"
        encoded = base64.encodebytes(gzip.compress(data, mtime=0)).decode("ascii")
        lines.append(f'base64 -d <<\'{marker}\' | gzip -dc > "$scratch/{name}"\n{encoded}{marker}')
    args.destination.write_text(shell.replace("# EMBED_V94_1_PAYLOAD", "\n".join(lines)))
    args.destination.chmod(0o755)


if __name__ == "__main__":
    main()
