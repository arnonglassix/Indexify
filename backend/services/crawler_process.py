"""Run a crawler while holding an OS lock, including after its API parent exits."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import runpy
import sys

from .catalog_storage import atomic_json


@contextmanager
def crawler_lease(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def process_owner(state_root: Path) -> dict:
    path = state_root / "crawler-process.json"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", required=True)
    parser.add_argument("--company", default="")
    parser.add_argument("--output-root", default="")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    state = Path(args.state)
    owner = state / "crawler-process.json"
    try:
        with crawler_lease(state / "crawler-process.lock"):
            atomic_json(owner, {"pid": os.getpid(), "company_id": args.company, "output_root": args.output_root})
            try:
                sys.argv = args.command
                runpy.run_path(args.command[0], run_name="__main__")
            finally:
                owner.unlink(missing_ok=True)
    except BlockingIOError:
        print("Another crawler still holds the process lock", file=sys.stderr)
        return 75
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
