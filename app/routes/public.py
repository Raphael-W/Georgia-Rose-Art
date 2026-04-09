from flask import (
    Blueprint,
    render_template,
    redirect,
    request,
    abort,
    send_from_directory,
    send_file,
    make_response,
    current_app as app,
)
import re
import os
import json
from datetime import datetime

import app.logic as logic
import app.security as security

from app.extensions import csrfProtect, db
from app.models import Photo, Commission

public_bp = Blueprint("public", __name__)


@public_bp.route("/")
def home():
    gallery_photos = logic.get_finished_submission_photos()
    testimonials = logic.get_testimonials()
    return render_template(
        "pages/public/index.html", submission_photos=gallery_photos, testimonials=testimonials
    )


@public_bp.route("/about")
def about():
    return render_template("pages/public/about.html")


@public_bp.route("/contact")
def contact():
    return render_template("pages/public/contact.html")


@public_bp.route("/request")
def request_commission():
    signed_device_id = request.cookies.get("device_id")
    device_id = security.unsign_device_id(signed_device_id)

    try:
        with open(app.config["SETTINGS_FILE"], "r") as file:
            settings = json.load(file)

        alert_settings = settings.get("alert", {})
        show_until = alert_settings.get("show_until")
        if show_until:
            today = datetime.now().strftime("%Y-%m-%d")
            if today >= show_until:
                alert_settings = None

    except:
        alert_settings = None

    return render_template(
        "pages/commissions/request_form.html",
        link_to_admin=security.verify_device_id(device_id),
        commission_price=app.config["DEFAULT_COMMISSION_PRICE"],
        shipping_cost=app.config["SHIPPING_COST"],
        alert=alert_settings,
    )


@public_bp.route("/guide/reference-photo")
def help_reference_photo():
    return render_template("pages/public/help_reference.html")


@public_bp.route("/commission/success")
def commission_success():
    return render_template("pages/commissions/form_success.html")


@public_bp.route("/contact/success")
def contact_success():
    return render_template("pages/public/contact_success.html")


@public_bp.route("/verify/<key>")
def verify_code(key):
    if security.verify_registration_key(key):
        return render_template("register.html")
    else:
        abort(404)


@public_bp.route("/image/<photo_id>")
def serve_commission_photo(photo_id):
    mode = request.args.get("mode", "large")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", photo_id):
        abort(404)

    photo = logic.get_photo(photo_id, True)
    commission = logic.get_commission(photo.commission_id, True)

    if commission.completion_date is None:
        abort(404)

    if (photo.type == "reference") and (commission.selected_reference != photo.id):
        abort(404)

    if os.path.isfile(photo.get_path()):
        if mode in ("thumb", "small", "reduced", "large"):
            response = make_response(send_file(photo.get_thumbnail_path(mode)))
            response.headers["Cache-Control"] = f"public, max-age={60 * 60 * 24 * 365}"
            return response

        if (mode == "pretty") and (photo.type == "submission"):
            print(logic.get_finished_submission_photos())
            return render_template(
                "photo.html",
                photo=photo.get_details(),
                all_photos=logic.get_finished_submission_photos(),
                back_link="/",
                public=True,
                admin_viewing=security.is_device_verified(),
            )

    abort(404)


@public_bp.route("/checkout/<commission_id>")
def checkout(commission_id):
    commission = logic.get_commission(commission_id, True)

    paid_for = commission.is_paid_for()
    if paid_for:
        return render_template("payment/already_paid.html")

    return render_template(
        "payment/checkout.html",
        commission_id=commission_id,
        stripe_public_api_key=app.config["STRIPE_PUBLIC_API_KEY"],
    )


@public_bp.route("/return")
def stripe_return():
    return render_template(
        "payment/return.html",
        checkout_url=f"{app.config['DOMAIN']}/checkout/",
    )


@public_bp.route("/sitemap.xml")
def sitemap():
    xml = render_template("sitemap.xml", images=logic.get_finished_submission_photos())

    response = make_response(xml)
    response.headers["Content-Type"] = "application/xml"
    return response
