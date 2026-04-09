from itsdangerous import BadSignature, URLSafeTimedSerializer
import secrets

from datetime import datetime, timezone, timedelta
import re
from flask import request, render_template, make_response, current_app as app, g, abort
import requests
from functools import wraps
import hmac
from pathlib import Path
from app.extensions import _get_client_ip

import app.logic as logic
from app.models import VerifiedDevice, db, Event, Commission


def get_device_ip():
    device_ip = _get_client_ip()
    g.device_ip = device_ip
    return device_ip


def get_device_id():
    signed_device_id = request.cookies.get("device_id")
    device_id = None
    if signed_device_id is not None:
        device_id = unsign_device_id(signed_device_id)

    g.device_id = device_id
    return device_id


def is_device_verified():
    if device := logic.get_device(get_device_id()):
        return not device.block
    return False


def is_developer():
    if device := logic.get_device(get_device_id()):
        return is_device_verified() and device.dev
    return False


def enforce_admin(dev=False):
    if not is_device_verified():
        return 404, None

    if dev and not is_developer():
        return 403, None

    return 200, get_device_id()


def refresh_device_cookie(response, device_id):
    renewed_cookie = sign_device_id(device_id)
    response.set_cookie(
        "device_id",
        renewed_cookie,
        max_age=60 * 60 * 24 * 365,
        path="/",
        httponly=True,
        secure=not app.config["LOCAL"],
        samesite="Lax",
    )
    return response


def require_admin(*, dev=False):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped_view(*args, **kwargs):
            status, device_id = enforce_admin(dev)
            if status > 400:
                abort(status)

            response = make_response(view_func(*args, **kwargs))
            return refresh_device_cookie(response, device_id)

        return wrapped_view

    return decorator


def get_serializer(purpose="generic"):
    return URLSafeTimedSerializer(app.config["SECRET_KEY"], salt=purpose)


def verify_registration_key(supplied_key):
    if supplied_key:
        return hmac.compare_digest(app.config["REGISTRATION_KEY"], supplied_key)
    return False


def generate_device_id():
    return secrets.token_urlsafe(32)


def device_exists(device_id):
    return bool(db.session.get(VerifiedDevice, device_id))


def sign_device_id(device_id):
    if device_id is None:
        return None

    signed_device_id = get_serializer(purpose="device-id").dumps(device_id)

    now = datetime.now(timezone.utc).isoformat()
    device = db.session.get(VerifiedDevice, device_id)
    if bool(device):
        device.last_renewed = now
        db.session.commit()

    return signed_device_id


def register_device_id(device_id):
    if device_exists(device_id):
        return

    first_device = VerifiedDevice.query.count() == 0
    new_device = VerifiedDevice(device_id=device_id, dev=first_device)
    db.session.add(new_device)


def unsign_device_id(signed_device_id):
    if signed_device_id is None:
        return None
    try:
        return get_serializer(purpose="device-id").loads(
            signed_device_id, max_age=app.config["DEVICE_ACCESS_TIME"]
        )
    except BadSignature:
        return None


def verify_device_id(supplied_device_id):
    if not supplied_device_id:
        return False
    device = db.session.get(VerifiedDevice, supplied_device_id)
    if device is not None:
        is_blocked = device.block
        return not is_blocked
    return False


def generate_secret_key():
    return secrets.token_hex(48)


def generate_registration_key():
    return secrets.token_hex(32)


def rewrite_env_from_config():
    def wrapped_key(value):
        value = str(app.config[value])
        if value:
            return '"' + value + '"'
        return value

    with open(app.config["ENV_PATH"], "w"):
        pass  # delete values

    with open(app.config["ENV_PATH"], "a") as env:
        for key_type in app.config["ENV_VALUES"].values():
            for env_key in key_type:
                env.write(f"{env_key}={wrapped_key(env_key)}\n")
