from pathlib import Path
import json

import pytest
from flask import current_app as app
import io
import zipfile
from PIL import Image
import stripe

from app.security import unsign_device_id, register_device_id
from app.logic import (
    get_commissions,
    create_image_link,
    send_contact_email,
)
from app.extensions import db
from app.models import Commission, VerifiedDevice


# === UTILS ===
def load_pixels(byte_data):
    img = Image.open(io.BytesIO(byte_data)).convert("RGB")
    return img.tobytes()


# === TESTS ===
def test_register_device_unauthorised(client):
    resp = client.post(
        "/api/device/register",
        json={
            "registration_key": "invalid-registration-key",
        },
    )

    assert resp.status_code == 401


def test_register_device_invalid_id(client):
    resp = client.post(
        "/api/device/register",
        json={
            "registration_key": app.config["REGISTRATION_KEY"],
            "device_id": "fake",  # does not exist
        },
    )

    returned_device_id = resp.json.get("device_id")

    assert resp.status_code == 200
    assert returned_device_id != "fake"

    device_id_cookie = client.get_cookie("device_id")
    assert device_id_cookie.same_site == "Lax"
    assert device_id_cookie.http_only

    unsigned_device_id = unsign_device_id(device_id_cookie.value)
    assert unsigned_device_id == returned_device_id


def test_register_device_new_devices_disabled(client):
    app.config["ACCEPT_NEW_DEVICES"] = False
    resp = client.post(
        "/api/device/register",
        json={
            "registration_key": app.config["REGISTRATION_KEY"],
        },
    )

    assert resp.status_code == 403
    assert not client.get_cookie("device_id")


def test_register_device_authorised(client):
    resp = client.post(
        "/api/device/register",
        json={
            "registration_key": app.config["REGISTRATION_KEY"],
        },
    )

    returned_device_id = resp.json.get("device_id")

    assert resp.status_code == 200
    assert returned_device_id

    device_id_cookie = client.get_cookie("device_id")
    assert device_id_cookie.same_site == "Lax"
    assert device_id_cookie.http_only

    unsigned_device_id = unsign_device_id(device_id_cookie.value)
    assert unsigned_device_id == returned_device_id


def test_request_commission_public_create(client, fake_jpeg):
    initial_commission_count = len(get_commissions())

    form_data = {
        "first_name": "Test",
        "last_name": "User",
        "email": "test@example.com",
        "phone": "07123456789",
        "pet_name": "Test Pet",
        "pet_type": "unknown",
        "details": "This is a test commission",
    }

    ref_file = (io.BytesIO(fake_jpeg), "reference.jpg")

    resp = client.post(
        "/api/commission/submit",
        data={
            **form_data,
            "pet_refs": ref_file,
        },
        content_type="multipart/form-data",
    )

    assert resp.status_code == 200

    references = list(Path(app.config["REFERENCE_PHOTOS"]).iterdir())
    with open(references[0], "rb") as f:
        image_bytes = f.read()

    assert load_pixels(image_bytes) == load_pixels(fake_jpeg)
    assert len(get_commissions()) == initial_commission_count + 1


def test_request_commission_public_create_invalid(client, fake_jpeg):
    initial_commission_count = len(get_commissions())

    form_data = {
        "first_name": "Test",
        "last_name": "User",
        "email": "",  # cannot be empty
        "phone": "",  # cannot be empty
        "details": "This is a test commission",
        "pet_name": "Test Pet",
        "pet_type": "unknown",
    }

    ref_file = (io.BytesIO(fake_jpeg), "reference.jpg")

    resp = client.post(
        "/api/commission/submit",
        data={
            **form_data,
            "pet_refs": ref_file,
        },
        content_type="multipart/form-data",
    )

    assert resp.status_code == 400
    assert len(get_commissions()) == initial_commission_count
    assert len(list(Path(app.config["REFERENCE_PHOTOS"]).iterdir())) == 0


