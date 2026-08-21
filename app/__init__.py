from __future__ import annotations

import os
from datetime import timedelta

from flask import Flask, redirect, url_for
from sqlalchemy import event
from sqlalchemy.engine import Engine

from .extensions import csrf, db


@event.listens_for(Engine, "connect")
def _enable_sqlite_foreign_keys(connection, _record):
    if connection.__class__.__module__.startswith("sqlite3"):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    database_url = os.getenv("DATABASE_URL", "sqlite:///warehouse_kiosk.sqlite3")
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)

    app.config.from_mapping(
        SECRET_KEY=os.getenv("SESSION_SECRET", "development-only-change-me"),
        SQLALCHEMY_DATABASE_URI=database_url,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        PERMANENT_SESSION_LIFETIME=timedelta(
            seconds=int(os.getenv("DEFAULT_SESSION_TIMEOUT", "28800"))
        ),
        KIOSK_RESET_DELAY=int(os.getenv("KIOSK_RESET_DELAY", "2500")),
        BRAND_NAME=os.getenv("BRAND_NAME", "Warehouse Device Desk"),
        APP_VERSION=os.getenv("APP_VERSION", "development"),
        BACKUP_DIRECTORY=os.getenv("BACKUP_DIRECTORY", os.path.join(app.instance_path, "backups")),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "0").lower() in {"1", "true", "yes"},
    )
    if test_config:
        app.config.update(test_config)

    os.makedirs(app.instance_path, exist_ok=True)
    db.init_app(app)
    csrf.init_app(app)

    from .routes.admin import admin_bp
    from .routes.auth import auth_bp
    from .routes.kiosk import kiosk_bp
    from .routes.main import main_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(kiosk_bp)
    app.register_blueprint(admin_bp)

    @app.get("/favicon.ico")
    def favicon():
        return redirect(url_for("static", filename="favicon.svg"), code=308)

    from .cli import register_commands

    register_commands(app)

    @app.context_processor
    def global_template_values():
        from .services.auth import get_admin_operator

        return {
            "brand_name": app.config["BRAND_NAME"],
            "kiosk_reset_delay": app.config["KIOSK_RESET_DELAY"],
            "admin_operator": get_admin_operator,
        }

    return app
