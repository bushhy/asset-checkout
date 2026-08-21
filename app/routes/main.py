from flask import Blueprint, redirect, render_template, url_for

from ..models import Site

main_bp = Blueprint("main", __name__)


@main_bp.get("/")
def index():
    sites = Site.query.filter_by(active=True).order_by(Site.display_name).all()
    if len(sites) == 1:
        return redirect(url_for("kiosk.kiosk", slug=sites[0].slug))
    return render_template("index.html", sites=sites)


@main_bp.get("/health")
def health():
    return {"status": "ok"}
