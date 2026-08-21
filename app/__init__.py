from __future__ import annotations

import os
from datetime import timedelta

from flask import Flask, redirect, request, url_for
from sqlalchemy import event
from sqlalchemy.engine import Engine
from werkzeug.middleware.proxy_fix import ProxyFix

from .extensions import csrf, db, migrate


INSECURE_SESSION_SECRETS = {
    "",
    "development-only-change-me",
    "replace-with-a-long-random-value",
    "replace-with-at-least-32-random-characters",
}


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
        TRUSTED_PROXY_HOPS=int(os.getenv("TRUSTED_PROXY_HOPS", "0")),
        BRAND_NAME=os.getenv("BRAND_NAME", "Warehouse Device Desk"),
        APP_VERSION=os.getenv("APP_VERSION", "development"),
        MAX_CONTENT_LENGTH=int(os.getenv("MAX_CONTENT_LENGTH", str(2 * 1024 * 1024))),
        BACKUP_DIRECTORY=os.getenv("BACKUP_DIRECTORY", os.path.join(app.instance_path, "backups")),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "1").lower() in {"1", "true", "yes"},
    )
    if test_config:
        app.config.update(test_config)

    secret = str(app.config.get("SECRET_KEY") or "")
    if not app.config.get("TESTING") and (
        secret in INSECURE_SESSION_SECRETS or len(secret) < 32
    ):
        raise RuntimeError(
            "SESSION_SECRET must be a unique random value of at least 32 characters."
        )

    trusted_proxy_hops = int(app.config["TRUSTED_PROXY_HOPS"])
    if trusted_proxy_hops < 0:
        raise RuntimeError("TRUSTED_PROXY_HOPS cannot be negative.")
    if int(app.config["MAX_CONTENT_LENGTH"]) <= 0:
        raise RuntimeError("MAX_CONTENT_LENGTH must be a positive number of bytes.")
    if trusted_proxy_hops:
        app.wsgi_app = ProxyFix(
            app.wsgi_app,
            x_for=trusted_proxy_hops,
            x_proto=1,
            x_host=1,
        )

    os.makedirs(app.instance_path, exist_ok=True)
    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), geolocation=(), microphone=()"
        )
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; base-uri 'self'; connect-src 'self'; "
            "font-src 'self'; form-action 'self'; frame-ancestors 'none'; "
            "img-src 'self' data:; object-src 'none'; script-src 'self'; "
            "style-src 'self' 'unsafe-inline'",
        )
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store, max-age=0"
            response.headers["Pragma"] = "no-cache"
        if app.config["SESSION_COOKIE_SECURE"]:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000"
            )
        return response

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
        from .services.appearance import get_site_appearance
        from .services.auth import get_admin_operator

        return {
            "brand_name": app.config["BRAND_NAME"],
            "kiosk_reset_delay": app.config["KIOSK_RESET_DELAY"],
            "admin_operator": get_admin_operator,
            "site_appearance": get_site_appearance,
        }

    return app
