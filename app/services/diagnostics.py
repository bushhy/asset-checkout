from __future__ import annotations

import os
import platform
import shutil
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

from flask import current_app
from sqlalchemy import text

from ..extensions import db
from ..models import utcnow

PROCESS_STARTED_AT = utcnow()


def _format_bytes(value: int | None) -> str:
    if value is None:
        return "Unavailable"
    size = float(value)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}"
        size /= 1024
    return "Unavailable"


def _database_size() -> int | None:
    if db.engine.dialect.name != "sqlite":
        return None
    page_count = db.session.scalar(text("PRAGMA page_count"))
    page_size = db.session.scalar(text("PRAGMA page_size"))
    return int(page_count or 0) * int(page_size or 0)


def _latest_backup() -> tuple[str, datetime] | None:
    backup_directory = Path(current_app.config["BACKUP_DIRECTORY"])
    if not backup_directory.exists():
        return None
    candidates = [path for path in backup_directory.glob("*.sqlite3") if path.is_file()]
    if not candidates:
        return None
    latest = max(candidates, key=lambda path: path.stat().st_mtime)
    modified = datetime.fromtimestamp(latest.stat().st_mtime, timezone.utc)
    return latest.name, modified


def get_system_diagnostics() -> dict:
    database_ok = False
    database_error = None
    try:
        database_ok = db.session.scalar(text("SELECT 1")) == 1
    except Exception as exc:  # pragma: no cover - exercised only on infrastructure failure
        database_error = type(exc).__name__
        db.session.rollback()
    database_size = None
    if database_ok:
        try:
            database_size = _database_size()
        except Exception:  # pragma: no cover - exercised only on infrastructure failure
            db.session.rollback()

    disk_target = current_app.config["BACKUP_DIRECTORY"]
    while not os.path.exists(disk_target):
        parent = os.path.dirname(disk_target)
        if not parent or parent == disk_target:
            disk_target = current_app.instance_path
            break
        disk_target = parent
    disk = shutil.disk_usage(disk_target)
    latest_backup = _latest_backup()
    now = utcnow()

    return {
        "app_version": current_app.config["APP_VERSION"],
        "python_version": platform.python_version(),
        "flask_version": version("Flask"),
        "started_at": PROCESS_STARTED_AT,
        "uptime_seconds": max(int((now - PROCESS_STARTED_AT).total_seconds()), 0),
        "database_ok": database_ok,
        "database_error": database_error,
        "database_engine": db.engine.dialect.name,
        "database_size": _format_bytes(database_size),
        "latest_backup_name": latest_backup[0] if latest_backup else None,
        "latest_backup_at": latest_backup[1] if latest_backup else None,
        "disk_total": _format_bytes(disk.total),
        "disk_free": _format_bytes(disk.free),
        "disk_used_percent": round(disk.used / max(disk.total, 1) * 100, 1),
    }
