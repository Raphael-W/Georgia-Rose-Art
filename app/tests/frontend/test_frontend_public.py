from app.models import db, Commission
from sqlalchemy import text
from playwright.sync_api import expect


def test_home_page_loads(page, live_server, app):
    response = page.goto(f"{live_server}/")

    assert response.status == 200


def test_about_page_loads(page, live_server, app):
    response = page.goto(f"{live_server}/about")

    assert response.status == 200


def test_commission_request(page, live_server, app, wait_for_email):
    response = page.goto(f"{live_server}/request")
    assert response.status == 200

    form_data = {
        "first_name": "Raphael",
        "last_name": "Wreford",
        "email": "test@domain.com",
        "phone": "07944765477",
        "pet_name": "Felix",
        "pet_type": "British Short Hair",
        "details": "This is a test commission",
    }

    # Client Data
    page.fill("#first_name", form_data["first_name"])
    page.fill("#last_name", form_data["last_name"])
    page.fill("#email", form_data["email"])
    page.fill("#phone", form_data["phone"])

    # Paw-trait data
    page.fill("#pet_name", form_data["pet_name"])
    page.fill("#pet_type", form_data["pet_type"])

    with page.expect_file_chooser() as ref_select:
        page.locator("#upload_refs_button").click()
    file_chooser = ref_select.value
    file_chooser.set_files("frontend/data/felix_reference.jpg")

    page.fill("#details", form_data["details"])
    page.click("#submit_form")
    page.wait_for_url("**/commission/success")
    assert page.locator("text=Thank you!").first.is_visible()

    row = db.session.execute(text("SELECT id FROM commissions ORDER BY rowid DESC LIMIT 1")).first()
    commission = Commission.query.get(row.id)
    assert commission is not None

    assert commission.first_name == form_data["first_name"]
    assert commission.last_name == form_data["last_name"]
    assert commission.email == form_data["email"]
    assert commission.phone == form_data["phone"]
    assert commission.pet_name == form_data["pet_name"]
    assert commission.pet_type == form_data["pet_type"]
    assert commission.details == form_data["details"]

    assert len(commission.get_photos()) == 1

    expected_subject = f"{form_data["first_name"]} {form_data["last_name"]} Requested a Commission"
    received_email = wait_for_email(app.config["CONTACT_EMAIL"], subject=expected_subject)
    assert received_email


def test_contact(page, live_server, app, wait_for_email):
    response = page.goto(f"{live_server}/contact")
    assert response.status == 200

    form_data = {
        "full_name": "Raphael Wreford",
        "email": "test@domain.com",
        "subject": "Test Contact Message",
        "message": "This is a test message",
    }

    page.fill("#full_name", form_data["full_name"])
    page.fill("#email", form_data["email"])
    page.fill("#subject", form_data["subject"])
    page.fill("#message", form_data["message"])

    page.click("#submit_form")
    page.wait_for_url("**/contact/success")

    assert page.locator("text=Thank you!").first.is_visible()

    received_email = wait_for_email(app.config["CONTACT_EMAIL"], subject=form_data["subject"])
    assert received_email


def test_checkout(app, page, live_server, create_test_commission):
    test_commission = create_test_commission()
    db.session.commit()

    response = page.goto(f"{live_server}/checkout/{test_commission.id}")
    assert response.status == 200

    stripe_frame = page.frame_locator("#checkout iframe")
    submit_btn = stripe_frame.locator("button[type='submit']")
    error_msg = stripe_frame.locator("text=Something went wrong")

    submit_btn.or_(error_msg).first.wait_for(timeout=30000)

    if error_msg.is_visible():
        raise Exception("Stripe checkout error: Something went wrong")
