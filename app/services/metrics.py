from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select

from ..extensions import db
from ..models import Device, DeviceStatus, Site, utcnow


def get_site_inventory_metrics(site: Site) -> dict[str, int]:
    rows = db.session.execute(
        select(Device.status, func.count(Device.id))
        .where(Device.site_id == site.id, Device.archived_at.is_(None))
        .group_by(Device.status)
    ).all()
    values = {status.value: count for status, count in rows}
    try:
        overdue_hours = max(int((site.settings or {}).get("overdue_hours", 24)), 1)
    except (TypeError, ValueError):
        overdue_hours = 24
    overdue = db.session.scalar(
        select(func.count(Device.id)).where(
            Device.site_id == site.id,
            Device.archived_at.is_(None),
            Device.status == DeviceStatus.CHECKED_OUT,
            Device.checked_out_at < utcnow() - timedelta(hours=overdue_hours),
        )
    )
    return {
        "total": sum(values.values()),
        "available": values.get(DeviceStatus.AVAILABLE.value, 0),
        "checked_out": values.get(DeviceStatus.CHECKED_OUT.value, 0),
        "out_of_service": values.get(DeviceStatus.OUT_OF_SERVICE.value, 0),
        "missing": values.get(DeviceStatus.MISSING.value, 0),
        "overdue": overdue or 0,
        "overdue_hours": overdue_hours,
    }


def metric_percent(value: int, total: int) -> float:
    return round(value / max(total, 1) * 100, 1)
