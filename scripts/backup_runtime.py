"""Create or verify a runtime ZIP backup, including per-file SHA-256 hashes."""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from pathlib import PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile


def verify(path: Path) -> int:
    with ZipFile(path) as archive:
        names = set()
        for info in archive.infolist():
            name = info.filename
            parts = PurePosixPath(name).parts
            if (name.startswith('/') or '\\' in name or ':' in name or '..' in parts
                    or not parts or name.casefold() in names
                    or any(part.rstrip(' .') != part for part in parts)
                    or (info.external_attr >> 16) & 0o170000 == 0o120000):
                raise ValueError('Unsafe archive member')
            names.add(name.casefold())
        manifest = json.loads(archive.read("backup-manifest.json"))
        actual = {info.filename for info in archive.infolist() if not info.is_dir() and info.filename != 'backup-manifest.json'}
        if actual != set(manifest['files']):
            raise ValueError('Archive files do not match the manifest')
        for name, expected in manifest["files"].items():
            with archive.open(name) as source:
                digest = hashlib.file_digest(source, 'sha256').hexdigest()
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


def restore(path: Path, destination: Path) -> int:
    """Restore only into a new/empty directory, never over the live catalog."""
    count = verify(path)
    target = destination.resolve()
    if target.exists() and any(target.iterdir()):
        raise ValueError("Restore destination must be empty")
    with ZipFile(path) as archive:
        members = []
        for info in archive.infolist():
            candidate = (target / info.filename).resolve()
            if not candidate.is_relative_to(target) or ":" in info.filename or (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("Unsafe archive member")
            members.append((info, candidate))
        target.mkdir(parents=True, exist_ok=True)
        for info, candidate in members:
            if info.is_dir():
                candidate.mkdir(parents=True, exist_ok=True)
            else:
                candidate.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as source, candidate.open("xb") as output:
                    import shutil
                    shutil.copyfileobj(source, output)
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--verify", type=Path)
    parser.add_argument("--restore", type=Path)
    args = parser.parse_args()
    if args.restore:
        if not args.destination:
            parser.error("--restore requires --destination pointing to an empty directory")
        print(f"Restored {restore(args.restore, args.destination)} verified files")
    elif args.verify:
        print(f"Verified {verify(args.verify)} files")
    else:
        result = backup(args.root.resolve(), args.destination or args.root / "runtime_backups")
        print(f"Verified backup: {result}")
