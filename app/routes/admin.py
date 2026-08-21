from __future__ import annotations

import csv
import io
from datetime import timedelta

from flask import Blueprint, Response, flash, redirect, render_template, request, url_for
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from ..models import Device, DeviceStatus, Site, Transaction, TransactionAction, utcnow
from ..services.appearance import (
    COLOR_THEMES,
    CONTENT_WIDTHS,
    CORNER_STYLES,
    INTERFACE_DENSITIES,
    KIOSK_LAYOUTS,
    SURFACE_STYLES,
    TYPE_SCALES,
    get_site_appearance,
    validate_site_appearance,
)
from ..services.auth import (
    admin_access_required,
    get_admin_operator,
    invalidate_sessions,
    remove_session_access,
)
from ..services.diagnostics import get_system_diagnostics
from ..services.devices import DeviceOperationError, change_status, normalize_scan
from ..services.metrics import get_site_inventory_metrics, metric_percent

admin_bp = Blueprint("admin", __name__)
FORM_FIELD_LIMIT = 120
NOTES_LIMIT = 4000


def _operator_metadata(site, **values) -> dict:
    return {"operator": get_admin_operator(site), **values}


def _admin_password_matches(site, password: str) -> bool:
    return bool(
        site.admin_credential
        and check_password_hash(site.admin_credential.password_hash, password)
    )


def _bounded_field(value: str, label: str, limit: int = FORM_FIELD_LIMIT) -> str:
    normalized = normalize_scan(value)
    if len(normalized) > limit:
        raise DeviceOperationError(f"{label} must be {limit} characters or fewer.")
    return normalized


def _bounded_notes(value: str) -> str:
    notes = (value or "").strip()
    if len(notes) > NOTES_LIMIT:
        raise DeviceOperationError(f"Notes must be {NOTES_LIMIT} characters or fewer.")
    return notes


def _spreadsheet_safe(value) -> str:
    text = "" if value is None else str(value)
    candidate = text.lstrip(" \t\r\n")
    if candidate.startswith(("=", "+", "-", "@")):
        return f"'{text}"
    return text


@admin_bp.get("/site/<slug>/admin")
@admin_access_required
def dashboard(site):
    recent = db.session.scalars(
        select(Transaction)
        .where(Transaction.site_id == site.id)
        .order_by(Transaction.occurred_at.desc())
        .limit(12)
    ).all()
    counts = get_site_inventory_metrics(site)
    total = max(counts["total"], 1)
    chart_rows = [
        {
            "label": "Total devices available",
            "value": counts["available"],
            "percent": metric_percent(counts["available"], counts["total"]),
            "tone": "available",
        },
        {
            "label": "Total devices checked out",
            "value": counts["checked_out"],
            "percent": metric_percent(counts["checked_out"], counts["total"]),
            "tone": "checked-out",
        },
        {
            "label": f"Devices not checked in for {counts['overdue_hours']} hours",
            "value": counts["overdue"],
            "percent": metric_percent(counts["overdue"], counts["total"]),
            "tone": "overdue",
        },
    ]
    return render_template(
        "admin/dashboard.html",
        site=site,
        counts=counts,
        chart_rows=chart_rows,
        chart_max=total,
        recent=recent,
    )


