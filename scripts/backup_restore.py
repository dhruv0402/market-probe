#!/usr/bin/env python3
"""
MarketProbe SQLite Backup & Restore Verification Script.
Creates an online backup via sqlite3.backup(), restores into a temp file,
and verifies row counts match across core tables.
"""

import os
import shutil
import sqlite3
import tempfile
from datetime import datetime, timezone

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.environ.get("MARKETPROBE_DB_PATH", os.path.join(PROJECT_ROOT, "data", "marketprobe.db"))
BACKUP_DIR = os.path.join(PROJECT_ROOT, "data", "backups")
CORE_TABLES = ("recommendations", "influencers", "nse_equities")


def _counts(path: str) -> dict:
    conn = sqlite3.connect(path)
    try:
        return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in CORE_TABLES}
    finally:
        conn.close()


def run_backup_and_verify_restore() -> dict:
    os.makedirs(BACKUP_DIR, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_path = os.path.join(BACKUP_DIR, f"marketprobe_{ts}.db")

    src = sqlite3.connect(DB_PATH)
    dst = sqlite3.connect(backup_path)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()

    src_counts = _counts(DB_PATH)
    bak_counts = _counts(backup_path)
    assert src_counts == bak_counts, f"Backup mismatch: {src_counts} != {bak_counts}"

    # Verify restore into an isolated temp directory
    tmp_dir = tempfile.mkdtemp(prefix="mp_restore_test_")
    try:
        restored_path = os.path.join(tmp_dir, "restored.db")
        shutil.copy2(backup_path, restored_path)
        restored_counts = _counts(restored_path)
        assert restored_counts == src_counts, f"Restore mismatch: {restored_counts} != {src_counts}"
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    return {
        "backup_path": backup_path,
        "size_bytes": os.path.getsize(backup_path),
        "verified_counts": restored_counts,
        "restore_verified": True,
    }


if __name__ == "__main__":
    print(run_backup_and_verify_restore())
