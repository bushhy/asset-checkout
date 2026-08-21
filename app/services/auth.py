from __future__ import annotations

import hashlib
import hmac
from datetime import timedelta
from functools import wraps

from flask import abort, current_app, redirect, request, session, url_for
from sqlalchemy import delete, func, select
from werkzeug.security import check_password_hash

from ..extensions import db
from ..models import AuthAttempt, Site, SiteAdminCredential, utcnow

MAX_ATTEMPTS = 5
WINDOW_SECONDS = 60


def attempt_key(site: Site, scope: str = "site") -> str:
    value = f"{scope}:{site.id}:{request.remote_addr or 'unknown'}".encode()
    secret = str(current_app.secret_key).encode()
    return hmac.new(secret, value, hashlib.sha256).hexdigest()


def is_rate_limited(site: Site, scope: str = "site") -> bool:
    cutoff = utcnow() - timedelta(seconds=WINDOW_SECONDS)
    count = db.session.scalar(
        select(func.count())
        .select_from(AuthAttempt)
        .where(
            AuthAttempt.key_hash == attempt_key(site, scope),
            AuthAttempt.attempted_at >= cutoff,
        )
    )
    return int(count or 0) >= MAX_ATTEMPTS


def _record_failed_attempt(site: Site, scope: str) -> None:
    cutoff = utcnow() - timedelta(seconds=WINDOW_SECONDS)
    db.session.execute(delete(AuthAttempt).where(AuthAttempt.attempted_at < cutoff))
    db.session.add(AuthAttempt(key_hash=attempt_key(site, scope)))
    db.session.commit()


def _clear_attempts(site: Site, scope: str) -> None:
    db.session.execute(
        delete(AuthAttempt).where(AuthAttempt.key_hash == attempt_key(site, scope))
    )
    db.session.commit()


def _auth_version(site: Site, scope: str) -> int:
    try:
        return int((site.settings or {}).get(f"{scope}_auth_version", 0))
    except (TypeError, ValueError):
        return 0


def _session_map(key: str) -> dict:
    value = session.get(key, {})
    return value if isinstance(value, dict) else {}


def authenticate_site(site: Site, password: str) -> bool:
    if is_rate_limited(site):
        return False
    if check_password_hash(site.password_hash, password):
        _clear_attempts(site, "site")
        session.permanent = True
        unlocked = set(session.get("unlocked_sites", []))
        unlocked.add(site.slug)
        session["unlocked_sites"] = sorted(unlocked)
        grants = _session_map("site_grants")
        grants[site.slug] = _auth_version(site, "kiosk")
        session["site_grants"] = grants
        return True
    _record_failed_attempt(site, "site")
    return False


def authenticate_admin(site: Site, password: str, operator_name: str) -> bool:
    if is_rate_limited(site, "admin"):
        return False
    credential = SiteAdminCredential.query.filter_by(site_id=site.id).first()
    if credential and check_password_hash(credential.password_hash, password):
        _clear_attempts(site, "admin")
        session.permanent = True
        unlocked = set(session.get("admin_sites", []))
        unlocked.add(site.slug)
        session["admin_sites"] = sorted(unlocked)
        grants = _session_map("admin_grants")
        grants[site.slug] = _auth_version(site, "admin")
        session["admin_grants"] = grants
        operators = _session_map("admin_operators")
        operators[site.slug] = operator_name
        session["admin_operators"] = operators
        return True
    _record_failed_attempt(site, "admin")
    return False


def site_is_unlocked(site: Site) -> bool:
    return (
        site.slug in session.get("unlocked_sites", [])
        and _session_map("site_grants").get(site.slug) == _auth_version(site, "kiosk")
    )


def admin_is_unlocked(site: Site) -> bool:
    return (
        site.slug in session.get("admin_sites", [])
        and _session_map("admin_grants").get(site.slug) == _auth_version(site, "admin")
        and bool(get_admin_operator(site))
    )


def get_admin_operator(site: Site) -> str | None:
    value = _session_map("admin_operators").get(site.slug)
    return value if isinstance(value, str) and value else None


def invalidate_sessions(site: Site, scope: str) -> None:
    settings = dict(site.settings or {})
    if scope in {"kiosk", "all"}:
        settings["kiosk_auth_version"] = _auth_version(site, "kiosk") + 1
    if scope in {"admin", "all"}:
        settings["admin_auth_version"] = _auth_version(site, "admin") + 1
    site.settings = settings


def remove_session_access(site: Site, scope: str) -> None:
    if scope in {"kiosk", "all"}:
        unlocked = set(session.get("unlocked_sites", []))
        unlocked.discard(site.slug)
        session["unlocked_sites"] = sorted(unlocked)
        grants = _session_map("site_grants")
        grants.pop(site.slug, None)
        session["site_grants"] = grants
    if scope in {"admin", "all", "kiosk"}:
        unlocked = set(session.get("admin_sites", []))
        unlocked.discard(site.slug)
        session["admin_sites"] = sorted(unlocked)
        grants = _session_map("admin_grants")
        grants.pop(site.slug, None)
        session["admin_grants"] = grants
        operators = _session_map("admin_operators")
        operators.pop(site.slug, None)
        session["admin_operators"] = operators


def site_access_required(view):
    @wraps(view)
    def wrapped(slug: str, *args, **kwargs):
        site = Site.query.filter_by(slug=slug, active=True).first_or_404()
        if not site_is_unlocked(site):
            if request.path.startswith("/api/"):
                abort(401)
            return redirect(url_for("auth.unlock", slug=slug, next=request.full_path))
        return view(site, *args, **kwargs)

    return wrapped


def admin_access_required(view):
    @wraps(view)
    def wrapped(slug: str, *args, **kwargs):
        site = Site.query.filter_by(slug=slug, active=True).first_or_404()
        if not site_is_unlocked(site):
            return redirect(url_for("auth.unlock", slug=slug, next=request.full_path))
        if not admin_is_unlocked(site):
            return redirect(url_for("auth.admin_unlock", slug=slug, next=request.full_path))
        return view(site, *args, **kwargs)

    return wrapped
