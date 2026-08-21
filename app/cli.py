from __future__ import annotations

import re

import click
from flask import Flask
from flask_migrate import stamp, upgrade
from sqlalchemy import inspect
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db
from .models import Device, DeviceStatus, Site, SiteAdminCredential, Transaction

SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
LEGACY_BASELINE_REVISION = "0001_baseline"
LEGACY_AUTH_REVISION = "0002_auth_attempts"
LEGACY_TABLE_COLUMNS = {
    "sites": {
        "id",
        "slug",
        "display_name",
        "password_hash",
        "settings",
        "active",
        "created_at",
        "updated_at",
    },
    "site_admin_credentials": {
        "site_id",
        "password_hash",
        "created_at",
        "updated_at",
    },
    "devices": {
        "id",
        "barcode",
        "asset_tag",
        "serial_number",
        "device_type",
        "site_id",
        "status",
        "current_employee_number",
        "checked_out_at",
        "created_at",
        "updated_at",
        "notes",
        "archived_at",
    },
    "transactions": {
        "id",
        "device_id",
        "site_id",
        "employee_number",
        "action",
        "occurred_at",
        "metadata",
    },
}
LEGACY_REQUIRED_INDEXES = {
    "sites": {"ix_sites_slug"},
    "devices": {
        "ix_devices_asset_tag",
        "ix_devices_serial_number",
        "ix_devices_site_id",
    },
    "transactions": {
        "ix_transactions_device_id",
        "ix_transactions_site_id",
        "ix_transactions_site_time",
    },
}
AUTH_ATTEMPT_COLUMNS = {"id", "key_hash", "attempted_at"}


def _validate_legacy_schema(inspector, table_names: set[str]) -> bool:
    errors = []
    for table, expected_columns in LEGACY_TABLE_COLUMNS.items():
        if table not in table_names:
            errors.append(f"missing table {table}")
            continue
        actual_columns = {column["name"] for column in inspector.get_columns(table)}
        missing_columns = expected_columns - actual_columns
        if missing_columns:
            errors.append(
                f"{table} missing columns {', '.join(sorted(missing_columns))}"
            )

    for table, expected_indexes in LEGACY_REQUIRED_INDEXES.items():
        if table not in table_names:
            continue
        actual_indexes = {index["name"] for index in inspector.get_indexes(table)}
        missing_indexes = expected_indexes - actual_indexes
        if missing_indexes:
            errors.append(
                f"{table} missing indexes {', '.join(sorted(missing_indexes))}"
            )

    has_auth_attempts = "auth_attempts" in table_names
    if has_auth_attempts:
        actual_columns = {
            column["name"] for column in inspector.get_columns("auth_attempts")
        }
        missing_columns = AUTH_ATTEMPT_COLUMNS - actual_columns
        if missing_columns:
            errors.append(
                "auth_attempts missing columns "
                + ", ".join(sorted(missing_columns))
            )
        actual_indexes = {
            index["name"] for index in inspector.get_indexes("auth_attempts")
        }
        if "ix_auth_attempts_key_time" not in actual_indexes:
            errors.append("auth_attempts missing index ix_auth_attempts_key_time")

    if errors:
        raise click.ClickException(
            "Existing database does not match a supported pre-migration schema: "
            + "; ".join(errors)
        )
    return has_auth_attempts


def _migrate_database() -> None:
    inspector = inspect(db.engine)
    table_names = set(inspector.get_table_names())
    application_tables = set(LEGACY_TABLE_COLUMNS) | {"auth_attempts"}

    if "alembic_version" in table_names:
        upgrade()
    elif not (table_names & application_tables):
        upgrade()
    else:
        has_auth_attempts = _validate_legacy_schema(inspector, table_names)
        stamp(
            revision=(
                LEGACY_AUTH_REVISION
                if has_auth_attempts
                else LEGACY_BASELINE_REVISION
            )
        )
        upgrade()

    click.echo("Database migrations are current.")