def test_request_commission_public_create_invalid_image(
    client, fake_jpeg, invalid_jpeg, apply_valid_signed_cookie
):
    initial_commission_count = len(get_commissions())

    form_data = {
        "first_name": "Test User",
        "last_name": "User",
        "email": "test@example.com",
        "phone": "07123456789",
        "details": "This is a test commission",
        "pet_name": "Test Pet",
        "pet_type": "unknown",
    }

    ref_file = (io.BytesIO(invalid_jpeg), "reference.jpg")

    resp = client.post(
        "/api/commission/submit",
        data={
            **form_data,
            "pet_refs": ref_file,
        },
        content_type="multipart/form-data",
    )

    assert resp.status_code == 400
    assert len(list(Path(app.config["REFERENCE_PHOTOS"]).iterdir())) == 0
    assert len(get_commissions()) == initial_commission_count


def test_request_commission_admin_create(client, fake_jpeg, apply_valid_signed_cookie):
    apply_valid_signed_cookie()
    initial_commission_count = len(get_commissions())

    form_data = {
        "admin": "True",
        "first_name": "Test",
        "last_name": "User",
        "email": "",  # can be empty
        "phone": "",  # can be empty
        "details": "This is a test commission",
        "pet_name": "Test Pet",
        "pet_type": "unknown",
        "price": 60,
        "shipping_cost": 3.55,
        "other_paid": 0,
        "payment_note": "",
        "selected_reference": "0",
    }

    ref_file = (io.BytesIO(fake_jpeg), "reference.jpg")

    resp = client.post(
        "/api/commission/submit",
        data={
            **form_data,
            "pet_refs": ref_file,
        },
        content_type="multipart/form-data",
    )

    assert resp.status_code == 200

    references = list(Path(app.config["REFERENCE_PHOTOS"]).iterdir())
    with open(references[0], "rb") as f:
        image_bytes = f.read()

    assert load_pixels(image_bytes) == load_pixels(fake_jpeg)
    assert len(get_commissions()) == initial_commission_count + 1


def test_request_commission_public_edit(client, create_test_commission, fake_jpeg):
    commission = create_test_commission()
    initial_commission_count = len(get_commissions())

    form_data = {
        "id": commission.id,
        "first_name": "Test",
        "last_name": "User",
        "email": "test@example.com",
        "phone": "07123456789",
        "details": "This is an updated commission",
        "pet_name": "Test Pet",
        "pet_type": "unknown",
    }

    ref_file = (io.BytesIO(fake_jpeg), "reference.jpg")

    resp = client.post(
        "/api/commission/submit",
        data={
            **form_data,
            "pet_refs": ref_file,
        },
        content_type="multipart/form-data",
    )

    assert resp.status_code == 200
    assert len(list(Path(app.config["REFERENCE_PHOTOS"]).iterdir())) == 1
    assert len(get_commissions()) == initial_commission_count + 1


def test_request_commission_admin_add_reference_and_submission(
    client,
    apply_valid_signed_cookie,
    fake_jpeg,
    fake_jpeg_2,
    create_test_commission,
    create_test_image,
):
    apply_valid_signed_cookie()
    commission = create_test_commission()
    initial_commission_count = len(get_commissions())

    initial_reference_count = len(list(Path(app.config["REFERENCE_PHOTOS"]).iterdir()))
    initial_submission_count = len(list(Path(app.config["SUBMISSION_PHOTOS"]).iterdir()))

    form_data = {
        "admin": "True",
        "id": commission.id,
        "first_name": "Test",
        "last_name": "User",
        "email": "test@example.com",
        "phone": "07123456789",
        "pet_name": "Test Pet",
        "pet_type": "unknown",
        "details": "This is an updated commission",
    }

    reference_photo = (io.BytesIO(fake_jpeg_2), "reference_2.jpg")
    submission_photo = (io.BytesIO(fake_jpeg), "submission.jpg")

    resp = client.post(
        "/api/commission/submit",
        data={
            **form_data,
            "pet_refs": reference_photo,
            "submission_photo": submission_photo,
        },
        content_type="multipart/form-data",
    )

    assert resp.status_code == 200
    assert len(list(Path(app.config["REFERENCE_PHOTOS"]).iterdir())) == initial_reference_count + 1
    assert (
        len(list(Path(app.config["SUBMISSION_PHOTOS"]).iterdir())) == initial_submission_count + 5
    )

    references = list(Path(app.config["REFERENCE_PHOTOS"]).iterdir())
    with open(references[0], "rb") as f:
        reference_image_bytes = f.read()

    assert load_pixels(reference_image_bytes) == load_pixels(fake_jpeg_2)

    submissions = list(Path(app.config["SUBMISSION_PHOTOS"]).iterdir())
    with open(submissions[0], "rb") as f:
        submission_image_bytes = f.read()

    assert load_pixels(submission_image_bytes) == load_pixels(fake_jpeg)

    assert "updated" in commission.details
    assert len(get_commissions()) == initial_commission_count


