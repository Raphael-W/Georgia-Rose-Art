import os
import json
import io
import zipfile
from pathlib import Path
from datetime import datetime, timedelta, timezone
import re

from flask import (
    Blueprint,
    abort,
    send_from_directory,
    send_file,
    current_app as app,
    render_template,
    g,
    request,
    make_response,
)

import app.security as security
import app.logic as logic
from app.models import db, Photo, Commission, Event

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.before_request
def protect_admin():
    status, device_id = security.enforce_admin()
    if status > 400:
        abort(status)


@admin_bp.after_request
def admin_refresh_cookie(response):
    if security.is_device_verified():
        security.refresh_device_cookie(response, g.device_id)
    return response


@admin_bp.route("/dashboard")
def dashboard():
    all_commissions = logic.get_commissions()
    viewed_commissions = Event.query.filter_by(action="commission.view", actor=g.device_id).all()
    viewed_commissions_ids = [commission.entity for commission in viewed_commissions]
    to_complete = []
    completed = []
    new_commissions = []
    hidden_count = 0
    for commission in all_commissions:
        if not commission.get("completion_date"):
            commission["new"] = commission["id"] not in viewed_commissions_ids
            if commission["new"]:
                new_commissions.append(commission)
            else:
                to_complete.append(commission)
        else:
            completed.append(commission)
            if commission.get("hide", False):
                hidden_count += 1

    new_commissions = sorted(new_commissions, key=lambda c: c["creation_date"])
    to_complete = sorted(to_complete, key=lambda c: c["creation_date"])
    completed = sorted(completed, key=lambda c: c["completion_date"], reverse=True)

    return render_template(
        "pages/admin/dashboard.html",
        to_complete_commissions=new_commissions + to_complete,
        completed_commissions=completed,
        hidden_count=hidden_count,
    )


@admin_bp.route("/tools")
def tools():
    try:
        with open(app.config["SETTINGS_FILE"], "r") as file:
            settings_data = json.load(file)

    except:
        settings_data = None

    return render_template("pages/admin/tools.html", settings=settings_data)


@admin_bp.route("/commission/create")
def create_commission():
    return render_template(
        "pages/commissions/admin_commission.html",
        admin=True,
        readonly=False,
        default_commission_price=app.config["DEFAULT_COMMISSION_PRICE"],
        default_shipping=app.config["SHIPPING_COST"],
    )


@admin_bp.route("/commission/view/<commission_id>")
def view_commission(commission_id):
    commission = logic.get_commission(commission_id, True)

    last_event = Event.query.filter_by(actor=g.device_id).order_by(Event.time.desc()).first()
    if last_event:
        last_event_recent = last_event.time + timedelta(minutes=10) > datetime.now(
            timezone.utc
        ).replace(tzinfo=None)
        if not (
            (last_event.action == "commission.view")
            and (last_event.entity == commission_id)
            and last_event_recent
        ):
            logic.log_event("commission.view", g.device_id, commission_id)

    db.session.commit()

    return render_template(
        "pages/commissions/admin_commission.html",
        data=commission.to_context(),
        submission_photo=commission.get_photo_details("submission", single=True),
        payment_url=f"{app.config['DOMAIN']}/checkout/{commission_id}",
        admin=True,
        readonly=True,
        default_commission_price=app.config["DEFAULT_COMMISSION_PRICE"],
        default_shipping=app.config["SHIPPING_COST"],
        shipping_cost=app.config["SHIPPING_COST"],
    )


@admin_bp.route("/commission/edit/<commission_id>")
def edit_commission(commission_id):
    commission = logic.get_commission(commission_id, True)

    return render_template(
        "pages/commissions/admin_commission.html",
        data=commission.to_context(),
        submission_photo=commission.get_photo_details("submission", single=True),
        payment_url=f"{app.config['DOMAIN']}/payment/{commission_id}",
        admin=True,
        readonly=False,
        default_commission_price=app.config["DEFAULT_COMMISSION_PRICE"],
        default_shipping=app.config["SHIPPING_COST"],
        shipping_cost=app.config["SHIPPING_COST"],
    )


@admin_bp.route("/commission/delete/<commission_id>")
def delete_commission(commission_id):
    commission = logic.get_commission(commission_id, True)

    return render_template(
        "confirm.html",
        title="Delete Commission",
        question=f"Are you sure you want to delete the commission for {commission.get_full_name()}?",
        no="Keep",
        no_href=f"/admin/commission/view/{commission_id}",
        yes="Delete",
        yes_href=f"/api/commission/delete/{commission_id}",
        return_href="/admin/dashboard",
    )


@admin_bp.route("/image/<photo_id>")
def serve_commission_photo(photo_id):
    mode = request.args.get("mode", "large")

    if not re.fullmatch(r"[A-Za-z0-9_-]+", photo_id):
        abort(404)

    photo = logic.get_photo(photo_id, True)

    if os.path.isfile(photo.get_path()):
        if mode in ("thumb", "small", "reduced", "large"):
            response = make_response(send_file(photo.get_thumbnail_path(mode)))

            response.headers["Cache-Control"] = f"public, max-age={60 * 60 * 24 * 365}"
            return response

        elif mode == "original":
            return send_file(photo.get_path())

        elif mode == "pretty":
            commission = logic.get_commission(photo.commission_id)
            all_photos = commission.get_photo_details(photo.type)

            return render_template(
                "photo.html",
                photo=photo.get_details(),
                all_photos=all_photos,
                back_link=f"/admin/commission/view/{commission.id}",
            )

    abort(404)


@admin_bp.route("/zip/<commission_id>")
def zip_commission_photos(commission_id):
    commission = logic.get_commission(commission_id, True)
    client_name = commission.get_full_name()

    all_photos = commission.get_photos("reference")
    if len(all_photos) == 0:
        return "", 204

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zipf:
        for photo in all_photos:
            image_filename = f"{photo.id}.jpg"
            image_path = os.path.join(app.config["REFERENCE_PHOTOS"], image_filename)
            zipf.write(image_path, arcname=image_filename)

    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name=f"{client_name}.zip")