@admin_bp.get("/site/<slug>/admin/exceptions")
@admin_access_required
def exceptions(site):
    try:
        overdue_hours = max(int((site.settings or {}).get("overdue_hours", 24)), 1)
    except (TypeError, ValueError):
        overdue_hours = 24
    cutoff = utcnow() - timedelta(hours=overdue_hours)
    devices = db.session.scalars(
        select(Device)
        .where(
            Device.site_id == site.id,
            Device.archived_at.is_(None),
            or_(
                Device.status.in_([DeviceStatus.MISSING, DeviceStatus.OUT_OF_SERVICE]),
                and_(
                    Device.status == DeviceStatus.CHECKED_OUT,
                    Device.checked_out_at < cutoff,
                ),
            ),
        )
        .order_by(Device.status, Device.barcode)
    ).all()
    rows = []
    now = utcnow()
    for device in devices:
        checked_out_at = device.checked_out_at
        if checked_out_at and checked_out_at.tzinfo is None:
            checked_out_at = checked_out_at.replace(tzinfo=now.tzinfo)
        rows.append(
            {
                "device": device,
                "is_overdue": device.status == DeviceStatus.CHECKED_OUT,
                "hours_out": int((now - checked_out_at).total_seconds() // 3600)
                if checked_out_at
                else None,
            }
        )
    return render_template(
        "admin/exceptions.html", site=site, rows=rows, overdue_hours=overdue_hours
    )


@admin_bp.get("/site/<slug>/admin/system")
@admin_access_required
def system_status(site):
    return render_template(
        "admin/system.html", site=site, diagnostics=get_system_diagnostics()
    )


@admin_bp.route("/site/<slug>/admin/settings", methods=["GET", "POST"])
@admin_access_required
def settings(site):
    if request.method == "GET":
        return render_template(
            "admin/settings.html",
            site=site,
            appearance=get_site_appearance(site),
            color_themes=COLOR_THEMES,
            content_widths=CONTENT_WIDTHS,
            interface_densities=INTERFACE_DENSITIES,
            corner_styles=CORNER_STYLES,
            type_scales=TYPE_SCALES,
            surface_styles=SURFACE_STYLES,
            kiosk_layouts=KIOSK_LAYOUTS,
        )

    action = request.form.get("action", "")
    if action == "save_site_settings":
        try:
            overdue_hours = int(request.form.get("overdue_hours", "24"))
            if not 1 <= overdue_hours <= 720:
                raise ValueError
        except ValueError:
            flash("Overdue threshold must be between 1 and 720 hours.", "error")
            return redirect(url_for("admin.settings", slug=site.slug))
        values = dict(site.settings or {})
        values["overdue_hours"] = overdue_hours
        values["require_employee_on_return"] = (
            request.form.get("require_employee_on_return") == "1"
        )
        site.settings = values
        db.session.commit()
        flash("Site settings updated.", "success")
        return redirect(url_for("admin.settings", slug=site.slug))

    if action == "save_appearance":
        if request.form.get("reset_appearance") == "1":
            values = dict(site.settings or {})
            values.pop("appearance", None)
            site.settings = values
            db.session.commit()
            flash("Appearance reset to defaults.", "success")
            return redirect(url_for("admin.settings", slug=site.slug))
        try:
            appearance = validate_site_appearance(request.form)
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("admin.settings", slug=site.slug))
        values = dict(site.settings or {})
        values["appearance"] = appearance
        site.settings = values
        db.session.commit()
        flash("Appearance updated.", "success")
        return redirect(url_for("admin.settings", slug=site.slug))

    current_password = request.form.get("current_admin_password", "")
    if not _admin_password_matches(site, current_password):
        flash("Current admin password is incorrect.", "error")
        return redirect(url_for("admin.settings", slug=site.slug))

    if action in {"rotate_kiosk_password", "rotate_admin_password"}:
        new_password = request.form.get("new_password", "")
        confirmation = request.form.get("confirm_password", "")
        if len(new_password) < 8:
            flash("New password must be at least 8 characters.", "error")
            return redirect(url_for("admin.settings", slug=site.slug))
        if new_password != confirmation:
            flash("New password and confirmation do not match.", "error")
            return redirect(url_for("admin.settings", slug=site.slug))

        if action == "rotate_kiosk_password":
            if check_password_hash(site.admin_credential.password_hash, new_password):
                flash("Kiosk password must differ from the admin password.", "error")
                return redirect(url_for("admin.settings", slug=site.slug))
            site.password_hash = generate_password_hash(new_password)
            invalidate_sessions(site, "kiosk")
            db.session.commit()
            remove_session_access(site, "all")
            flash("Kiosk password changed. All kiosk and admin sessions were signed out.", "success")
            return redirect(url_for("auth.unlock", slug=site.slug))

        if check_password_hash(site.password_hash, new_password):
            flash("Admin password must differ from the kiosk password.", "error")
            return redirect(url_for("admin.settings", slug=site.slug))
        site.admin_credential.password_hash = generate_password_hash(new_password)
        invalidate_sessions(site, "admin")
        db.session.commit()
        remove_session_access(site, "admin")
        flash("Admin password changed. All admin sessions were signed out.", "success")
        return redirect(url_for("auth.admin_unlock", slug=site.slug))

    if action == "logout_admin_sessions":
        invalidate_sessions(site, "admin")
        db.session.commit()
        remove_session_access(site, "admin")
        flash("All admin sessions were signed out.", "success")
        return redirect(url_for("auth.admin_unlock", slug=site.slug))

    if action == "logout_all_sessions":
        invalidate_sessions(site, "all")
        db.session.commit()
        remove_session_access(site, "all")
        flash("All kiosk and admin sessions were signed out.", "success")
        return redirect(url_for("auth.unlock", slug=site.slug))

    flash("Choose a valid settings action.", "error")
    return redirect(url_for("admin.settings", slug=site.slug))