def test_request_commission_admin_remove_reference_and_submission(
    client,
    apply_valid_signed_cookie,
    fake_jpeg,
    fake_jpeg_2,
    create_test_commission,
    create_test_image,
):
    apply_valid_signed_cookie()

    commission = create_test_commission()
    commission.set_completion(True)

    initial_commission_count = len(get_commissions())

    reference = create_test_image(fake_jpeg, commission_id=commission.id, photo_type="reference")
    submission = create_test_image(fake_jpeg, commission_id=commission.id, photo_type="submission")

    initial_reference_count = len(list(Path(app.config["REFERENCE_PHOTOS"]).iterdir()))
    initial_submission_count = len(list(Path(app.config["SUBMISSION_PHOTOS"]).iterdir()))

    form_data = {
        "admin": "True",
        "id": commission.id,
        "first_name": "Test",
        "last_name": "User",
        "email": "test@example.com",
        "phone": "07123456789",
        "pet_name": "Test Pet",
        "pet_type": "unknown",
        "details": "This is an updated commission",
        "removed_photos": f'["{reference.id}", "{submission.id}"]',
    }

    resp = client.post(
        "/api/commission/submit",
        data={
            **form_data,
            "pet_refs": [],
            "submission_photo": [],
        },
        content_type="multipart/form-data",
    )

    assert resp.status_code == 200
    assert len(list(Path(app.config["REFERENCE_PHOTOS"]).iterdir())) == initial_reference_count - 1
    assert (
        len(list(Path(app.config["SUBMISSION_PHOTOS"]).iterdir())) == initial_submission_count - 1
    )

    assert commission.completion_date is None

    assert len(get_commissions()) == initial_commission_count


def test_delete_commission_unauthorised(client, create_test_commission):
    commission = create_test_commission()

    initial_commission_count = len(get_commissions())

    resp = client.post(f"/api/commission/delete/{commission.id}")

    assert resp.status_code == 404
    assert len(get_commissions()) == initial_commission_count


def test_delete_commission_authorised(client, create_test_commission, apply_valid_signed_cookie):
    apply_valid_signed_cookie()
    commission = create_test_commission()

    initial_commission_count = len(get_commissions())

    resp = client.post(f"/api/commission/delete/{commission.id}")

    assert resp.status_code == 200
    assert len(get_commissions()) == initial_commission_count - 1


def test_contact_message(client):
    message_data = {
        "full_name": "Test Person",
        "email": "test@test.com",
        "subject": "This is a test message",
        "message": "This is a test email to check that the sending works",
    }

    resp = client.post("/api/message/submit", data=message_data)
    assert resp.status_code == 200


def test_rename_device_unauthorised(client):
    register_device_id("test-device")
    device = VerifiedDevice.query.filter_by(device_id="test-device").first()
    device.label = "Old Name"

    message_data = {"new_name": "New Name"}
    resp = client.post("/api/device/rename/test-device", json=message_data)

    assert resp.status_code == 404
    assert device.label == "Old Name"


