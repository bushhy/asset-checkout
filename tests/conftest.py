import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from app.extensions import db
from app.models import Device, DeviceStatus, Site, SiteAdminCredential, Transaction, TransactionAction, utcnow


@pytest.fixture()
def app(tmp_path):
    database = tmp_path / "test.sqlite3"
    app = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{database.as_posix()}",
            "SECRET_KEY": "test-secret",  # pragma: allowlist secret
            "APP_VERSION": "test-version",
            "BACKUP_DIRECTORY": str(tmp_path / "backups"),
            "MAX_CONTENT_LENGTH": 2 * 1024 * 1024,
            "SESSION_COOKIE_SECURE": True,
        }
    )
    with app.app_context():
        db.create_all()
        alpha = Site(slug="alpha", display_name="Alpha Site", password_hash=generate_password_hash("alpha-pass"))  # pragma: allowlist secret
        beta = Site(slug="beta", display_name="Beta Site", password_hash=generate_password_hash("beta-pass"))  # pragma: allowlist secret
        alpha.admin_credential = SiteAdminCredential(password_hash=generate_password_hash("alpha-admin"))  # pragma: allowlist secret
        beta.admin_credential = SiteAdminCredential(password_hash=generate_password_hash("beta-admin"))  # pragma: allowlist secret
        db.session.add_all([alpha, beta])
        db.session.flush()
        available = Device(site=alpha, barcode="DEV-001", asset_tag="ASSET-1", serial_number="SERIAL-1")
        checked_out = Device(
            site=alpha,
            barcode="DEV-002",
            status=DeviceStatus.CHECKED_OUT,
            current_employee_number="EMP-OLD",
            checked_out_at=utcnow(),
        )
        other_site = Device(site=beta, barcode="DEV-003")
        db.session.add_all([available, checked_out, other_site])
        db.session.flush()
        db.session.add(Transaction(device=checked_out, site=alpha, employee_number="EMP-OLD", action=TransactionAction.CHECK_OUT))
        db.session.commit()
    yield app


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def unlocked_client(client):
    response = client.post("/site/alpha/unlock", data={"password": "alpha-pass"})  # pragma: allowlist secret
    assert response.status_code == 302
    response = client.post(
        "/site/alpha/admin/unlock",
        data={"operator_name": "Test Operator", "password": "alpha-admin"},  # pragma: allowlist secret
    )
    assert response.status_code == 302
    return client