@admin_bp.get("/site/<slug>/admin/devices")
@admin_access_required
def devices(site):
    query_text = normalize_scan(request.args.get("q", ""))
    status_text = request.args.get("status", "")
    stmt = select(Device).where(Device.site_id == site.id, Device.archived_at.is_(None))
    if query_text:
        like = f"%{query_text}%"
        stmt = stmt.where(
            or_(
                Device.barcode.ilike(like),
                Device.asset_tag.ilike(like),
                Device.serial_number.ilike(like),
            )
        )
    if status_text in DeviceStatus.__members__:
        stmt = stmt.where(Device.status == DeviceStatus[status_text])
    items = db.session.scalars(stmt.order_by(Device.barcode)).all()
    return render_template(
        "admin/devices.html",
        site=site,
        devices=items,
        query=query_text,
        status_filter=status_text,
        statuses=DeviceStatus,
    )


@admin_bp.route("/site/<slug>/admin/devices/new", methods=["GET", "POST"])
@admin_access_required
def device_new(site):
    if request.method == "POST":
        try:
            barcode = _bounded_field(request.form.get("barcode", ""), "Barcode")
            if not barcode:
                raise DeviceOperationError("Barcode is required.")
            device = Device(
                site=site,
                barcode=barcode,
                asset_tag=_bounded_field(
                    request.form.get("asset_tag", ""), "Asset tag"
                )
                or None,
                serial_number=_bounded_field(
                    request.form.get("serial_number", ""), "Serial number"
                )
                or None,
                device_type=_bounded_field(
                    request.form.get("device_type", ""), "Device type"
                )
                or "Handheld",
                notes=_bounded_notes(request.form.get("notes", "")) or None,
            )
            db.session.add(device)
            db.session.add(
                Transaction(
                    device=device,
                    site=site,
                    action=TransactionAction.ADMIN_CREATE,
                    metadata_json=_operator_metadata(site),
                )
            )
            db.session.commit()
            flash(f"Device {barcode} added.", "success")
            return redirect(url_for("admin.devices", slug=site.slug))
        except (DeviceOperationError, IntegrityError) as exc:
            db.session.rollback()
            message = (
                str(exc)
                if not isinstance(exc, IntegrityError)
                else "That barcode already exists at this site."
            )
            flash(message, "error")
    return render_template("admin/device_form.html", site=site, device=None, sites=Site.query.all())