def test_rename_device_unauthorised_verified(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie()
    register_device_id("test-device")
    device = VerifiedDevice.query.filter_by(device_id="test-device").first()
    device.label = "Old Name"

    message_data = {"new_name": "New Name"}
    resp = client.post("/api/device/rename/test-device", json=message_data)

    assert resp.status_code == 403
    assert device.label == "Old Name"


def test_rename_device(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie(dev=True)
    register_device_id("test-device")
    device = VerifiedDevice.query.filter_by(device_id="test-device").first()
    device.label = "Old Name"

    message_data = {"new_name": "New Name"}
    resp = client.post("/api/device/rename/test-device", json=message_data)

    assert resp.status_code == 200
    assert device.label == "New Name"


def test_delete_device_unauthorised(client):
    register_device_id("test-device")

    resp = client.post("/api/device/delete/test-device")
    assert resp.status_code == 404

    device = VerifiedDevice.query.filter_by(device_id="test-device").first()
    assert device is not None


def test_delete_device_unauthorised_verified(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie()
    register_device_id("test-device")

    resp = client.post("/api/device/delete/test-device")
    assert resp.status_code == 403

    device = VerifiedDevice.query.filter_by(device_id="test-device").first()
    assert device is not None


def test_delete_device(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie(dev=True)
    register_device_id("test-device")

    resp = client.post("/api/device/delete/test-device")
    assert resp.status_code == 200

    device = VerifiedDevice.query.filter_by(device_id="test-device").first()
    assert device is None


def test_toggle_block_device_unauthorised(client):
    register_device_id("test-device")

    resp = client.post("/api/device/toggle-block/test-device")
    assert resp.status_code == 404

    device = VerifiedDevice.query.filter_by(device_id="test-device").first()
    assert not device.block


def test_toggle_block_device_unauthorised_verified(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie()
    register_device_id("test-device")

    resp = client.post("/api/device/toggle-block/test-device")
    assert resp.status_code == 403

    device = VerifiedDevice.query.filter_by(device_id="test-device").first()
    assert not device.block


def test_toggle_block_device(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie(dev=True)
    register_device_id("test-device")

    resp = client.post("/api/device/toggle-block/test-device")
    assert resp.status_code == 200

    device = VerifiedDevice.query.filter_by(device_id="test-device").first()
    assert device.block


def test_toggle_dev_device_unauthorised(client):
    register_device_id("test-device")

    device = VerifiedDevice.query.filter_by(device_id="test-device").first()
    dev_before = device.dev

    resp = client.post("/api/device/toggle-dev/test-device")
    assert resp.status_code == 404

    device = VerifiedDevice.query.filter_by(device_id="test-device").first()
    assert device.dev == dev_before


def test_toggle_dev_device_unauthorised_verified(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie()
    register_device_id("test-device")

    device = VerifiedDevice.query.filter_by(device_id="test-device").first()
    dev_before = device.dev

    resp = client.post("/api/device/toggle-dev/test-device")
    assert resp.status_code == 403

    device = VerifiedDevice.query.filter_by(device_id="test-device").first()
    assert dev_before == device.dev


def test_toggle_dev_device(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie(dev=True)
    register_device_id("test-device")

    device = VerifiedDevice.query.filter_by(device_id="test-device").first()
    dev_before = device.dev

    resp = client.post("/api/device/toggle-dev/test-device")
    assert resp.status_code == 200

    device = VerifiedDevice.query.filter_by(device_id="test-device").first()
    assert dev_before != device.dev


def test_toggle_hide_commission_unauthorised(client, create_test_commission):
    commission = create_test_commission()

    resp = client.post(f"/api/commission/toggle-hide/{commission.id}")
    assert resp.status_code == 404
    assert not commission.hide


def test_toggle_hide_commission(client, create_test_commission, apply_valid_signed_cookie):
    apply_valid_signed_cookie(dev=True)
    commission = create_test_commission()

    resp = client.post(f"/api/commission/toggle-hide/{commission.id}")
    assert resp.status_code == 200
    assert commission.hide


def test_update_settings_unauthorised(client, tmp_path):
    app.config["SETTINGS_FILE"] = tmp_path / "settings.json"
    settings_data = {
        "alert": {
            "title": "Test Title",
            "message": "Test Message",
            "show": True,
            "show_until": "2006-12-21",
        }
    }

    with open(app.config["SETTINGS_FILE"], "w") as file:
        json.dump({}, file)

    resp = client.post(f"/api/update-settings", json=settings_data)
    assert resp.status_code == 404

    with open(app.config["SETTINGS_FILE"], "r") as file:
        settings = json.load(file)

    assert settings == {}


def test_update_settings_authorised(client, apply_valid_signed_cookie, tmp_path):
    apply_valid_signed_cookie()
    app.config["SETTINGS_FILE"] = tmp_path / "settings.json"

    settings_data = {
        "alert": {
            "title": "Test Title",
            "message": "Test Message",
            "show": True,
            "show_until": "2006-12-21",
        }
    }

    with open(app.config["SETTINGS_FILE"], "w") as file:
        json.dump({}, file)

    resp = client.post(f"/api/update-settings", json=settings_data)
    assert resp.status_code == 200

    with open(app.config["SETTINGS_FILE"], "r") as file:
        settings = json.load(file)

    assert settings == settings_data


def test_watermark_photo_unauthorised(client, tmp_path, fake_jpeg):
    progress_photo = (io.BytesIO(fake_jpeg), "watermark.jpg")

    resp = client.post(
        "/api/watermark",
        data={
            "image": progress_photo,
        },
        content_type="multipart/form-data",
    )

    assert resp.status_code == 404


def test_watermark_photo_authorised(client, apply_valid_signed_cookie, tmp_path, fake_jpeg):
    apply_valid_signed_cookie()
    progress_photo = (io.BytesIO(fake_jpeg), "watermark.jpg")

    resp = client.post(
        "/api/watermark",
        data={
            "image": progress_photo,
        },
        content_type="multipart/form-data",
    )

    assert resp.status_code == 200
    assert resp.content_type == "image/jpeg"


def test_regenerate_secret_key_unauthorised(client):
    old_key = app.config["SECRET_KEY"]
    resp = client.post(f"/api/regenerate-secret-key")
    new_key = app.config["SECRET_KEY"]

    assert resp.status_code == 404
    assert old_key == new_key


def test_regenerate_secret_key_unauthorised_verified(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie()

    old_key = app.config["SECRET_KEY"]
    resp = client.post(f"/api/regenerate-secret-key")
    new_key = app.config["SECRET_KEY"]

    assert resp.status_code == 403
    assert old_key == new_key


def test_regenerate_secret_key_authorised(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie(dev=True)

    old_key = app.config["SECRET_KEY"]
    resp = client.post(f"/api/regenerate-secret-key")
    new_key = app.config["SECRET_KEY"]

    assert resp.status_code == 200
    assert old_key != new_key


def test_regenerate_registration_key_unauthorised(client):
    old_key = app.config["REGISTRATION_KEY"]
    resp = client.post(f"/api/regenerate-registration-key")
    new_key = app.config["REGISTRATION_KEY"]

    assert resp.status_code == 404
    assert old_key == new_key


def test_regenerate_registration_key_unauthorised_verified(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie()

    old_key = app.config["REGISTRATION_KEY"]
    resp = client.post(f"/api/regenerate-registration-key")
    new_key = app.config["REGISTRATION_KEY"]

    assert resp.status_code == 403
    assert old_key == new_key


def test_regenerate_registration_key_authorised(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie(dev=True)

    old_key = app.config["REGISTRATION_KEY"]
    resp = client.post(f"/api/regenerate-registration-key")
    new_key = app.config["REGISTRATION_KEY"]

    assert resp.status_code == 200
    assert old_key != new_key


def test_toggle_accept_new_devices_unauthorised(client):
    old_value = app.config["ACCEPT_NEW_DEVICES"]
    resp = client.post(f"/api/toggle-accept-new-devices")
    new_value = app.config["ACCEPT_NEW_DEVICES"]

    assert resp.status_code == 404
    assert old_value == new_value


def test_toggle_accept_new_devices_unauthorised_verified(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie()

    old_value = app.config["ACCEPT_NEW_DEVICES"]
    resp = client.post(f"/api/toggle-accept-new-devices")
    new_value = app.config["ACCEPT_NEW_DEVICES"]

    assert resp.status_code == 403
    assert old_value == new_value


def test_toggle_accept_new_authorised(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie(dev=True)

    old_value = app.config["ACCEPT_NEW_DEVICES"]
    resp = client.post(f"/api/toggle-accept-new-devices")
    new_value = app.config["ACCEPT_NEW_DEVICES"]

    assert resp.status_code == 200
    assert old_value != new_value


def test_clear_logs_unauthorised(client):
    resp = client.post(f"/api/clear-logs")
    assert resp.status_code == 404


def test_clear_logs_verified_device(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie(device_id="test-device")
    resp = client.post(f"/api/clear-logs")
    assert resp.status_code == 403


def test_clear_logs_authorised(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie(device_id="test-device", dev=True)
    resp = client.post(f"/api/clear-logs")
    assert resp.status_code == 200
