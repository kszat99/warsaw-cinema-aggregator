"""Validated backups with managed retention; manual copies are protected."""

import argparse
import gzip
import hashlib
import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from .settings import Settings

MANAGED = re.compile(r"managed-backup-(\d{8}T\d{12})\.sqlite3(?:\.gz)?$")
DEPLOYMENT = re.compile(r"backup-pre-update-(\d{8}T\d{6})\.sqlite3(?:\.gz)?$")
BACKUP_WARNING_BYTES = 6 * 1024**3
BACKUP_URGENT_BYTES = 8 * 1024**3
BACKUP_GRACE_MS = 10 * 60_000


def capacity_advisory(total: int, newest_ms: int, now: int) -> dict[str, int | bool]:
    """Allow a new rollback copy to finish compression before advising on size."""
    deferred = (
        BACKUP_WARNING_BYTES < total < BACKUP_URGENT_BYTES
        and 0 <= now - newest_ms < BACKUP_GRACE_MS
    )
    return {
        "backup_budget_bytes": BACKUP_WARNING_BYTES,
        "backup_urgent_bytes": BACKUP_URGENT_BYTES,
        "backup_capacity_deferred": deferred,
        "backup_storage_warning": total > BACKUP_WARNING_BYTES and not deferred,
    }


def deployment_retention(folder: Path) -> tuple[list[Path], list[Path]]:
    """Only timestamped copies created by the guarded deployment tool."""
    rows = []
    for path in folder.iterdir():
        match = DEPLOYMENT.fullmatch(path.name)
        if not match or path.is_symlink() or not path.is_file():
            continue
        try:
            stamp = datetime.strptime(match[1], "%Y%m%dT%H%M%S")
        except ValueError:
            continue
        rows.append((stamp, path))
    rows.sort(reverse=True)
    keep = rows[:3]
    weeks = {stamp.isocalendar()[:2] for stamp, _ in keep}
    older = 0
    for stamp, path in rows[3:]:
        week = stamp.isocalendar()[:2]
        if week not in weeks and older < 4:
            keep.append((stamp, path))
            weeks.add(week)
            older += 1
    return [path for _, path in keep], [
        path for stamp, path in rows if (stamp, path) not in keep
    ]


def candidates(folder: Path) -> list[Path]:
    return [
        p
        for p in folder.glob("*.sqlite3")
        if not p.is_symlink()
        and p.is_file()
        and p.name.startswith(("backup-", "managed-backup-"))
    ]


def retention(folder: Path) -> tuple[list[Path], list[Path]]:
    managed = []
    for path in folder.glob("managed-backup-*.sqlite3*"):
        if path.is_symlink() or not path.is_file():
            continue
        match = MANAGED.fullmatch(path.name)
        if match:
            try:
                stamp = datetime.strptime(match[1], "%Y%m%dT%H%M%S%f")
            except ValueError:
                continue
            managed.append((stamp, path))
    managed.sort(reverse=True)
    keep: list[Path] = []
    days: set[str] = set()
    weeks: set[tuple[int, int]] = set()
    for stamp, path in managed:
        day = stamp.date().isoformat()
        if day not in days and len(days) < 7:
            days.add(day)
            keep.append(path)
    oldest_day = min(days) if days else ""
    for stamp, path in managed:
        week = (stamp.isocalendar().year, stamp.isocalendar().week)
        if (
            stamp.date().isoformat() < oldest_day
            and week not in weeks
            and len(weeks) < 4
        ):
            weeks.add(week)
            keep.append(path)
    return keep, [p for _, p in managed if p not in keep]


def archive_old_rollbacks(folder: Path, keep: int = 3) -> dict[str, int]:
    """Lossless opt-in archive; retain newest rollback copies in their original form."""
    files = sorted(
        (p for p in candidates(folder) if p.name.startswith("backup-")),
        key=lambda p: p.stat().st_mtime_ns,
        reverse=True,
    )
    return _archive_files(files[keep:], "archived_rollback_copies")


