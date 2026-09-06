"""Create or verify a runtime ZIP backup, including per-file SHA-256 hashes."""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def verify(path: Path) -> int:
    with ZipFile(path) as archive:
        manifest = json.loads(archive.read("backup-manifest.json"))
        for name, expected in manifest["files"].items():
            digest = hashlib.sha256(archive.read(name)).hexdigest()
            if digest != expected:
                raise ValueError(f"Backup checksum mismatch: {name}")
    return len(manifest["files"])


def backup(root: Path, destination: Path) -> Path:
    destination.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output = destination / f"runtime-{stamp}.zip"
    files = {}
    with ZipFile(output, "x", ZIP_DEFLATED) as archive:
        for folder in ("state", "out_catalogs"):
            for source in sorted((root / folder).rglob("*")):
                if source.is_file() and not source.is_symlink():
                    data = source.read_bytes()
                    name = source.relative_to(root).as_posix()
                    archive.writestr(name, data)
                    files[name] = hashlib.sha256(data).hexdigest()
        archive.writestr("backup-manifest.json", json.dumps({
            "created_at": stamp, "files": files,
            "database_included": False,
            "consistency": "Stop writers before backup for a consistent snapshot.",
        }, indent=2))
    verify(output)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    if args.verify:
        print(f"Verified {verify(args.verify)} files")
    else:
        result = backup(args.root.resolve(), args.destination or args.root / "runtime_backups")
        print(f"Verified backup: {result}")
