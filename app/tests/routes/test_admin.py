from pathlib import Path
from flask import current_app as app
import io
import zipfile

from app.logic import create_commission, create_image_link


def test_dashboard_unauthorised(client):
    resp = client.get("/admin/dashboard")
    assert resp.status_code == 404


def test_dashboard_authorised(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie()
    resp = client.get("/admin/dashboard")
    assert resp.status_code == 200


def test_create_commission_unauthorised(client):
    resp = client.get("/admin/commission/create")
    assert resp.status_code == 404


def test_tools_unauthorised(client):
    resp = client.get("/admin/tools")
    assert resp.status_code == 404


def test_tools_authorised(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie()
    resp = client.get("/admin/tools")
    assert resp.status_code == 200


def test_create_commission_authorised(client, apply_valid_signed_cookie):
    apply_valid_signed_cookie()
    resp = client.get("/admin/commission/create")
    assert resp.status_code == 200


def test_view_commission_unauthorised(client, create_test_commission):
    commission = create_test_commission()

    resp = client.get(f"/admin/commission/view/{commission.id}")
    assert resp.status_code == 404


def test_view_commission_invalid_commission(client, apply_valid_signed_cookie):
    commission_id = "invalid-commission"

    apply_valid_signed_cookie()
    resp = client.get(f"/admin/commission/view/{commission_id}")
    assert resp.status_code == 404


def test_view_commission_authorised(client, apply_valid_signed_cookie, create_test_commission):
    commission = create_test_commission()

    apply_valid_signed_cookie()
    resp = client.get(f"/admin/commission/view/{commission.id}")
    assert resp.status_code == 200


def test_edit_commission_unauthorised(client, create_test_commission):
    commission = create_test_commission()

    resp = client.get(f"/admin/commission/edit/{commission.id}")
    assert resp.status_code == 404


def test_edit_commission_invalid_commission(client, apply_valid_signed_cookie):
    commission_id = "invalid-commission"

    apply_valid_signed_cookie()
    resp = client.get(f"/admin/commission/edit/{commission_id}")
    assert resp.status_code == 404


def test_edit_commission_authorised(client, apply_valid_signed_cookie, create_test_commission):
    commission = create_test_commission()

    apply_valid_signed_cookie()
    resp = client.get(f"/admin/commission/edit/{commission.id}")
    assert resp.status_code == 200


def test_delete_commission_unauthorised(client, create_test_commission):
    commission = create_test_commission()
    resp = client.get(f"/admin/commission/delete/{commission.id}")
    assert resp.status_code == 404


def test_delete_commission_invalid_commission(client, apply_valid_signed_cookie):
    commission_id = "invalid-commission"

    apply_valid_signed_cookie()
    resp = client.get(f"/admin/commission/delete/{commission_id}")
    assert resp.status_code == 404


def test_delete_commission_authorised(client, apply_valid_signed_cookie, create_test_commission):
    commission = create_test_commission()

    apply_valid_signed_cookie()
    resp = client.get(f"/admin/commission/delete/{commission.id}")
    assert resp.status_code == 200


def test_serve_reference_photo_unauthorised(client, fake_jpeg, create_test_image):
    photo = create_test_image(fake_jpeg)

    resp = client.get(f"/admin/image/{photo.id}")
    assert resp.status_code == 404


def test_serve_reference_photo_invalid(client, apply_valid_signed_cookie):
    photo_id = "invalid-photo-id"

    apply_valid_signed_cookie()
    resp = client.get(f"/admin/image/{photo_id}")
    assert resp.status_code == 404


def test_serve_reference_photo_authorised(
    client,
    fake_jpeg,
    create_test_image,
    apply_valid_signed_cookie,
):
    photo = create_test_image(fake_jpeg)

    apply_valid_signed_cookie()
    resp = client.get(f"/admin/image/{photo.id}")

    assert resp.status_code == 200
    assert resp.mimetype == "image/webp"
    assert len(list(Path(app.config["REFERENCE_PHOTOS"]).iterdir())) == 2


def test_serve_reference_photo_thumbnail(
    client,
    fake_jpeg,
    create_test_image,
    apply_valid_signed_cookie,
):
    photo = create_test_image(fake_jpeg)
    apply_valid_signed_cookie()

    assert len(list(Path(app.config["REFERENCE_PHOTOS"]).iterdir())) == 1

    resp = client.get(f"/admin/image/{photo.id}?mode=thumb")

    assert resp.status_code == 200
    assert resp.mimetype == "image/webp"
    assert len(list(Path(app.config["REFERENCE_PHOTOS"]).iterdir())) == 2


def test_serve_reference_photo_pretty(
    client,
    fake_jpeg,
    create_test_image,
    apply_valid_signed_cookie,
):
    photo = create_test_image(fake_jpeg)
    apply_valid_signed_cookie()

    resp = client.get(f"/admin/image/{photo.id}?mode=pretty")
    assert resp.status_code == 200


def test_zip_commission_photos_unauthorised(client, create_test_commission):
    commission = create_test_commission()

    resp = client.get(f"/admin/zip/{commission.id}")
    assert resp.status_code == 404


def test_zip_commission_photos_invalid(client, apply_valid_signed_cookie):
    commission_id = "invalid-commission"

    apply_valid_signed_cookie()
    resp = client.get(f"/admin/zip/{commission_id}")
    assert resp.status_code == 404


def test_zip_commission_photos_empty(client, apply_valid_signed_cookie, create_test_commission):
    commission = create_test_commission()

    apply_valid_signed_cookie()
    resp = client.get(f"/admin/zip/{commission.id}")
    assert resp.status_code == 204


def test_zip_commission_photos_authorised(
    client,
    fake_jpeg,
    apply_valid_signed_cookie,
    create_test_commission,
    create_test_image,
):
    commission = create_test_commission()
    photo_id = create_image_link(commission.id, "reference").id
    create_test_image(fake_jpeg, photo_id=photo_id)

    apply_valid_signed_cookie()
    resp = client.get(f"/admin/zip/{commission.id}")

    assert resp.status_code == 200

    # Check it's being sent as a file download with a .zip name
    content_disp = resp.headers.get("Content-Disposition", "")
    assert "attachment" in content_disp
    assert ".zip" in content_disp

    # Content type might be application/zip or application/x-zip-compressed
    assert resp.mimetype == "application/zip"

    # 4. Assert – verify response is a valid ZIP and contains our file
    zip_bytes = io.BytesIO(resp.data)

    # Make sure it's a valid zip file
    assert zipfile.is_zipfile(zip_bytes)

    zip_bytes.seek(0)
    with zipfile.ZipFile(zip_bytes, "r") as zf:
        names = zf.namelist()
        expected_name = f"{photo_id}.jpg"

        assert expected_name in names

        # Optionally, verify the file contents match what we wrote
        with zf.open(expected_name) as img_file:
            zipped_bytes = img_file.read()
            assert zipped_bytes == fake_jpeg
