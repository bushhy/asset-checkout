import io
from datetime import timedelta

from app.extensions import db
from app.models import Device, DeviceStatus, Transaction, TransactionAction, utcnow


def test_admin_requires_secondary_password(client):
    client.post("/site/alpha/unlock", data={"password": "alpha-pass"})
    response = client.get("/site/alpha/admin")
    assert response.status_code == 302
    assert "/site/alpha/admin/unlock" in response.location
    wrong = client.post("/site/alpha/admin/unlock", data={"password": "alpha-pass"})
    assert wrong.status_code == 200
    assert b"Incorrect admin password" in wrong.data
    assert client.get("/site/alpha/admin").status_code == 302
    correct = client.post("/site/alpha/admin/unlock", data={"password": "alpha-admin"})
    assert correct.status_code == 302
    assert client.get("/site/alpha/admin").status_code == 200


def test_dashboard_and_search(unlocked_client):
    dashboard = unlocked_client.get("/site/alpha/admin")
    assert dashboard.status_code == 200
    assert b"Site status" in dashboard.data
    assert b"Total devices available" in dashboard.data
    assert b"Total devices checked out" in dashboard.data
    assert b"Devices not checked in for 24 hours" in dashboard.data
    search = unlocked_client.get("/site/alpha/admin/devices?q=SERIAL-1")
    assert b"DEV-001" in search.data
    assert b"DEV-002" not in search.data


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
        assert Transaction.query.filter_by(device_id=device_id, action=TransactionAction.MARK_OUT_OF_SERVICE).one()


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
