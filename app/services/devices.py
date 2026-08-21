from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select, update

from ..extensions import db
from ..models import Device, DeviceStatus, Site, Transaction, TransactionAction, utcnow


class DeviceOperationError(ValueError):
    pass


@dataclass(frozen=True)
class KioskResult:
    outcome: str
    message: str
    device: Device


def normalize_scan(value: str) -> str:
    return " ".join((value or "").strip().split())


def get_kiosk_device(site: Site, barcode: str) -> Device:
    barcode = normalize_scan(barcode)
    if not barcode or len(barcode) > 120:
        raise DeviceOperationError("Scan a valid device barcode.")
    device = db.session.scalar(
        select(Device).where(
            Device.site_id == site.id,
            Device.barcode == barcode,
            Device.archived_at.is_(None),
        )
    )
    if not device:
        raise DeviceOperationError(f"Device {barcode} was not found at this site.")
    return device


def inspect_scan(site: Site, barcode: str) -> KioskResult:
    device = get_kiosk_device(site, barcode)
    if device.status == DeviceStatus.AVAILABLE:
        return KioskResult("NEEDS_EMPLOYEE", f"Enter employee number for {device.barcode}.", device)
    if device.status == DeviceStatus.CHECKED_OUT:
        if (site.settings or {}).get("require_employee_on_return", False):
            return KioskResult(
                "NEEDS_RETURN_EMPLOYEE",
                f"Enter the returning employee number for {device.barcode}.",
                device,
            )
        return check_in(site, device.barcode)
    label = device.status.value.replace("_", " ").lower()
    raise DeviceOperationError(f"{device.barcode} is {label}. Ask an administrator for help.")


def check_in(site: Site, barcode: str, returning_employee: str | None = None) -> KioskResult:
    device = db.session.scalar(
        select(Device).where(
            Device.site_id == site.id,
            Device.barcode == normalize_scan(barcode),
            Device.archived_at.is_(None),
        )
    )
    if not device:
        raise DeviceOperationError("Device was not found at this site.")
    if device.status != DeviceStatus.CHECKED_OUT:
        raise DeviceOperationError(f"{device.barcode} is no longer checked out. Scan it again.")
    returned_by = normalize_scan(returning_employee or "") or None
    if (site.settings or {}).get("require_employee_on_return", False) and not returned_by:
        raise DeviceOperationError("Enter a valid returning employee number.")
    if returned_by and len(returned_by) > 80:
        raise DeviceOperationError("Enter a valid returning employee number.")
    assigned_employee = device.current_employee_number
    checkin_employee = returned_by or assigned_employee
    changed = db.session.execute(
        update(Device)
        .where(Device.id == device.id, Device.status == DeviceStatus.CHECKED_OUT)
        .values(
            status=DeviceStatus.AVAILABLE,
            current_employee_number=None,
            checked_out_at=None,
            updated_at=utcnow(),
        )
        .execution_options(synchronize_session=False)
    )
    if changed.rowcount != 1:
        db.session.rollback()
        raise DeviceOperationError(f"{device.barcode} is no longer checked out. Scan it again.")
    db.session.add(
        Transaction(
            device=device,
            site_id=site.id,
            employee_number=checkin_employee,
            action=TransactionAction.CHECK_IN,
            metadata_json=(
                {
                    "returned_by": returned_by,
                    "assigned_employee": assigned_employee,
                }
                if returned_by
                else {}
            ),
        )
    )
    db.session.commit()
    db.session.refresh(device)
    message = (
        f"{device.barcode} checked in by employee {returned_by}."
        if returned_by
        else f"{device.barcode} checked in from employee {assigned_employee}."
    )
    return KioskResult("CHECKED_IN", message, device)


def check_out(site: Site, barcode: str, employee_number: str) -> KioskResult:
    employee_number = normalize_scan(employee_number)
    if not employee_number or len(employee_number) > 80:
        raise DeviceOperationError("Enter a valid employee number.")

    device = db.session.scalar(
        select(Device).where(
            Device.site_id == site.id,
            Device.barcode == normalize_scan(barcode),
            Device.archived_at.is_(None),
        )
    )
    if not device:
        raise DeviceOperationError("Device was not found at this site.")
    if device.status != DeviceStatus.AVAILABLE:
        raise DeviceOperationError(f"{device.barcode} is no longer available. Scan it again.")

    now = utcnow()
    changed = db.session.execute(
        update(Device)
        .where(Device.id == device.id, Device.status == DeviceStatus.AVAILABLE)
        .values(
            status=DeviceStatus.CHECKED_OUT,
            current_employee_number=employee_number,
            checked_out_at=now,
            updated_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    if changed.rowcount != 1:
        db.session.rollback()
        raise DeviceOperationError(f"{device.barcode} is no longer available. Scan it again.")
    db.session.add(
        Transaction(
            device=device,
            site_id=site.id,
            employee_number=employee_number,
            action=TransactionAction.CHECK_OUT,
            occurred_at=now,
        )
    )
    db.session.commit()
    db.session.refresh(device)
    return KioskResult(
        "CHECKED_OUT",
        f"{device.barcode} checked out to employee {employee_number}.",
        device,
    )


def change_status(
    device: Device, new_status: DeviceStatus, site: Site, operator: str | None = None
) -> None:
    old_status = device.status
    if old_status == new_status:
        return
    if old_status == DeviceStatus.CHECKED_OUT:
        raise DeviceOperationError("Check the device in before changing its administrative status.")
    action_map = {
        DeviceStatus.OUT_OF_SERVICE: TransactionAction.MARK_OUT_OF_SERVICE,
        DeviceStatus.MISSING: TransactionAction.MARK_MISSING,
        DeviceStatus.AVAILABLE: TransactionAction.RETURN_TO_SERVICE,
    }
    device.status = new_status
    device.current_employee_number = None
    device.checked_out_at = None
    db.session.add(
        Transaction(
            device=device,
            site_id=site.id,
            action=action_map[new_status],
            metadata_json={
                "previous_status": old_status.value,
                **({"operator": operator} if operator else {}),
            },
        )
    )
