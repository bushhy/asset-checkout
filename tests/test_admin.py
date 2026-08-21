import io
from datetime import timedelta
from pathlib import Path

from app.extensions import db
from app.models import Device, DeviceStatus, Site, Transaction, TransactionAction, utcnow


def test_admin_requires_secondary_password(client):
    client.post("/site/alpha/unlock", data={"password": "alpha-pass"})  # pragma: allowlist secret
    response = client.get("/site/alpha/admin")
    assert response.status_code == 302
    assert "/site/alpha/admin/unlock" in response.location
    missing_operator = client.post(
        "/site/alpha/admin/unlock", data={"password": "alpha-admin"}  # pragma: allowlist secret
    )
    assert b"Enter your name or operator ID" in missing_operator.data
    wrong = client.post(
        "/site/alpha/admin/unlock",
        data={"operator_name": "Alex", "password": "alpha-pass"},  # pragma: allowlist secret
    )
    assert wrong.status_code == 200
    assert b"Incorrect admin password" in wrong.data
    assert client.get("/site/alpha/admin").status_code == 302
    correct = client.post(
        "/site/alpha/admin/unlock",
        data={"operator_name": "Alex", "password": "alpha-admin"},  # pragma: allowlist secret
    )
    assert correct.status_code == 302
    assert client.get("/site/alpha/admin").status_code == 200


def test_dashboard_and_search(unlocked_client):
    dashboard = unlocked_client.get("/site/alpha/admin")
    assert dashboard.status_code == 200
    assert b"Site status" in dashboard.data
    assert b"Lock admin" in dashboard.data
    assert b"Total devices available" in dashboard.data
    assert b"Total devices checked out" in dashboard.data
    assert b"Devices not checked in for 24 hours" in dashboard.data
    search = unlocked_client.get("/site/alpha/admin/devices?q=SERIAL-1")
    assert b"DEV-001" in search.data
    assert b"DEV-002" not in search.data


def test_favicon_has_a_browser_compatible_fallback(client):
    response = client.get("/favicon.ico", follow_redirects=True)
    assert response.status_code == 200
    assert response.mimetype == "image/svg+xml"


def test_site_settings_update_kiosk_behavior(app, unlocked_client):
    response = unlocked_client.post(
        "/site/alpha/admin/settings",
        data={
            "action": "save_site_settings",
            "overdue_hours": "12",
            "require_employee_on_return": "1",
        },
    )
    assert response.status_code == 302
    with app.app_context():
        site = Site.query.filter_by(slug="alpha").one()
        assert site.settings["overdue_hours"] == 12
        assert site.settings["require_employee_on_return"] is True


def test_site_appearance_is_validated_saved_and_rendered(app, unlocked_client):
    settings_page = unlocked_client.get("/site/alpha/admin/settings")
    assert b'data-color-theme="forest"' in settings_page.data
    assert b'<option value="forest" selected' in settings_page.data

    response = unlocked_client.post(
        "/site/alpha/admin/settings",
        data={
            "action": "save_appearance",
            "color_theme": "custom",
            "content_width": "wide",
            "interface_density": "compact",
            "corner_style": "rounded",
            "type_scale": "large",
            "surface_style": "elevated",
            "kiosk_layout": "split",
            "primary_color": "#5a2f40",
            "accent_color": "#8a5a20",
            "header_color": "#201a1c",
        },
    )
    assert response.status_code == 302
    with app.app_context():
        site = Site.query.filter_by(slug="alpha").one()
        assert site.settings["appearance"] == {
            "color_theme": "custom",
            "content_width": "wide",
            "interface_density": "compact",
            "corner_style": "rounded",
            "type_scale": "large",
            "surface_style": "elevated",
            "kiosk_layout": "split",
            "primary_color": "#5a2f40",
            "accent_color": "#8a5a20",
            "header_color": "#201a1c",
        }

    kiosk = unlocked_client.get("/site/alpha")
    assert b'data-color-theme="custom"' in kiosk.data
    assert b'data-content-width="wide"' in kiosk.data
    assert b'data-interface-density="compact"' in kiosk.data
    assert b'data-corner-style="rounded"' in kiosk.data
    assert b'data-type-scale="large"' in kiosk.data
    assert b'data-surface-style="elevated"' in kiosk.data
    assert b'data-kiosk-layout="split"' in kiosk.data
    assert b"--primary: #5a2f40" in kiosk.data


def test_site_appearance_rejects_unknown_options(app, unlocked_client):
    response = unlocked_client.post(
        "/site/alpha/admin/settings",
        data={
            "action": "save_appearance",
            "color_theme": "custom-css",
            "content_width": "wide",
            "interface_density": "compact",
        },
        follow_redirects=True,
    )
    assert b"Choose a valid design option" in response.data
    with app.app_context():
        site = Site.query.filter_by(slug="alpha").one()
        assert "appearance" not in site.settings


