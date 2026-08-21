from flask import Blueprint, flash, redirect, render_template, request, url_for

from ..models import Site
from ..services.auth import (
    admin_is_unlocked,
    authenticate_admin,
    authenticate_site,
    is_rate_limited,
    remove_session_access,
    site_access_required,
    site_is_unlocked,
)

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/site/<slug>/unlock", methods=["GET", "POST"])
def unlock(slug: str):
    site = Site.query.filter_by(slug=slug, active=True).first_or_404()
    if site_is_unlocked(site):
        return redirect(url_for("kiosk.kiosk", slug=slug))
    if request.method == "POST":
        if is_rate_limited(site):
            flash("Too many attempts. Wait one minute and try again.", "error")
        elif authenticate_site(site, request.form.get("password", "")):
            return redirect(url_for("kiosk.kiosk", slug=slug))
        else:
            flash("Incorrect site password.", "error")
    return render_template("unlock.html", site=site)


@auth_bp.post("/site/<slug>/lock")
def lock(slug: str):
    site = Site.query.filter_by(slug=slug, active=True).first_or_404()
    remove_session_access(site, "all")
    return redirect(url_for("auth.unlock", slug=slug))


@auth_bp.route("/site/<slug>/admin/unlock", methods=["GET", "POST"])
@site_access_required
def admin_unlock(site):
    if admin_is_unlocked(site):
        return redirect(url_for("admin.dashboard", slug=site.slug))
    if request.method == "POST":
        if is_rate_limited(site, "admin"):
            flash("Too many attempts. Wait one minute and try again.", "error")
        else:
            operator_name = " ".join(request.form.get("operator_name", "").strip().split())
            if not operator_name or len(operator_name) > 80:
                flash("Enter your name or operator ID.", "error")
            elif authenticate_admin(site, request.form.get("password", ""), operator_name):
                return redirect(url_for("admin.dashboard", slug=site.slug))
            else:
                flash("Incorrect admin password.", "error")
    return render_template("admin_unlock.html", site=site)


@auth_bp.post("/site/<slug>/admin/lock")
@site_access_required
def admin_lock(site):
    remove_session_access(site, "admin")
    return redirect(url_for("kiosk.kiosk", slug=site.slug))