def archive_old_managed(folder: Path, keep: int = 3) -> dict[str, int]:
    """Keep three immediately usable managed copies; checksum older archives."""
    files = sorted(
        (p for p in candidates(folder) if MANAGED.fullmatch(p.name)),
        key=lambda p: p.name,
        reverse=True,
    )
    return _archive_files(files[keep:], "archived_managed_copies")


def _archive_files(files: list[Path], result_key: str) -> dict[str, int]:
    archived = saved = 0
    for source in files:
        target = source.with_suffix(source.suffix + ".gz")
        temporary = target.with_suffix(target.suffix + ".partial")
        if target.exists() or temporary.exists():
            raise RuntimeError("Archive already exists; verify it before proceeding")
        try:
            with source.open("rb") as handle:
                original = hashlib.file_digest(handle, "sha256").digest()
            with temporary.open("xb") as raw:
                with gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=6) as output:
                    with source.open("rb") as handle:
                        while block := handle.read(1024 * 1024):
                            output.write(block)
            with gzip.open(temporary, "rb") as handle:
                if hashlib.file_digest(handle, "sha256").digest() != original:
                    raise RuntimeError("Backup archive verification failed")
            temporary.chmod(0o600)
            if hasattr(os, "chown"):
                info = source.stat()
                os.chown(temporary, info.st_uid, info.st_gid)
            temporary.rename(target)
            saved += source.stat().st_size - target.stat().st_size
            source.unlink()  # Only after full uncompressed checksum matches.
            archived += 1
        finally:
            temporary.unlink(missing_ok=True)
    return {result_key: archived, "bytes_saved": saved}


def backup(database: Path, folder: Path) -> dict[str, object]:
    folder.mkdir(parents=True, exist_ok=True)
    name = datetime.now(UTC).strftime("managed-backup-%Y%m%dT%H%M%S%f.sqlite3")
    target = folder / name
    temporary = folder / (name + ".partial")
    # Exclusive reservation prevents overwriting another run's temporary file.
    with temporary.open("xb"):
        pass
    try:
        with closing(
            sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
        ) as src:
            with closing(sqlite3.connect(temporary)) as dst:
                src.backup(dst)
                if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise RuntimeError("Backup validation failed")
                dst.execute("SELECT id FROM seat_observations LIMIT 0")
        temporary.chmod(0o600)
        if getattr(os, "geteuid", lambda: -1)() == 0 and hasattr(os, "chown"):
            info = database.stat()
            os.chown(temporary, info.st_uid, info.st_gid)
        temporary.rename(target)
    finally:
        temporary.unlink(missing_ok=True)
    keep, remove = retention(folder)
    for old in remove:
        old.unlink()  # Exact managed filenames only, after a new valid copy exists.
    archived = archive_old_managed(folder, keep=1)
    return {
        "backup": target.name,
        "retained_managed": len(keep),
        "pruned_managed": len(remove),
        "bytes": target.stat().st_size,
        "archived_managed_copies": archived["archived_managed_copies"],
        "managed_archive_bytes_saved": archived["bytes_saved"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--archive-old-rollback-copies", action="store_true")
    args = parser.parse_args()
    path = args.database or Settings.from_environment().database_path
    result = backup(path, path.parent / "backups")
    if args.archive_old_rollback_copies:
        result.update(archive_old_rollbacks(path.parent / "backups", keep=0))
        # backup() above has already created and integrity-checked a fresh copy.
        retained, retired = deployment_retention(path.parent / "backups")
        reclaimed = sum(old.stat().st_size for old in retired)
        for old in retired:
            old.unlink()
        result.update(
            retained_deployment_copies=len(retained),
            pruned_deployment_copies=len(retired),
            deployment_bytes_reclaimed=reclaimed,
        )
    print(json.dumps(result))


if __name__ == "__main__":
    main()
