from __future__ import annotations

from werkzeug.security import generate_password_hash

from app import create_app
from app.extensions import db
from app.models import (
    Device,
    DeviceStatus,
    Site,
    SiteAdminCredential,
    Transaction,
    TransactionAction,
    utcnow,
)


def seed() -> None:
    app = create_app()
    with app.app_context():
        db.create_all()
        if Site.query.first():
            updated = 0
            for slug in ("north-hub", "south-hub"):
                site = Site.query.filter_by(slug=slug).first()
                if site and not site.admin_credential:
                    site.admin_credential = SiteAdminCredential(
                        password_hash=generate_password_hash("admin1234")
                    )
                    updated += 1
            db.session.commit()
            print(f"Database already contains sites; device seed skipped. Added {updated} demo admin credential(s).")
            if updated:
                print("Demo admin password: admin1234")
            return

        north = Site(
            slug="north-hub",
            display_name="North Hub",
            password_hash=generate_password_hash("demo1234"),
            settings={"require_employee_on_return": False, "overdue_hours": 24},
        )
        south = Site(
            slug="south-hub",
            display_name="South Hub",
            password_hash=generate_password_hash("demo5678"),
            settings={"require_employee_on_return": False, "overdue_hours": 24},
        )
        north.admin_credential = SiteAdminCredential(
            password_hash=generate_password_hash("admin1234")
        )
        south.admin_credential = SiteAdminCredential(
            password_hash=generate_password_hash("admin1234")
        )
        db.session.add_all([north, south])
        db.session.flush()
        available = Device(site=north, barcode="HH-1001", asset_tag="ASSET-1001", serial_number="SN-DEMO-1001", device_type="Handheld")
        checked_out = Device(
            site=north,
            barcode="HH-1002",
            asset_tag="ASSET-1002",
            serial_number="SN-DEMO-1002",
            device_type="Handheld",
            status=DeviceStatus.CHECKED_OUT,
            current_employee_number="1002003",
            checked_out_at=utcnow(),
        )
        unavailable = Device(site=north, barcode="HH-1003", device_type="Handheld", status=DeviceStatus.OUT_OF_SERVICE, notes="Demo repair queue")
        south_device = Device(site=south, barcode="HH-2001", asset_tag="ASSET-2001", device_type="Handheld")
        db.session.add_all([available, checked_out, unavailable, south_device])
        db.session.flush()
        db.session.add(
            Transaction(
                device=checked_out,
                site=north,
                employee_number="1002003",
                action=TransactionAction.CHECK_OUT,
                occurred_at=checked_out.checked_out_at,
            )
        )
        db.session.commit()
        print("Demo data created.")
        print("North Hub: /site/north-hub password demo1234")
        print("South Hub: /site/south-hub password demo5678")
        print("Demo admin password for both sites: admin1234")


if __name__ == "__main__":
    seed()
