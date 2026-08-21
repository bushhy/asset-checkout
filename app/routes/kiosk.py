from flask import Blueprint, jsonify, render_template, request

from ..services.auth import site_access_required
from ..services.devices import DeviceOperationError, check_in, check_out, inspect_scan
from ..services.metrics import get_site_inventory_metrics, metric_percent

kiosk_bp = Blueprint("kiosk", __name__)


@kiosk_bp.get("/site/<slug>")
@site_access_required
def kiosk(site):
    metrics = get_site_inventory_metrics(site)
    gauges = [
        {"key": "available", "label": "Available", "value": metrics["available"], "tone": "available"},
        {"key": "checked_out", "label": "Checked Out", "value": metrics["checked_out"], "tone": "checked-out"},
        {"key": "overdue", "label": f"Checked Out For {metrics['overdue_hours']}+ Hours", "value": metrics["overdue"], "tone": "overdue"},
    ]
    for gauge in gauges:
        gauge["percent"] = metric_percent(gauge["value"], metrics["total"])
    return render_template("kiosk.html", site=site, metrics=metrics, gauges=gauges)


def _kiosk_payload(site, result):
    return {
        "outcome": result.outcome,
        "message": result.message,
        "barcode": result.device.barcode,
        "employee_number": result.device.current_employee_number,
        "metrics": get_site_inventory_metrics(site),
    }


@kiosk_bp.post("/api/sites/<slug>/scan")
@site_access_required
def scan(site):
    try:
        result = inspect_scan(site, (request.get_json(silent=True) or {}).get("barcode", ""))
        return jsonify(_kiosk_payload(site, result))
    except DeviceOperationError as exc:
        return jsonify(outcome="ERROR", message=str(exc)), 422


@kiosk_bp.post("/api/sites/<slug>/checkout")
@site_access_required
def checkout(site):
    data = request.get_json(silent=True) or {}
    try:
        result = check_out(site, data.get("barcode", ""), data.get("employee_number", ""))
        return jsonify(_kiosk_payload(site, result))
    except DeviceOperationError as exc:
        return jsonify(outcome="ERROR", message=str(exc)), 409


@kiosk_bp.post("/api/sites/<slug>/checkin")
@site_access_required
def checkin(site):
    data = request.get_json(silent=True) or {}
    try:
        result = check_in(site, data.get("barcode", ""), data.get("employee_number", ""))
        return jsonify(_kiosk_payload(site, result))
    except DeviceOperationError as exc:
        return jsonify(outcome="ERROR", message=str(exc)), 409
