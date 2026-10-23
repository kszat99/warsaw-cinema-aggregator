import os
import sqlite3
from datetime import datetime, timedelta

from cinema_agg.server.backups import backup, retention
from cinema_agg.server.database import migrate
from cinema_agg.server.pilot_health import backup_health


def test_retention_preserves_seven_days_four_older_weeks_and_manual_files(tmp_path):
    base = datetime(2026, 9, 29, 12)
    for offset in range(60):
        for hour in [0, 1]:
            stamp = base - timedelta(days=offset, hours=hour)
            (
                tmp_path / stamp.strftime("managed-backup-%Y%m%dT%H%M%S%f.sqlite3")
            ).touch()
    manual = tmp_path / "backup-pre-migration.sqlite3"
    manual.touch()
    keep, remove = retention(tmp_path)
    assert len(keep) == 11
    assert len(remove) == 109
    assert manual not in remove
    assert len(set(p.name[15:23] for p in keep[:7])) == 7


def test_new_backup_restores_and_failed_source_never_prunes(tmp_path):
    import pytest

    source = tmp_path / "source.sqlite3"
    migrate(source)
    folder = tmp_path / "backups"
    result = backup(source, folder)
    with sqlite3.connect(folder / result["backup"]) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("SELECT count(*) FROM seat_jobs").fetchone()[0] == 0
    previous = set(folder.iterdir())
    with pytest.raises(sqlite3.Error):
        backup(tmp_path / "missing.sqlite3", folder)
    assert set(folder.iterdir()) == previous


def test_latest_backup_is_selected_by_mtime_not_filename(tmp_path):
    older = tmp_path / "backup-zz-manual.sqlite3"
    newer = tmp_path / "backup-20260929T000000.sqlite3"
    migrate(older)
    migrate(newer)
    os.utime(older, (1000, 1000))
    os.utime(newer, (2000, 2000))
    assert backup_health(tmp_path, 2000000)["file"] == newer.name


def test_managed_archive_roundtrip_and_retention_include_compressed_copies(tmp_path):
    import gzip
    from cinema_agg.server.backups import archive_old_managed

    payload = b"historical observation evidence" * 1000
    for day in range(1, 13):
        (tmp_path / f"managed-backup-202610{day:02d}T023000000000.sqlite3").write_bytes(
            payload
        )
    manual = tmp_path / "backup-manual.sqlite3"
    manual.write_bytes(payload)
    result = archive_old_managed(tmp_path)
    assert result["archived_managed_copies"] == 9
    assert len(list(tmp_path.glob("managed-backup-*.sqlite3"))) == 3
    for path in tmp_path.glob("*.gz"):
        with gzip.open(path, "rb") as stream:
            assert stream.read() == payload
    assert manual.read_bytes() == payload
    keep, remove = retention(tmp_path)
    assert len(keep) == 9  # seven recent days plus two older ISO weeks
    assert all(path.suffix == ".gz" for path in remove)
    assert archive_old_managed(tmp_path)["archived_managed_copies"] == 0


def test_archive_failure_preserves_original_and_removes_partial(tmp_path, monkeypatch):
    import pytest
    from cinema_agg.server import backups

    source = tmp_path / "managed-backup-20261001T023000000000.sqlite3"
    source.write_bytes(b"evidence")
    real = backups.hashlib.file_digest
    calls = 0

    def wrong_digest(stream, algorithm):
        nonlocal calls
        calls += 1
        return (
            real(stream, algorithm) if calls == 1 else backups.hashlib.sha256(b"wrong")
        )

    monkeypatch.setattr(backups.hashlib, "file_digest", wrong_digest)
    with pytest.raises(RuntimeError, match="verification failed"):
        backups.archive_old_managed(tmp_path, keep=0)
    assert source.read_bytes() == b"evidence"
    assert list(tmp_path.iterdir()) == [source]
