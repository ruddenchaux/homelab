"""Materialize projected Secret symlinks and take online SQLite snapshots."""
from pathlib import Path
import os
import shutil
import sqlite3
import tempfile


def snapshot(path, target):
    try:
        with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as source:
            with sqlite3.connect(target) as dest:
                source.backup(dest, pages=512)
        return
    except sqlite3.OperationalError as error:
        if error.sqlite_errorcode != sqlite3.SQLITE_CANTOPEN:
            raise

    # A closed WAL database can require creation of -shm even for a
    # read-only connection. Recover a stable copy on writable scratch.
    files = [Path(str(path) + suffix) for suffix in ("", "-wal", "-journal")]

    def versions():
        return {f: (s.st_ino, s.st_size, s.st_mtime_ns)
                for f in files if f.exists() and (s := f.stat())}

    with tempfile.TemporaryDirectory(dir="/stage") as tmp:
        before = versions()
        for f in before:
            shutil.copyfile(f, Path(tmp) / f.name)
        if before != versions():
            raise RuntimeError(f"Database changed during staging: {path}")
        with sqlite3.connect(Path(tmp) / path.name) as source:
            if source.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise RuntimeError(f"Invalid staged database: {path}")
            with sqlite3.connect(target) as dest:
                source.backup(dest)


os.umask(0o077)
stage = Path("/stage")
for secret in Path("/credentials").iterdir():
    target = stage / "secrets" / secret.name
    target.mkdir(parents=True)
    for item in secret.iterdir():
        if not item.name.startswith("..") and item.is_file():
            shutil.copyfile(item, target / item.name)

# Only walk claims which contain embedded databases. Skip the originals,
# including WAL sidecars, when Restic later walks the same read-only mounts.
with (stage / "exclude").open("w") as excludes:
    if os.environ["SOURCE"] in ("home-assistant", "media"):
        for path in Path("/claims").rglob("*"):
            if path.suffix.lower() not in (".db", ".sqlite", ".sqlite3"):
                continue
            if path.is_symlink() or not path.is_file():
                continue
            with path.open("rb") as f:
                if f.read(16) != b"SQLite format 3\0":
                    continue
            target = stage / "sqlite" / path.relative_to("/claims")
            target.parent.mkdir(parents=True, exist_ok=True)
            snapshot(path, target)
            for suffix in ("", "-wal", "-shm", "-journal"):
                print(str(path) + suffix, file=excludes)
