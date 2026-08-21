from app.extensions import db
from app.models import Device, DeviceStatus, Site, Transaction, TransactionAction


def test_demo_reset_runs_once_per_release(app):
    runner = app.test_cli_runner()

    first = runner.invoke(
        args=["reset-demo-data", "--slug", "alpha", "--release", "release-one"]
    )
    assert first.exit_code == 0
    assert "Reset 2 active devices and deleted 1 activity records" in first.output

    with app.app_context():
        devices = Device.query.filter_by(site_id=Site.query.filter_by(slug="alpha").one().id).all()
        assert all(device.status == DeviceStatus.AVAILABLE for device in devices)
        assert all(device.current_employee_number is None for device in devices)
        assert all(device.checked_out_at is None for device in devices)
        assert Transaction.query.count() == 0

        site = Site.query.filter_by(slug="alpha").one()
        device = Device.query.filter_by(site_id=site.id).first()
        device.status = DeviceStatus.MISSING
        db.session.add(
            Transaction(
                device=device,
                site=site,
                action=TransactionAction.MARK_MISSING,
            )
        )
        db.session.commit()

    repeated = runner.invoke(
        args=["reset-demo-data", "--slug", "alpha", "--release", "release-one"]
    )
    assert repeated.exit_code == 0
    assert "already clean" in repeated.output
    with app.app_context():
        assert Device.query.filter_by(status=DeviceStatus.MISSING).count() == 1
        assert Transaction.query.count() == 1

    next_release = runner.invoke(
        args=["reset-demo-data", "--slug", "alpha", "--release", "release-two"]
    )
    assert next_release.exit_code == 0
    with app.app_context():
        assert Device.query.filter_by(status=DeviceStatus.MISSING).count() == 0
        assert Transaction.query.count() == 0