def test_custom_colors_require_readable_contrast(app, unlocked_client):
    response = unlocked_client.post(
        "/site/alpha/admin/settings",
        data={
            "action": "save_appearance",
            "color_theme": "custom",
            "primary_color": "#fefefe",
            "accent_color": "#fefefe",
            "header_color": "#fefefe",
        },
        follow_redirects=True,
    )
    assert b"Primary color needs more contrast" in response.data
    with app.app_context():
        site = Site.query.filter_by(slug="alpha").one()
        assert "appearance" not in site.settings


def test_custom_colors_reject_css_injection(app, unlocked_client):
    response = unlocked_client.post(
        "/site/alpha/admin/settings",
        data={
            "action": "save_appearance",
            "color_theme": "custom",
            "primary_color": "red; background: url(https://example.test)",
            "accent_color": "#8a5a20",
            "header_color": "#201a1c",
        },
        follow_redirects=True,
    )
    assert b"six-digit hexadecimal values" in response.data
    assert b"example.test" not in response.data
    with app.app_context():
        site = Site.query.filter_by(slug="alpha").one()
        assert "appearance" not in site.settings


def test_site_appearance_can_be_reset(app, unlocked_client):
    with app.app_context():
        site = Site.query.filter_by(slug="alpha").one()
        site.settings = {
            **site.settings,
            "appearance": {"color_theme": "graphite"},
        }
        db.session.commit()

    response = unlocked_client.post(
        "/site/alpha/admin/settings",
        data={"action": "save_appearance", "reset_appearance": "1"},
    )
    assert response.status_code == 302
    with app.app_context():
        site = Site.query.filter_by(slug="alpha").one()
        assert "appearance" not in site.settings


def test_password_rotation_invalidates_sessions(client):
    client.post("/site/alpha/unlock", data={"password": "alpha-pass"})  # pragma: allowlist secret
    client.post(
        "/site/alpha/admin/unlock",
        data={"operator_name": "Alex", "password": "alpha-admin"},  # pragma: allowlist secret
    )
    response = client.post(
        "/site/alpha/admin/settings",
        data={
            "action": "rotate_kiosk_password",
            "current_admin_password": "alpha-admin",  # pragma: allowlist secret
            "new_password": "new-kiosk-pass",  # pragma: allowlist secret
            "confirm_password": "new-kiosk-pass",  # pragma: allowlist secret
        },
    )
    assert response.status_code == 302
    assert "/site/alpha/unlock" in response.location
    assert client.post(
        "/site/alpha/unlock", data={"password": "alpha-pass"}  # pragma: allowlist secret
    ).status_code == 200
    assert client.post(
        "/site/alpha/unlock", data={"password": "new-kiosk-pass"}  # pragma: allowlist secret
    ).status_code == 302


def test_admin_password_rotation_requires_new_password(client):
    client.post("/site/alpha/unlock", data={"password": "alpha-pass"})  # pragma: allowlist secret
    client.post(
        "/site/alpha/admin/unlock",
        data={"operator_name": "Alex", "password": "alpha-admin"},  # pragma: allowlist secret
    )
    response = client.post(
        "/site/alpha/admin/settings",
        data={
            "action": "rotate_admin_password",
            "current_admin_password": "alpha-admin",  # pragma: allowlist secret
            "new_password": "new-admin-pass",  # pragma: allowlist secret
            "confirm_password": "new-admin-pass",  # pragma: allowlist secret
        },
    )
    assert "/site/alpha/admin/unlock" in response.location
    old = client.post(
        "/site/alpha/admin/unlock",
        data={"operator_name": "Alex", "password": "alpha-admin"},  # pragma: allowlist secret
    )
    assert old.status_code == 200
    assert b"Incorrect admin password" in old.data
    new = client.post(
        "/site/alpha/admin/unlock",
        data={"operator_name": "Alex", "password": "new-admin-pass"},  # pragma: allowlist secret
    )
    assert new.status_code == 302


def test_exception_queue_and_system_status(app, unlocked_client):
    with app.app_context():
        device = Device.query.filter_by(barcode="DEV-002").one()
        device.checked_out_at = utcnow() - timedelta(hours=25)
        db.session.commit()
    exceptions = unlocked_client.get("/site/alpha/admin/exceptions")
    assert exceptions.status_code == 200
    assert b"DEV-002" in exceptions.data
    assert b"Overdue (24+ hours)" in exceptions.data
    with app.app_context():
        backup_directory = Path(app.config["BACKUP_DIRECTORY"])
        backup_directory.mkdir()
        (backup_directory / "warehouse-20260821.sqlite3").touch()
    system = unlocked_client.get("/site/alpha/admin/system")
    assert system.status_code == 200
    assert b"test-version" in system.data
    assert b"Connected" in system.data
    assert b"warehouse-20260821.sqlite3" in system.data