def register_commands(app: Flask) -> None:
    @app.cli.command("init-db")
    def init_db():
        """Compatibility alias for migrate-db."""
        _migrate_database()

    @app.cli.command("migrate-db")
    def migrate_db():
        """Upgrade a fresh or existing database to the latest revision."""
        _migrate_database()

    @app.cli.command("create-site")
    @click.option("--slug", prompt=True, help="URL-safe identifier, such as north-hub.")
    @click.option("--name", prompt="Display name")
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    @click.option(
        "--admin-password", prompt=True, hide_input=True, confirmation_prompt=True
    )
    def create_site(slug: str, name: str, password: str, admin_password: str):
        """Create a location with a securely hashed kiosk password."""
        slug = slug.strip().lower()
        if not SLUG_PATTERN.fullmatch(slug):
            raise click.ClickException("Slug must use lowercase letters, numbers, and single hyphens.")
        if len(password) < 8:
            raise click.ClickException("Site password must be at least 8 characters.")
        if len(admin_password) < 8:
            raise click.ClickException("Admin password must be at least 8 characters.")
        if password == admin_password:
            raise click.ClickException("Admin password must differ from the kiosk password.")
        if Site.query.filter_by(slug=slug).first():
            raise click.ClickException(f"Site '{slug}' already exists.")
        site = Site(
                slug=slug,
                display_name=name.strip(),
                password_hash=generate_password_hash(password),
                settings={"require_employee_on_return": False, "overdue_hours": 24},
            )
        site.admin_credential = SiteAdminCredential(
            password_hash=generate_password_hash(admin_password)
        )
        db.session.add(site)
        db.session.commit()
        click.echo(f"Created site: /site/{slug}")

    @app.cli.command("set-admin-password")
    @click.option("--slug", prompt=True, help="Existing site slug.")
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def set_admin_password(slug: str, password: str):
        """Set or rotate a location's secondary admin password."""
        site = Site.query.filter_by(slug=slug.strip().lower(), active=True).first()
        if not site:
            raise click.ClickException(f"Active site '{slug}' was not found.")
        if len(password) < 8:
            raise click.ClickException("Admin password must be at least 8 characters.")
        if check_password_hash(site.password_hash, password):
            raise click.ClickException("Admin password must differ from the kiosk password.")
        if site.admin_credential:
            site.admin_credential.password_hash = generate_password_hash(password)
        else:
            site.admin_credential = SiteAdminCredential(
                password_hash=generate_password_hash(password)
            )
        db.session.commit()
        click.echo(f"Admin password updated for {site.display_name}.")

    @app.cli.command("reset-demo-data")
    @click.option("--slug", required=True, help="Demo site slug to reset.")
    @click.option("--release", required=True, help="Unique deployed release identifier.")
    def reset_demo_data(slug: str, release: str):
        """Reset a demo site's active devices and activity once per release."""
        slug = slug.strip().lower()
        release = release.strip()
        if not release:
            raise click.ClickException("Release identifier cannot be empty.")

        site = Site.query.filter_by(slug=slug, active=True).first()
        if not site:
            raise click.ClickException(f"Active site '{slug}' was not found.")

        settings = dict(site.settings or {})
        if settings.get("demo_reset_release") == release:
            click.echo(f"Demo data for {site.display_name} is already clean for {release}.")
            return

        transaction_count = Transaction.query.filter_by(site_id=site.id).delete(
            synchronize_session=False
        )
        device_count = (
            Device.query.filter_by(site_id=site.id, archived_at=None)
            .update(
                {
                    Device.status: DeviceStatus.AVAILABLE,
                    Device.current_employee_number: None,
                    Device.checked_out_at: None,
                },
                synchronize_session=False,
            )
        )
        settings["demo_reset_release"] = release
        site.settings = settings
        db.session.commit()
        click.echo(
            f"Reset {device_count} active devices and deleted {transaction_count} "
            f"activity records for {site.display_name} ({release})."
        )
