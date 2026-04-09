import os
import json
import io
import re
import zipfile
from pathlib import Path

from flask import (
    render_template,
    Blueprint,
    abort,
    send_from_directory,
    send_file,
    current_app as app,
    jsonify,
    g,
    request,
    make_response,
)
import app.security as security
import app.logic as logic
from app.models import Photo, Commission, VerifiedDevice, Event

dev_bp = Blueprint("dev", __name__, url_prefix="/dev")


@dev_bp.before_request
def protect_admin():
    status, device_id = security.enforce_admin(dev=True)
    if status > 400:
        abort(status)


@dev_bp.after_request
def admin_refresh_cookie(response):
    if security.is_device_verified():
        security.refresh_device_cookie(response, g.device_id)
    return response


@dev_bp.route("/dashboard")
def dashboard():
    return render_template("pages/dev/dashboard.html")


@dev_bp.route("/devices")
def devices():
    return render_template(
        "pages/dev/device_dashboard.html",
        devices=logic.get_devices(first=g.device_id),
        registration_url=f"{app.config['DOMAIN']}/verify/{app.config['REGISTRATION_KEY']}",
    )


@dev_bp.route("/settings")
def view_settings():
    return render_template(
        "pages/dev/settings.html", accept_new_devices=app.config["ACCEPT_NEW_DEVICES"]
    )


@dev_bp.route("/device/view/<device_id>")
def view_device(device_id):
    device = logic.get_device(device_id, True)

    return render_template(
        "pages/dev/device.html",
        device=device.to_context(),
        commissions=[i.id for i in Commission.query.all()],
        this_device=device_id == g.device_id,
    )


@dev_bp.route("/device/delete/<device_id>")
def delete_device(device_id):
    device = VerifiedDevice.query.filter_by(device_id=device_id).first()
    if not device:
        abort(404)
    device_name = device.label
    if not device_name:
        device_name = "Unnamed Device"

    return render_template(
        "confirm.html",
        title="Remove Device",
        question=f"Are you sure you want to remove {device_name}?",
        no="Keep",
        no_href=f"/dev/device/view/{device_id}",
        yes="Remove",
        yes_href=f"/api/device/delete/{device_id}",
        return_href="/dev/devices",
    )


@dev_bp.route("/events/<device_id>")
def device_events(device_id):
    all_activity = Event.query.filter(Event.actor == device_id).all()

    device_query = VerifiedDevice.query.filter_by(device_id=device_id).first()
    if not device_query:
        abort(404)

    device_name = device_query.label
    if not device_name:
        device_name = device_id

    buffer = io.StringIO()
    buffer.write("Action,Entity,Status,Message,Time,Headers\n")
    for event in all_activity:
        buffer.write(
            f"{event.action},{event.entity},{int(event.success)},{event.message},{event.time},{event.headers}\n"
        )

    binary = io.BytesIO(buffer.getvalue().encode("utf-8"))
    binary.seek(0)
    return send_file(binary, as_attachment=True, download_name=f"{device_name}.csv")


@dev_bp.route("/event/<event_id>")
def view_event(event_id):
    event = Event.query.filter_by(id=event_id).first()
    if not event:
        abort(404)

    event_dict = event.to_dict()
    event_dict["time"] = str(event_dict["time"])

    keep_header = (
        "Host",
        "X-Forwarded-For",
        "Cf-Connecting-Ip",
        "User-Agent",
        "Referer",
        "Accept-Language",
        "Cf-Ipcountry",
    )

    if event_dict["headers"]:
        event_dict["headers"] = json.loads(event_dict["headers"])
        event_dict["headers"] = {
            key: value for key, value in event_dict["headers"].items() if key in keep_header
        }

    response = make_response(json.dumps(event_dict, indent=2))
    response.headers["Content-Type"] = "application/json"

    return response


@dev_bp.route("/logs")
def view_logs():
    new_entries, seen_entries = logic.get_log_entries()

    parsed_new_entries = logic.parse_log_entries(new_entries)
    parsed_seen_entries = logic.parse_log_entries(seen_entries)

    return render_template(
        "pages/dev/logs.html",
        new_entries=parsed_new_entries,
        seen_entries=parsed_seen_entries,
    )


@dev_bp.route("/settings/regenerate-secret-key")
def regenerate_secret_key():
    return render_template(
        "confirm.html",
        title="Regenerate Secret Key",
        question=f"Are you sure you want to regenerate the secret key?",
        subheading="Registered devices will need to re-register",
        no="No",
        no_href=f"/dev/settings",
        yes="Regenerate",
        yes_href="/api/regenerate-secret-key",
    )


@dev_bp.route("/settings/regenerate-registration-key")
def regenerate_registration_key():
    return render_template(
        "confirm.html",
        title="Regenerate Registration Key",
        question=f"Are you sure you want to regenerate the registration key?",
        no="No",
        no_href=f"/dev/settings",
        yes="Regenerate",
        yes_href="/api/regenerate-registration-key",
    )


@dev_bp.route("/logs/clear")
def clear_logs():
    return render_template(
        "confirm.html",
        title="Clear Logs",
        question=f"Are you sure you want to mark the logs as read?",
        no="No",
        no_href=f"/dev/logs",
        yes="Mark as Read",
        yes_href="/api/clear-logs",
    )