@admin_bp.route("/site/<slug>/admin/devices/<int:device_id>", methods=["GET", "POST"])
@admin_access_required
def device_edit(site, device_id: int):
    device = Device.query.filter_by(id=device_id, site_id=site.id).first_or_404()
    if request.method == "POST":
        try:
            original_fields = {
                "barcode": device.barcode,
                "asset_tag": device.asset_tag,
                "serial_number": device.serial_number,
                "device_type": device.device_type,
                "notes": device.notes,
            }
            barcode = _bounded_field(request.form.get("barcode", ""), "Barcode")
            if not barcode:
                raise DeviceOperationError("Barcode is required.")
            device.barcode = barcode
            device.asset_tag = (
                _bounded_field(request.form.get("asset_tag", ""), "Asset tag") or None
            )
            device.serial_number = (
                _bounded_field(
                    request.form.get("serial_number", ""), "Serial number"
                )
                or None
            )
            device.device_type = (
                _bounded_field(request.form.get("device_type", ""), "Device type")
                or "Handheld"
            )
            device.notes = _bounded_notes(request.form.get("notes", "")) or None

            target_status = DeviceStatus[request.form.get("status", device.status.name)]
            change_status(device, target_status, site, get_admin_operator(site))

            changed_fields = [
                field for field, old_value in original_fields.items()
                if getattr(device, field) != old_value
            ]
            if changed_fields:
                db.session.add(
                    Transaction(
                        device=device,
                        site_id=site.id,
                        action=TransactionAction.ADMIN_UPDATE,
                        metadata_json=_operator_metadata(
                            site, changed_fields=changed_fields
                        ),
                    )
                )

            target_site_id = int(request.form.get("site_id", site.id))
            if target_site_id != site.id:
                if device.status == DeviceStatus.CHECKED_OUT:
                    raise DeviceOperationError("Check the device in before moving it.")
                target = db.session.get(Site, target_site_id)
                if not target or not target.active:
                    raise DeviceOperationError("Select a valid destination site.")
                db.session.add(
                    Transaction(
                        device=device,
                        site_id=site.id,
                        action=TransactionAction.MOVE_SITE,
                        metadata_json=_operator_metadata(
                            site, from_site=site.slug, to_site=target.slug
                        ),
                    )
                )
                device.site = target
            db.session.commit()
            flash(f"Device {device.barcode} updated.", "success")
            return redirect(url_for("admin.devices", slug=device.site.slug))
        except (DeviceOperationError, KeyError, ValueError, IntegrityError) as exc:
            db.session.rollback()
            message = str(exc) if not isinstance(exc, IntegrityError) else "Barcode already exists at the selected site."
            flash(message, "error")
    return render_template(
        "admin/device_form.html",
        site=site,
        device=device,
        sites=Site.query.filter_by(active=True).order_by(Site.display_name).all(),
        statuses=DeviceStatus,
    )


@admin_bp.post("/site/<slug>/admin/devices/<int:device_id>/archive")
@admin_access_required
def device_archive(site, device_id: int):
    device = Device.query.filter_by(id=device_id, site_id=site.id).first_or_404()
    if device.status == DeviceStatus.CHECKED_OUT:
        flash("Check the device in before archiving it.", "error")
    else:
        device.archived_at = utcnow()
        db.session.add(
            Transaction(
                device=device,
                site_id=site.id,
                action=TransactionAction.ADMIN_ARCHIVE,
                metadata_json=_operator_metadata(site),
            )
        )
        db.session.commit()
        flash(f"Device {device.barcode} archived. Its history was retained.", "success")
    return redirect(url_for("admin.devices", slug=site.slug))


@admin_bp.get("/site/<slug>/admin/devices/<int:device_id>/history")
@admin_access_required
def device_history(site, device_id: int):
    device = Device.query.filter_by(id=device_id, site_id=site.id).first_or_404()
    transactions = db.session.scalars(
        select(Transaction)
        .where(Transaction.device_id == device.id, Transaction.site_id == site.id)
        .order_by(Transaction.occurred_at.desc())
    ).all()
    return render_template(
        "admin/history.html", site=site, device=device, transactions=transactions
    )


