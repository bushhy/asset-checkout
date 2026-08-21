from __future__ import annotations

import time
from collections import defaultdict, deque
from functools import wraps

from flask import abort, redirect, request, session, url_for
from werkzeug.security import check_password_hash

from ..models import Site, SiteAdminCredential

_attempts: dict[str, deque[float]] = defaultdict(deque)
MAX_ATTEMPTS = 5
WINDOW_SECONDS = 60


def attempt_key(site: Site, scope: str = "site") -> str:
    return f"{scope}:{site.id}:{request.remote_addr or 'unknown'}"


def is_rate_limited(site: Site, scope: str = "site") -> bool:
    now = time.monotonic()
    bucket = _attempts[attempt_key(site, scope)]
    while bucket and now - bucket[0] > WINDOW_SECONDS:
        bucket.popleft()
    return len(bucket) >= MAX_ATTEMPTS


def _auth_version(site: Site, scope: str) -> int:
    try:
        return int((site.settings or {}).get(f"{scope}_auth_version", 0))
    except (TypeError, ValueError):
        return 0


def _session_map(key: str) -> dict:
    value = session.get(key, {})
    return value if isinstance(value, dict) else {}


def authenticate_site(site: Site, password: str) -> bool:
    key = attempt_key(site)
    if is_rate_limited(site):
        return False
    if check_password_hash(site.password_hash, password):
        _attempts.pop(key, None)
        session.permanent = True
        unlocked = set(session.get("unlocked_sites", []))
        unlocked.add(site.slug)
        session["unlocked_sites"] = sorted(unlocked)
        grants = _session_map("site_grants")
        grants[site.slug] = _auth_version(site, "kiosk")
        session["site_grants"] = grants
        return True
    _attempts[key].append(time.monotonic())
    return False


def authenticate_admin(site: Site, password: str, operator_name: str) -> bool:
    key = attempt_key(site, "admin")
    if is_rate_limited(site, "admin"):
        return False
    credential = SiteAdminCredential.query.filter_by(site_id=site.id).first()
    if credential and check_password_hash(credential.password_hash, password):
        _attempts.pop(key, None)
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
    _attempts[key].append(time.monotonic())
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
