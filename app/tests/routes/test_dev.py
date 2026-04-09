import io

from sqlalchemy import true

from app.security import register_device_id
from app.logic import log_event


def test_dashboard_unauthorised(client, app):
    resp = client.get(f"/dev/dashboard")
    assert resp.status_code == 404


def test_dashboard_unauthorised_verified_device(client, app, apply_valid_signed_cookie):
    apply_valid_signed_cookie()
    resp = client.get(f"/dev/dashboard")
    assert resp.status_code == 403


def test_dashboard_authorised(client, app, apply_valid_signed_cookie):
    apply_valid_signed_cookie(dev=True)
    resp = client.get(f"/dev/dashboard")
    assert resp.status_code == 200


def test_devices_unauthorised(client, app):
    resp = client.get(f"/dev/devices")
    assert resp.status_code == 404


def test_devices_unauthorised_verified_device(client, app, apply_valid_signed_cookie):
    apply_valid_signed_cookie()
    resp = client.get(f"/dev/devices")
    assert resp.status_code == 403


def test_devices_authorised(client, app, apply_valid_signed_cookie):
    apply_valid_signed_cookie(dev=True)
    resp = client.get(f"/dev/devices")
    assert resp.status_code == 200


def test_device_view_unauthorised(client, app):
    register_device_id("test-device")
    resp = client.get(f"/dev/device/view/test-device")
    assert resp.status_code == 404


def test_device_view_unauthorised_verified_device(client, app, apply_valid_signed_cookie):
    apply_valid_signed_cookie(device_id="test-device")
    resp = client.get(f"/dev/device/view/test-device")
    assert resp.status_code == 403


def test_device_view_authorised(client, app, apply_valid_signed_cookie):
    apply_valid_signed_cookie(device_id="test-device", dev=True)
    resp = client.get(f"/dev/device/view/test-device")
    assert resp.status_code == 200


def test_device_delete_unauthorised(client, app):
    register_device_id("test-device")
    resp = client.get(f"/dev/device/delete/test-device")
    assert resp.status_code == 404


def test_device_delete_unauthorised_verified_device(client, app, apply_valid_signed_cookie):
    apply_valid_signed_cookie(device_id="test-device")
    resp = client.get(f"/dev/device/delete/test-device")
    assert resp.status_code == 403


def test_device_delete_authorised(client, app, apply_valid_signed_cookie):
    apply_valid_signed_cookie(device_id="test-device", dev=True)
    resp = client.get(f"/dev/device/delete/test-device")
    assert resp.status_code == 200


def test_device_events_unauthorised(client, app):
    register_device_id("test-device")
    resp = client.get(f"/dev/events/test-device")
    assert resp.status_code == 404


def test_device_events_unauthorised_verified_device(client, app, apply_valid_signed_cookie):
    apply_valid_signed_cookie(device_id="test-device")
    resp = client.get(f"/dev/events/test-device")
    assert resp.status_code == 403


def test_device_events_authorised(client, app, apply_valid_signed_cookie, create_test_commission):
    apply_valid_signed_cookie(device_id="test-device", dev=True)
    log_event("commission.create", "test-device", "test-commission")
    resp = client.get(f"/dev/events/test-device")
    assert resp.status_code == 200

    content_disp = resp.headers.get("Content-Disposition", "")
    assert "attachment" in content_disp
    assert ".csv" in content_disp

    file_data = io.BytesIO(resp.data)
    file_data.seek(0)
    csv_file = [line.decode("UTF-8").strip() for line in file_data.readlines()]
    assert csv_file[0] == "Action,Entity,Status,Message,Time,Headers"
    assert csv_file[1][:41] == f"commission.create,test-commission,1,None,"


def test_view_event_unauthorised(client):
    log_event("action", "actor", "entity", None, None)
    resp = client.get(f"/dev/event/1")
    assert resp.status_code == 404


def test_view_event_unauthorised_verified_device(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie()

    log_event("action", "actor", "entity", None, None)
    resp = client.get(f"/dev/event/1")
    assert resp.status_code == 403


def test_view_event_authorised(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie(dev=True)

    log_event("action", "actor", "entity", None, None)
    resp = client.get(f"/dev/event/1")
    assert resp.status_code == 200
    assert resp.headers["Content-Type"] == "application/json"


def test_logs_unauthorised(client):
    resp = client.get(f"/dev/logs")
    assert resp.status_code == 404


def test_logs_unauthorised_verified_device(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie()
    resp = client.get(f"/dev/logs")
    assert resp.status_code == 403


def test_logs_authorised(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie(dev=True)
    resp = client.get(f"/dev/logs")
    assert resp.status_code == 200


def test_regenerate_secret_key_unauthorised(client, app):
    resp = client.get(f"/dev/settings/regenerate-secret-key")
    assert resp.status_code == 404


def test_regenerate_secret_key_verified_device(client, app, apply_valid_signed_cookie):
    apply_valid_signed_cookie(device_id="test-device")
    resp = client.get(f"/dev/settings/regenerate-secret-key")
    assert resp.status_code == 403


def test_regenerate_secret_key_authorised(client, app, apply_valid_signed_cookie):
    apply_valid_signed_cookie(device_id="test-device", dev=True)
    resp = client.get(f"/dev/settings/regenerate-secret-key")
    assert resp.status_code == 200


def test_regenerate_registration_key_unauthorised(client, app):
    resp = client.get(f"/dev/settings/regenerate-registration-key")
    assert resp.status_code == 404


def test_regenerate_registration_key_verified_device(client, app, apply_valid_signed_cookie):
    apply_valid_signed_cookie(device_id="test-device")
    resp = client.get(f"/dev/settings/regenerate-registration-key")
    assert resp.status_code == 403


def test_regenerate_registration_key_authorised(client, app, apply_valid_signed_cookie):
    apply_valid_signed_cookie(device_id="test-device", dev=True)
    resp = client.get(f"/dev/settings/regenerate-registration-key")
    assert resp.status_code == 200


def test_clear_logs_unauthorised(client):
    resp = client.get("/dev/logs/clear")
    assert resp.status_code == 404


def test_clear_logs_verified_device(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie(device_id="test-device")
    resp = client.get("/dev/logs/clear")
    assert resp.status_code == 403


def test_clear_logs_authorised(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie(device_id="test-device", dev=True)
    resp = client.get("/dev/logs/clear")
    assert resp.status_code == 200
