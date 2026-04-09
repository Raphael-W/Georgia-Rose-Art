from app.models import db, Commission


def test_home(client):
    resp = client.get("/")
    assert resp.status_code == 200


def test_contact(client):
    resp = client.get("/contact")
    assert resp.status_code == 200


def test_about(client):
    resp = client.get("/about")
    assert resp.status_code == 200


def test_commission_create(client):
    resp = client.get("/request")
    assert resp.status_code == 200


def test_reference_photo_guide(client):
    resp = client.get("/guide/reference-photo")
    assert resp.status_code == 200


def test_commission_success(client):
    resp = client.get("/commission/success")
    assert resp.status_code == 200


def test_verify_code(client, app):
    resp = client.get(f"/verify/{app.config["REGISTRATION_KEY"]}")
    assert resp.status_code == 200


def test_serve_commission_photo_complete_commission(
    client, create_test_commission, create_test_image, fake_jpeg
):
    # Completed Commission
    commission = create_test_commission()
    commission.completion_date = "2000-01-01T00:00"

    reference_1 = create_test_image(fake_jpeg, commission_id=commission.id)
    reference_2 = create_test_image(fake_jpeg, commission_id=commission.id)
    submission = create_test_image(fake_jpeg, commission_id=commission.id, photo_type="submission")

    commission.selected_reference = reference_1.id

    assert client.get(f"/image/{reference_1.id}").status_code == 200
    assert client.get(f"/image/{reference_2.id}").status_code == 404
    assert client.get(f"/image/{submission.id}").status_code == 200

    pretty_photo_response = client.get(f"/image/{submission.id}?mode=pretty")
    assert pretty_photo_response.status_code == 200
    assert pretty_photo_response.content_type == "text/html; charset=utf-8"


def test_serve_commission_photo_incomplete_commission(
    client, create_test_commission, create_test_image, fake_jpeg
):
    # Incomplete Commission
    commission = create_test_commission()

    reference_1 = create_test_image(fake_jpeg, commission_id=commission.id)
    reference_2 = create_test_image(fake_jpeg, commission_id=commission.id)
    submission = create_test_image(fake_jpeg, commission_id=commission.id, photo_type="submission")

    commission.selected_reference = reference_1.id

    assert client.get(f"/image/{reference_1.id}").status_code == 404
    assert client.get(f"/image/{reference_2.id}").status_code == 404
    assert client.get(f"/image/{submission.id}").status_code == 404


def test_checkout(client, create_test_commission):
    test_commission = create_test_commission()
    resp = client.get(f"/checkout/{test_commission.id}")
    assert resp.status_code == 200


def test_sitemap(client):
    resp = client.get("/sitemap.xml")
    assert resp.status_code == 200
    assert resp.headers.get("Content-Type") == "application/xml"
