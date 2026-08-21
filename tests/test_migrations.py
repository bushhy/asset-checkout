import pytest
from sqlalchemy import inspect, text
from werkzeug.security import generate_password_hash

from app import create_app
from app.extensions import db
from app.models import AuthAttempt, Site


def _migration_app(database):
    return create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{database.as_posix()}",
            "SECRET_KEY": "migration-test-secret",  # pragma: allowlist secret
            "SESSION_COOKIE_SECURE": False,
        }
    )


def test_migrate_db_builds_a_fresh_database(tmp_path):
    app = _migration_app(tmp_path / "fresh.sqlite3")
    runner = app.test_cli_runner()

    result = runner.invoke(args=["migrate-db"])

    assert result.exit_code == 0, result.output
    assert "Database migrations are current." in result.output
    with app.app_context():
        tables = set(inspect(db.engine).get_table_names())
        assert {
            "alembic_version",
            "auth_attempts",
            "devices",
            "site_admin_credentials",
            "sites",
            "transactions",
        }.issubset(tables)
        assert db.session.scalar(text("SELECT version_num FROM alembic_version")) == (
            "0002_auth_attempts"
        )
    check = runner.invoke(args=["db", "check"])
    assert check.exit_code == 0, check.output


def test_latest_migration_can_downgrade_and_upgrade(tmp_path):
    app = _migration_app(tmp_path / "round_trip.sqlite3")
    runner = app.test_cli_runner()
    assert runner.invoke(args=["migrate-db"]).exit_code == 0

    downgrade = runner.invoke(args=["db", "downgrade", "0001_baseline"])
    assert downgrade.exit_code == 0, downgrade.output
    with app.app_context():
        assert "auth_attempts" not in inspect(db.engine).get_table_names()

    upgrade = runner.invoke(args=["db", "upgrade"])
    assert upgrade.exit_code == 0, upgrade.output
    with app.app_context():
        assert "auth_attempts" in inspect(db.engine).get_table_names()


@pytest.mark.parametrize("already_has_auth_attempts", [False, True])
def test_migrate_db_adopts_existing_database_without_data_loss(
    tmp_path, already_has_auth_attempts
):
    app = _migration_app(tmp_path / "legacy.sqlite3")
    with app.app_context():
        db.create_all()
        if not already_has_auth_attempts:
            AuthAttempt.__table__.drop(db.engine)
        db.session.add(
            Site(
                slug="preserved",
                display_name="Preserved Site",
                password_hash=generate_password_hash("preserved-pass"),  # pragma: allowlist secret
            )
        )
        db.session.commit()

    result = app.test_cli_runner().invoke(args=["migrate-db"])

    assert result.exit_code == 0, result.output
    with app.app_context():
        assert Site.query.filter_by(slug="preserved").one().display_name == (
            "Preserved Site"
        )
        assert "auth_attempts" in inspect(db.engine).get_table_names()
        assert db.session.scalar(text("SELECT version_num FROM alembic_version")) == (
            "0002_auth_attempts"
        )


def test_migrate_db_refuses_an_unknown_partial_schema(tmp_path):
    app = _migration_app(tmp_path / "drifted.sqlite3")
    with app.app_context():
        db.session.execute(text("CREATE TABLE sites (id INTEGER PRIMARY KEY)"))
        db.session.commit()

    result = app.test_cli_runner().invoke(args=["migrate-db"])

    assert result.exit_code != 0
    assert "does not match a supported pre-migration schema" in result.output
    with app.app_context():
        assert "alembic_version" not in inspect(db.engine).get_table_names()
