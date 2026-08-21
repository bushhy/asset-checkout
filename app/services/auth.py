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
        return True
    _attempts[key].append(time.monotonic())
    return False


def authenticate_admin(site: Site, password: str) -> bool:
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
        return True
    _attempts[key].append(time.monotonic())
    return False


def site_is_unlocked(slug: str) -> bool:
    return slug in session.get("unlocked_sites", [])


def admin_is_unlocked(slug: str) -> bool:
    return slug in session.get("admin_sites", [])


def site_access_required(view):
    @wraps(view)
    def wrapped(slug: str, *args, **kwargs):
        site = Site.query.filter_by(slug=slug, active=True).first_or_404()
        if not site_is_unlocked(slug):
            if request.path.startswith("/api/"):
                abort(401)
            return redirect(url_for("auth.unlock", slug=slug, next=request.full_path))
        return view(site, *args, **kwargs)

    return wrapped


def admin_access_required(view):
    @wraps(view)
    def wrapped(slug: str, *args, **kwargs):
        site = Site.query.filter_by(slug=slug, active=True).first_or_404()
        if not site_is_unlocked(slug):
            return redirect(url_for("auth.unlock", slug=slug, next=request.full_path))
        if not admin_is_unlocked(slug):
            return redirect(url_for("auth.admin_unlock", slug=slug, next=request.full_path))
        return view(site, *args, **kwargs)

    return wrapped
