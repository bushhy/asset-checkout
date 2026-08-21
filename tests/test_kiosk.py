from app.extensions import db
from app.models import Device, DeviceStatus, Transaction, TransactionAction


def test_site_requires_unlock(client):
    response = client.get("/site/alpha")
    assert response.status_code == 302
    assert "/site/alpha/unlock" in response.location


def test_wrong_password_does_not_unlock(client):
    client.post("/site/alpha/unlock", data={"password": "wrong"})  # pragma: allowlist secret
    assert client.get("/site/alpha").status_code == 302


def test_kiosk_shows_associate_inventory_gauges(client):
    client.post("/site/alpha/unlock", data={"password": "alpha-pass"})  # pragma: allowlist secret
    response = client.get("/site/alpha")
    assert response.status_code == 200
    assert b'aria-label="Available: 1 of 2 devices"' in response.data
    assert b'aria-label="Checked Out: 1 of 2 devices"' in response.data
    assert b'aria-label="Checked Out For 24+ Hours: 0 of 2 devices"' in response.data


def test_available_device_checks_out_and_records_event(app, unlocked_client):
    scan = unlocked_client.post("/api/sites/alpha/scan", json={"barcode": "DEV-001"})
    assert scan.status_code == 200
    assert scan.json["outcome"] == "NEEDS_EMPLOYEE"

    checkout = unlocked_client.post(
        "/api/sites/alpha/checkout", json={"barcode": "DEV-001", "employee_number": "EMP-123"}
    )
    assert checkout.status_code == 200
    assert checkout.json["outcome"] == "CHECKED_OUT"
    assert checkout.json["metrics"]["available"] == 0
    assert checkout.json["metrics"]["checked_out"] == 2
    with app.app_context():
        device = Device.query.filter_by(barcode="DEV-001").one()
        assert device.status == DeviceStatus.CHECKED_OUT
        assert device.current_employee_number == "EMP-123"
        event = Transaction.query.filter_by(device_id=device.id).one()
        assert event.action == TransactionAction.CHECK_OUT
        assert event.employee_number == "EMP-123"


def test_checked_out_device_checks_in_immediately_and_keeps_history(app, unlocked_client):
    response = unlocked_client.post("/api/sites/alpha/scan", json={"barcode": "DEV-002"})
    assert response.status_code == 200
    assert response.json["outcome"] == "CHECKED_IN"
    with app.app_context():
        device = Device.query.filter_by(barcode="DEV-002").one()
        assert device.status == DeviceStatus.AVAILABLE
        assert device.current_employee_number is None
        events = Transaction.query.filter_by(device_id=device.id).order_by(Transaction.id).all()
        assert [event.action for event in events] == [TransactionAction.CHECK_OUT, TransactionAction.CHECK_IN]
        assert all(event.employee_number == "EMP-OLD" for event in events)


def test_device_lookup_is_isolated_by_site(unlocked_client):
    response = unlocked_client.post("/api/sites/alpha/scan", json={"barcode": "DEV-003"})
    assert response.status_code == 422
    assert response.json["outcome"] == "ERROR"


def test_second_checkout_is_rejected(app, unlocked_client):
    unlocked_client.post("/api/sites/alpha/scan", json={"barcode": "DEV-001"})
    first = unlocked_client.post("/api/sites/alpha/checkout", json={"barcode": "DEV-001", "employee_number": "EMP-1"})
    second = unlocked_client.post("/api/sites/alpha/checkout", json={"barcode": "DEV-001", "employee_number": "EMP-2"})
    assert first.status_code == 200
    assert second.status_code == 409
    with app.app_context():
        assert Transaction.query.filter_by(action=TransactionAction.CHECK_OUT, employee_number="EMP-2").count() == 0


def test_site_can_require_employee_on_return(app, unlocked_client):
    from app.models import Site

    with app.app_context():
        site = Site.query.filter_by(slug="alpha").one()
        site.settings = {"require_employee_on_return": True}
        db.session.commit()
    scan = unlocked_client.post("/api/sites/alpha/scan", json={"barcode": "DEV-002"})
    assert scan.json["outcome"] == "NEEDS_RETURN_EMPLOYEE"
    returned = unlocked_client.post(
        "/api/sites/alpha/checkin", json={"barcode": "DEV-002", "employee_number": "EMP-RETURN"}
    )
    assert returned.json["outcome"] == "CHECKED_IN"
    assert returned.json["message"] == "DEV-002 checked in by employee EMP-RETURN."
    with app.app_context():
        event = Transaction.query.filter_by(action=TransactionAction.CHECK_IN).one()
        assert event.employee_number == "EMP-RETURN"
        assert event.metadata_json["returned_by"] == "EMP-RETURN"
        assert event.metadata_json["assigned_employee"] == "EMP-OLD"