@admin_bp.get("/site/<slug>/admin/export.csv")
@admin_access_required
def export_csv(site):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["barcode", "asset_tag", "serial_number", "device_type", "status", "notes"])
    for device in Device.query.filter_by(site_id=site.id, archived_at=None).order_by(Device.barcode):
        writer.writerow(
            [
                _spreadsheet_safe(device.barcode),
                _spreadsheet_safe(device.asset_tag),
                _spreadsheet_safe(device.serial_number),
                _spreadsheet_safe(device.device_type),
                device.status.value,
                _spreadsheet_safe(device.notes),
            ]
        )
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={site.slug}-devices.csv"},
    )


@admin_bp.route("/site/<slug>/admin/import", methods=["GET", "POST"])
@admin_access_required
def import_csv(site):
    if request.method == "GET":
        return render_template("admin/import.html", site=site)
    upload = request.files.get("file")
    if not upload or not upload.filename:
        flash("Choose a CSV file to import.", "error")
        return redirect(url_for("admin.import_csv", slug=site.slug))
    try:
        text = io.TextIOWrapper(upload.stream, encoding="utf-8-sig", newline="")
        reader = csv.DictReader(text)
        required = {"barcode"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise ValueError("CSV must contain a barcode column.")
        existing = set(
            db.session.scalars(select(Device.barcode).where(Device.site_id == site.id)).all()
        )
        added = 0
        for row_number, row in enumerate(reader, start=2):
            barcode = _bounded_field(
                row.get("barcode", ""), f"Row {row_number} barcode"
            )
            if not barcode:
                raise ValueError(f"Row {row_number}: barcode is empty.")
            if barcode in existing:
                raise ValueError(f"Row {row_number}: barcode {barcode} already exists.")
            status_name = (row.get("status") or "AVAILABLE").strip().upper()
            status = DeviceStatus[status_name]
            if status == DeviceStatus.CHECKED_OUT:
                raise ValueError(f"Row {row_number}: CHECKED_OUT devices must be processed through the kiosk.")
            device = Device(
                site=site,
                barcode=barcode,
                asset_tag=_bounded_field(
                    row.get("asset_tag", ""), f"Row {row_number} asset tag"
                )
                or None,
                serial_number=_bounded_field(
                    row.get("serial_number", ""),
                    f"Row {row_number} serial number",
                )
                or None,
                device_type=_bounded_field(
                    row.get("device_type", ""), f"Row {row_number} device type"
                )
                or "Handheld",
                status=status,
                notes=_bounded_notes(row.get("notes", "")) or None,
            )
            db.session.add(device)
            db.session.add(
                Transaction(
                    device=device,
                    site=site,
                    action=TransactionAction.ADMIN_IMPORT,
                    metadata_json=_operator_metadata(
                        site, filename=upload.filename, initial_status=status.value
                    ),
                )
            )
            existing.add(barcode)
            added += 1
        db.session.commit()
        flash(f"Imported {added} devices.", "success")
    except (
        UnicodeDecodeError,
        csv.Error,
        ValueError,
        KeyError,
        IntegrityError,
        DeviceOperationError,
    ) as exc:
        db.session.rollback()
        flash(f"Import failed; no rows were added. {exc}", "error")
        return redirect(url_for("admin.import_csv", slug=site.slug))
    return redirect(url_for("admin.devices", slug=site.slug))


@admin_bp.get("/site/<slug>/admin/import-template.csv")
@admin_access_required
def import_template(site):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["barcode", "asset_tag", "serial_number", "device_type", "status", "notes"])
    writer.writerow(["HH-3001", "ASSET-3001", "SN-EXAMPLE-3001", "Handheld", "AVAILABLE", ""])
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=device-import-template.csv"},
    )
