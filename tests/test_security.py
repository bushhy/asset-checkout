import csv
import io

import pytest

from app import create_app
from app.extensions import db
from app.models import AuthAttempt, Device, Site, Transaction, TransactionAction


def test_insecure_session_secret_is_rejected():
    with pytest.raises(RuntimeError, match="SESSION_SECRET"):
        create_app(
            {
                "TESTING": False,
                "SECRET_KEY": "development-only-change-me",  # pragma: allowlist secret
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            }
        )


def test_dynamic_responses_have_security_headers(client):
    response = client.get("/site/alpha/unlock")
    assert response.headers["Cache-Control"] == "no-store, max-age=0"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert response.headers["Strict-Transport-Security"] == "max-age=31536000"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    assert "script-src 'self'" in response.headers["Content-Security-Policy"]
    assert "Secure" in response.headers["Set-Cookie"]
    assert "HttpOnly" in response.headers["Set-Cookie"]
    assert "SameSite=Lax" in response.headers["Set-Cookie"]


def test_request_body_limit_is_enforced(client):
    response = client.post(
        "/site/alpha/unlock",
        data={"password": "x" * (2 * 1024 * 1024)},  # pragma: allowlist secret
    )
    assert response.status_code == 413


def test_login_throttle_is_shared_in_database(app):
    first = app.test_client()
    for _ in range(5):
        response = first.post(
            "/site/alpha/unlock",
            data={"password": "incorrect"},  # pragma: allowlist secret
            environ_base={"REMOTE_ADDR": "192.0.2.10"},
        )
        assert response.status_code == 200

    blocked = app.test_client().post(
        "/site/alpha/unlock",
        data={"password": "alpha-pass"},  # pragma: allowlist secret
        environ_base={"REMOTE_ADDR": "192.0.2.10"},
    )
    assert blocked.status_code == 200
    assert b"Too many attempts" in blocked.data
    with app.app_context():
        assert AuthAttempt.query.count() == 5

    separate_client = app.test_client().post(
        "/site/alpha/unlock",
        data={"password": "alpha-pass"},  # pragma: allowlist secret
        environ_base={"REMOTE_ADDR": "192.0.2.11"},
    )
    assert separate_client.status_code == 302


def test_device_history_does_not_cross_site_boundaries(app, unlocked_client):
    with app.app_context():
        alpha = Site.query.filter_by(slug="alpha").one()
        beta = Site.query.filter_by(slug="beta").one()
        device = Device.query.filter_by(barcode="DEV-003").one()
        db.session.add_all(
            [
                Transaction(
                    device=device,
                    site=alpha,
                    employee_number="ALPHA-PRIVATE",
                    action=TransactionAction.MOVE_SITE,
                ),
                Transaction(
                    device=device,
                    site=beta,
                    employee_number="BETA-PRIVATE",
                    action=TransactionAction.CHECK_OUT,
                ),
            ]
        )
        db.session.commit()
        device_id = device.id

    assert (
        unlocked_client.get(f"/site/alpha/admin/devices/{device_id}/history").status_code
        == 404
    )

    beta_client = app.test_client()
    beta_client.post("/site/beta/unlock", data={"password": "beta-pass"})  # pragma: allowlist secret
    beta_client.post(
        "/site/beta/admin/unlock",
        data={"operator_name": "Beta Operator", "password": "beta-admin"},  # pragma: allowlist secret
    )
    history = beta_client.get(f"/site/beta/admin/devices/{device_id}/history")
    assert history.status_code == 200
    assert b"BETA-PRIVATE" in history.data
    assert b"ALPHA-PRIVATE" not in history.data


def test_csv_export_neutralizes_spreadsheet_formulas(unlocked_client):
    formula = '=HYPERLINK("https://example.invalid","click")'
    created = unlocked_client.post(
        "/site/alpha/admin/devices/new",
        data={"barcode": formula, "device_type": "Handheld"},
    )
    assert created.status_code == 302

    exported = unlocked_client.get("/site/alpha/admin/export.csv")
    rows = list(csv.reader(io.StringIO(exported.get_data(as_text=True))))
    formula_row = next(row for row in rows if "HYPERLINK" in row[0])
    assert formula_row[0].startswith("'=")


def test_csv_import_rejects_oversized_fields_atomically(app, unlocked_client):
    payload = "barcode,device_type\nSAFE-NEW,Handheld\n" + ("X" * 121) + ",Handheld\n"
    response = unlocked_client.post(
        "/site/alpha/admin/import",
        data={"file": (io.BytesIO(payload.encode()), "devices.csv")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 302
    with app.app_context():
        assert Device.query.filter_by(barcode="SAFE-NEW").first() is None