def test_logout_all_sessions_invalidates_other_clients(app):
    first = app.test_client()
    second = app.test_client()
    for active_client, operator in ((first, "Alex"), (second, "Morgan")):
        active_client.post("/site/alpha/unlock", data={"password": "alpha-pass"})  # pragma: allowlist secret
        active_client.post(
            "/site/alpha/admin/unlock",
            data={"operator_name": operator, "password": "alpha-admin"},  # pragma: allowlist secret
        )
        assert active_client.get("/site/alpha/admin").status_code == 200
    response = first.post(
        "/site/alpha/admin/settings",
        data={
            "action": "logout_all_sessions",
            "current_admin_password": "alpha-admin",  # pragma: allowlist secret
        },
    )
    assert "/site/alpha/unlock" in response.location
    invalidated = second.get("/site/alpha/admin")
    assert invalidated.status_code == 302
    assert "/site/alpha/unlock" in invalidated.location


def test_dashboard_counts_devices_overdue_after_24_hours(app, unlocked_client):
    with app.app_context():
        device = Device.query.filter_by(barcode="DEV-002").one()
        device.checked_out_at = utcnow() - timedelta(hours=25)
        db.session.commit()
    dashboard = unlocked_client.get("/site/alpha/admin")
    assert dashboard.status_code == 200
    assert b'aria-label="Devices not checked in for 24 hours"' in dashboard.data
    assert b'aria-valuenow="1"' in dashboard.data


def test_add_and_archive_device_retains_record(app, unlocked_client):
    added = unlocked_client.post(
        "/site/alpha/admin/devices/new",
        data={"barcode": "DEV-NEW", "asset_tag": "A-NEW", "device_type": "Tablet"},
    )
    assert added.status_code == 302
    with app.app_context():
        device_id = Device.query.filter_by(barcode="DEV-NEW").one().id
    archived = unlocked_client.post(f"/site/alpha/admin/devices/{device_id}/archive")
    assert archived.status_code == 302
    with app.app_context():
        assert db.session.get(Device, device_id).archived_at is not None
        archive_event = Transaction.query.filter_by(
            device_id=device_id, action=TransactionAction.ADMIN_ARCHIVE
        ).one()
        assert archive_event.metadata_json["operator"] == "Test Operator"


def test_status_change_creates_transaction(app, unlocked_client):
    with app.app_context():
        device_id = Device.query.filter_by(barcode="DEV-001").one().id
    response = unlocked_client.post(
        f"/site/alpha/admin/devices/{device_id}",
        data={"barcode": "DEV-001", "device_type": "Handheld", "status": "OUT_OF_SERVICE", "site_id": "1"},
    )
    assert response.status_code == 302
    with app.app_context():
        device = db.session.get(Device, device_id)
        assert device.status == DeviceStatus.OUT_OF_SERVICE
        event = Transaction.query.filter_by(
            device_id=device_id, action=TransactionAction.MARK_OUT_OF_SERVICE
        ).one()
        assert event.metadata_json["operator"] == "Test Operator"


def test_csv_import_is_atomic_on_duplicate(app, unlocked_client):
    payload = b"barcode,asset_tag\nDEV-GOOD,A1\nDEV-001,DUPLICATE\n"
    response = unlocked_client.post(
        "/site/alpha/admin/import",
        data={"file": (io.BytesIO(payload), "devices.csv")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 302
    with app.app_context():
        assert Device.query.filter_by(barcode="DEV-GOOD").first() is None


def test_csv_export(unlocked_client):
    response = unlocked_client.get("/site/alpha/admin/export.csv")
    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    assert b"DEV-001" in response.data


def test_csv_import_page_and_template(unlocked_client):
    page = unlocked_client.get("/site/alpha/admin/import")
    assert page.status_code == 200
    assert b"Import devices" in page.data
    template = unlocked_client.get("/site/alpha/admin/import-template.csv")
    assert template.status_code == 200
    assert b"barcode,asset_tag,serial_number" in template.data


def test_admin_create_and_import_record_operator(app, unlocked_client):
    unlocked_client.post(
        "/site/alpha/admin/devices/new",
        data={"barcode": "DEV-ADMIN", "device_type": "Tablet"},
    )
    payload = b"barcode,device_type\nDEV-IMPORT,Scanner\n"
    unlocked_client.post(
        "/site/alpha/admin/import",
        data={"file": (io.BytesIO(payload), "devices.csv")},
        content_type="multipart/form-data",
    )
    with app.app_context():
        created = Transaction.query.filter_by(
            action=TransactionAction.ADMIN_CREATE
        ).one()
        imported = Transaction.query.filter_by(
            action=TransactionAction.ADMIN_IMPORT
        ).one()
        assert created.metadata_json["operator"] == "Test Operator"
        assert imported.metadata_json["operator"] == "Test Operator"
        assert imported.metadata_json["filename"] == "devices.csv"
