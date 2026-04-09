import requests
from PIL import Image, ImageOps, ImageFilter
import pillow_avif
import pillow_heif
from datetime import datetime, timezone, timedelta
from pathlib import Path
import json
import tempfile
from jsonschema import validate, ValidationError
import os
import re
import smtplib
import math
from email.message import EmailMessage
from flask import current_app as app, render_template, url_for, current_app, request, abort
from threading import Thread
import logging
from math import ceil, floor
from sqlalchemy.exc import IntegrityError

from .models import db, Photo, Commission, Event, VerifiedDevice, StripePayment


def _get_model(model, if_none_404=False, **kwargs):
    obj = model.query.filter_by(**kwargs).first()
    if (obj is None) and if_none_404:
        abort(404)
    return obj


def get_commission(commission_id, if_none_404=False):
    return _get_model(Commission, id=commission_id, if_none_404=if_none_404)


def get_photo(photo_id, if_none_404=False):
    return _get_model(Photo, id=photo_id, if_none_404=if_none_404)


def get_device(device_id, if_none_404=False):
    return _get_model(VerifiedDevice, device_id=device_id, if_none_404=if_none_404)


def get_event(event_id, if_none_404=False):
    return _get_model(Event, id=event_id, if_none_404=if_none_404)


def get_payment(payment_id, if_none_404=False):
    return _get_model(StripePayment, payment_intent=payment_id, if_none_404=if_none_404)


def set_case(string, case):
    if not string:
        return string

    if case == "sentence":
        return string[0].upper() + string[1:]
    elif case == "lower":
        return string.lower()
    return string


def to_pennies(gbp):
    return round(float(gbp) * 100)


def pick_singular(items):
    return items[0] if items else None


def re_encode(source_path, destination_path):
    with Image.open(source_path) as image:
        image.verify()

    with Image.open(source_path) as image:
        image = ImageOps.exif_transpose(image)

        # JPEG doesn't support transparency or palettes, so convert to RGB
        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")

        image.save(
            destination_path,
            format="JPEG",
            quality=85,
            optimize=False,
            progressive=True,
        )


def purge_thumbnails():
    pattern = re.compile(r".*\.webp$", re.IGNORECASE)
    folders = [
        Path(app.config["SUBMISSION_PHOTOS"]),
        Path(app.config["REFERENCE_PHOTOS"]),
    ]

    for sub in folders:
        for file in sub.iterdir():
            if file.is_file() and pattern.match(file.name):
                file.unlink()


def generate_all_thumbnails():
    all_commissions = Commission.query.all()
    for commission in all_commissions:
        for photo in commission.get_photos(photo_type="reference"):
            photo.make_thumbnails(modes=("thumb", "large"))

        for photo in commission.get_photos(photo_type="submission"):
            photo.make_thumbnails(modes=("thumb", "small", "reduced", "large"))


def apply_opacity(img: Image.Image, opacity):
    opacity = max(0.0, min(1.0, float(opacity)))
    if opacity >= 1.0:
        return img

    r, g, b, a = img.split()
    a = a.point(lambda p: int(p * opacity))
    return Image.merge("RGBA", (r, g, b, a))


def add_diagonal_watermark(base, watermark_png):
    watermark_size = 600
    opacity = 0.2
    x_step = 900
    y_step = 700

    W, H = base.size

    wm = Image.open(watermark_png).convert("RGBA")

    target_w = watermark_size
    target_h = int(wm.height * (target_w / wm.width))
    wm = wm.resize((target_w, target_h), Image.Resampling.LANCZOS)

    # --- apply global opacity ---
    wm = apply_opacity(wm, opacity)

    # --- create tile ---
    tile = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    tile.alpha_composite(wm, (0, 0))

    # --- rotate tile ---
    rot = tile.rotate(20, resample=Image.Resampling.BICUBIC, expand=True)

    # --- build large overlay ---
    diag = int(math.ceil(math.hypot(W, H)))
    overlay = Image.new("RGBA", (diag, diag), (0, 0, 0, 0))

    for yy in range(0, diag, y_step):
        for xx in range(0, diag, x_step):
            overlay.alpha_composite(rot, (xx, yy))

    # --- crop overlay to image size ---
    left = (diag - W) // 2
    top = (diag - H) // 2
    overlay = overlay.crop((left, top, left + W, top + H))

    # --- composite ---
    out = Image.alpha_composite(base, overlay)
    out = out.convert("RGB")

    return out


def watermark_photo(source_path, destination_path):
    with Image.open(source_path) as image:
        image.verify()

    with Image.open(source_path) as image:
        image = ImageOps.exif_transpose(image)
        image = image.convert("RGBA")
        image.thumbnail((2400, 2400), Image.Resampling.LANCZOS)

        image = add_diagonal_watermark(image, watermark_png=app.config["WATERMARK"])

        image.save(
            destination_path,
            format="JPEG",
            quality=80,
            optimize=True,
            progressive=True,
        )


def create_commission(form_data):
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    new_commission = Commission(
        first_name=form_data["first_name"],
        last_name=form_data["last_name"],
        email=form_data["email"],
        phone=form_data["phone"],
        details=form_data["details"],
        pet_name=form_data["pet_name"],
        pet_type=form_data["pet_type"],
        creation_date=now_iso,
        price=form_data.get("price", app.config["DEFAULT_COMMISSION_PRICE"]),
        shipping_cost=form_data.get("shipping_cost", app.config["SHIPPING_COST"]),
        other_paid=form_data.get("other_paid", 0),
        payment_note=form_data.get("payment_note", ""),
        selected_reference=form_data.get("selected_reference"),
    )

    db.session.add(new_commission)
    db.session.flush()  # populate new_commission.id without committing yet

    return new_commission


def create_image_link(commission_id, image_type):
    new_photo = Photo(
        commission_id=commission_id,
        type=image_type,
    )

    db.session.add(new_photo)
    db.session.flush()  # ensures new_photo.id is generated before returning

    return new_photo


def process_commission_photo(holding_path, commission_id, photo_type):
    image_type_mapping = {
        "reference": app.config["REFERENCE_PHOTOS"],
        "submission": app.config["SUBMISSION_PHOTOS"],
    }

    sub_path = image_type_mapping[photo_type]

    photo = create_image_link(commission_id, photo_type)

    safe_temp = os.path.join(app.config["QUARANTINE"], f"{photo.id}.jpg.part")
    final_path = os.path.join(sub_path, f"{photo.id}.jpg")

    re_encode(holding_path, safe_temp)
    os.remove(holding_path)

    return safe_temp, final_path, photo


def get_photos_from_ids(photo_ids):
    photos = []
    for photo_id in photo_ids:
        photo = get_photo(photo_id)
        if photo:
            photos.append(photo)
    return photos


def create_form_files_json(files, field):
    all_files = []
    for storage in files.getlist(field):
        fd, temp_path = tempfile.mkstemp(suffix=".upload", dir=app.config["QUARANTINE"])
        os.close(fd)
        storage.save(temp_path)
        all_files.append(
            {
                "filename": storage.filename,
                "content_type": storage.mimetype,
                "path": temp_path,
                "size": os.path.getsize(temp_path),
            }
        )

    return all_files


def create_commission_form_json(form, admin=False):
    request_form = form.to_dict(flat=True)

    form_data = {
        "first_name": set_case(request_form.get("first_name", ""), "sentence"),
        "last_name": set_case(request_form.get("last_name", ""), "sentence"),
        "email": set_case(request_form.get("email", ""), "lower"),
        "phone": request_form.get("phone", ""),
        "pet_name": set_case(request_form.get("pet_name", ""), "sentence"),
        "pet_type": set_case(request_form.get("pet_type", ""), "sentence"),
        "details": request_form.get("details", ""),
    }

    if admin:
        form_data["price"] = to_pennies(request_form.get("price", "0"))
        form_data["shipping_cost"] = to_pennies(request_form.get("shipping_cost", "0"))
        form_data["other_paid"] = to_pennies(request_form.get("other_paid", "0"))
        form_data["payment_note"] = request_form.get("payment_note", "")
        form_data["testimonial_first_name"] = request_form.get("testimonial_first_name", "")
        form_data["testimonial_last_name"] = request_form.get("testimonial_last_name", "")
        form_data["testimonial"] = request_form.get("testimonial", "")

    return form_data


def create_contact_form_json(form):
    form_data_json = {
        "full_name": form.get("full_name", ""),
        "email": form.get("email", ""),
        "subject": form.get("subject", ""),
        "message": form.get("message", ""),
    }

    return form_data_json


def validate_form(form_data, schema_path):
    full_schema_path = os.path.join(app.config["SCHEMA_DIRECTORY"], schema_path)
    with open(full_schema_path, "r") as file:
        schema_json = json.load(file)
    validate(instance=form_data, schema=schema_json)


def send_email(text_body, html_body, subject, send_to, reply_to=None, send_async=True):

    def send_task(email_message_async, login_email_async, login_password_async, client_email_async):
        logger = logging.getLogger(__name__)
        try:
            with smtplib.SMTP("smtp.mail.me.com", 587) as smtp:
                smtp.starttls()
                smtp.login(login_email_async, login_password_async)
                smtp.send_message(email_message_async)

        except Exception:
            logger.exception(f"Error sending email from {client_email_async}")

    login_email = app.config["GEORGIAROSE_LOGIN_EMAIL"]
    login_password = app.config["GEORGIAROSE_EMAIL_PASSWORD"]
    from_email = "contact@georgiarose.art"

    msg = EmailMessage()
    msg["From"] = f"Georgia Rose Art <{from_email}>"
    msg["To"] = app.config["CONTACT_EMAIL"]
    if reply_to:
        msg["Reply-To"] = reply_to
    msg["Subject"] = subject

    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    if (not app.config["TESTING"]) or (app.config["FORCE_EMAIL_SENDING"]):
        if send_async:
            Thread(
                target=send_task, args=(msg, login_email, login_password, send_to), daemon=True
            ).start()
        else:
            send_task(msg, login_email, app.config["GEORGIAROSE_EMAIL_PASSWORD"], send_to)


def send_contact_email(message_data, send_async=True):
    full_name = message_data.get("full_name", "")
    client_email = message_data.get("email", "")
    subject = message_data.get("subject", None)
    message = message_data.get("message", "")

    if (subject == "") or (subject is None):
        subject = "Empty Subject"

    html_body = render_template(
        "emails/contact.html",
        full_name=full_name,
        email=client_email,
        subject=subject,
        message=message,
    )

    send_email(
        message,
        html_body,
        subject,
        "contact@georgiarose.art",
        reply_to=f"{full_name} <{client_email}>",
        send_async=send_async,
    )
    app.logger.info(f"Contact message sent with data: {message_data}")


def send_commission_email(client_name, view_url, send_async=True):
    text_body = "New commission on website!"
    html_body = render_template("emails/request.html", full_name=client_name, view_url=view_url)

    send_email(
        text_body,
        html_body,
        f"{client_name} Requested a Commission",
        "contact@georgiarose.art",
        send_async=send_async,
    )


def send_payment_confirmation_email(
    client_name, base_amount, shipping_cost, commission_id, stripe_payment_uri, send_async=True
):
    text_body = f"Payment Received from {client_name}"
    html_body = render_template(
        "emails/payment.html",
        full_name=client_name,
        base_amount=base_amount,
        shipping_cost=shipping_cost,
        commission_view_url=f"{app.config['DOMAIN']}/admin/commission/view/{commission_id}",
        stripe_payment_url=f"https://dashboard.stripe.com/{app.config['STRIPE_ACCOUNT_ID']}/payments/{stripe_payment_uri}",
    )

    send_email(
        text_body,
        html_body,
        f"Payment Received from {client_name}",
        "contact@georgiarose.art",
        send_async=send_async,
    )


def get_full_name(form_data, empty_replacement="Someone"):
    name = form_data.get("first_name", empty_replacement)
    last_name = form_data.get("last_name", empty_replacement)
    if len(last_name) > 0:
        name += f" {last_name}"

    return name


def empty_quarantine():
    for filename in os.listdir(app.config["QUARANTINE"]):
        try:
            os.remove(os.path.join(app.config["QUARANTINE"], filename))
        except:
            pass


def get_suffixed_day(date_datetime):
    just_day = date_datetime.day
    end_number = str(just_day)[-1]

    if (end_number == "1") and (just_day != 11):
        suffix = "st"
    elif (end_number == "2") and (just_day != 12):
        suffix = "nd"
    elif (end_number == "3") and (just_day != 13):
        suffix = "rd"
    else:
        suffix = "th"

    return f"{just_day}{suffix}"


def pretty_datetime(submission_datetime: datetime, time=False):
    suffixed_day = get_suffixed_day(submission_datetime)
    full_date = submission_datetime.strftime(f"%a {suffixed_day} %b %Y")
    if time:
        full_date += f", {submission_datetime.strftime('%H:%M')}"

    return full_date


def pretty_iso(iso):
    return pretty_datetime(datetime.fromisoformat(iso))


def s(num):
    if num > 1:
        return "s"
    return ""


def flatten_list(input_list, degree=1):
    flattened = [value for nested in input_list for value in nested]
    if degree > 1:
        return flatten_list(flattened, degree - 1)
    else:
        return flattened


def pretty_past_date(date_time):
    seconds_since = (
        datetime.now(timezone.utc) - date_time.replace(tzinfo=timezone.utc)
    ).total_seconds()

    if seconds_since < 60:
        return "Just now"
    elif seconds_since < (60 * 60):
        number = int(seconds_since / 60)
        return f"{number} min{s(number)} ago"
    elif seconds_since < (60 * 60 * 24):
        number = int(seconds_since / (60 * 60))
        return f"{number} hour{s(number)} ago"
    elif seconds_since < (60 * 60 * 24 * 30):
        number = int(seconds_since / (60 * 60 * 24))
        return f"{number} day{s(number)} ago"
    else:
        day = get_suffixed_day(date_time)
        return f"{day} {date_time.strftime('%b %Y')}"


def get_image_size(path):
    try:
        path = Path(path)
        if not path.exists():
            return 0, 0

        with Image.open(path) as im:
            width, height = im.size
            return width, height
    except:
        return 0, 0


def get_finished_submission_photos():
    photos = (
        db.session.query(Photo, Commission)
        .join(Commission, Photo.commission_id == Commission.id)
        .filter(
            Photo.type == "submission",
            Commission.completion_date.isnot(None),
            Commission.hide != True,
        )
        .order_by(Commission.completion_date.desc())
        .all()
    )

    photo_details = []
    for photo, commission in photos:
        details = photo.get_details()
        photo_details.append(details)

    return photo_details


def get_commissions():
    commissions = Commission.query.all()
    return [commission.to_context() for commission in commissions]


def get_new_commission_count(device_id):
    viewed_subquery = db.session.query(Event.entity).filter_by(
        action="commission.view", actor=device_id
    )
    new_count = Commission.query.filter(
        Commission.completion_date.is_(None), Commission.id.notin_(viewed_subquery)
    ).count()

    return new_count


def get_testimonials():
    testimonials = []
    for commission in (
        Commission.query.filter(Commission.completion_date.isnot(None))
        .order_by(Commission.completion_date.desc())
        .all()
    ):
        if commission.testimonial:
            testimonials.append(
                {
                    "message": commission.testimonial,
                    "first_name": commission.testimonial_first_name or commission.first_name,
                    "last_name": commission.testimonial_last_name or commission.last_name,
                }
            )
    return testimonials


def log_event(action, actor, entity, message=None, success=True):
    try:
        headers = json.dumps(dict(request.headers))
    except RuntimeError:
        headers = None

    new_event = Event(
        action=action,
        actor=actor,
        entity=entity,
        success=success,
        message=message,
        headers=headers,
    )

    db.session.add(new_event)
    db.session.flush()


def get_devices(first=None):
    devices = VerifiedDevice.query.order_by(VerifiedDevice.last_renewed.desc()).all()
    other_devices = []
    first_device = None

    for device in devices:
        if first is not None and device.device_id == first:
            first_device = device.to_context()
        else:
            other_devices.append(device.to_context())

    if first_device:
        return [first_device] + other_devices
    else:
        return other_devices


def get_json_differences(original_data, new_data, new_line=True, prefix="", ignore=()):
    def snake_to_spaces(string):
        return " ".join([word[0].upper() + word[1:] for word in string.split("_")])

    def string_difference(i, old, new, pfx=""):
        if (old != new) and not ((not old) and (not new)):
            pretty_index = snake_to_spaces(i)
            label = join_prefix(pfx, pretty_index)
            return f"{label}: from '{old}' to '{new}'\n"
        return ""

    def join_prefix(old_prefix, new):
        if old_prefix == "":
            return new
        else:
            return " ".join((old_prefix, new))

    output = ""
    for index in original_data:
        if index not in ignore:
            original_value = original_data.get(index)
            new_value = new_data.get(index)

            if isinstance(original_value, dict) and isinstance(new_value, dict):
                new_prefix = join_prefix(prefix, set_case(index, "sentence"))
                output += get_json_differences(original_value, new_value, prefix=new_prefix)
            else:
                output += string_difference(index, original_value, new_value, pfx=prefix)

    if not new_line:
        output = output.strip()
    return output


def static_url(filename):
    file_path = Path(current_app.static_folder, filename)

    minified_path = file_path.with_name(file_path.stem + ".min" + file_path.suffix)
    if minified_path.exists():
        file_path = minified_path
        filename = str(minified_path.relative_to(current_app.static_folder))

    try:
        version = int(os.path.getmtime(file_path))
    except OSError:
        version = 0

    return url_for("static", filename=filename, v=version)


def create_payment(payment_data):
    new_payment = StripePayment(
        payment_intent=payment_data["payment_intent"],
        commission_id=payment_data["commission_id"],
        amount=payment_data["amount"],
        shipping_cost=payment_data["shipping_cost"],
        full_name=payment_data["full_name"],
        address=payment_data["address"],
        email=payment_data["email"],
        time=payment_data["time"],
    )

    try:
        db.session.add(new_payment)
        db.session.flush()
    except IntegrityError:
        db.session.rollback()


def create_royal_mail_order(commission_id, full_name, address, email_address, price, order_date):
    api_endpoint = "https://api.parcel.royalmail.com/api/v1/orders"
    payload = {
        "items": [
            {
                "orderReference": commission_id,
                "recipient": {
                    "address": {
                        "fullName": full_name,
                        "addressLine1": address["line1"],
                        "addressLine2": address["line2"],
                        "city": address["city"],
                        "county": address["state"],
                        "postcode": address["postal_code"],
                        "countryCode": address["country"],
                    },
                    "emailAddress": email_address,
                },
                "packages": [
                    {
                        "weightInGrams": 200,
                        "packageFormatIdentifier": "smallParcel",
                        "contents": [
                            {
                                "name": "Paw-trait",
                                "quantity": 1,
                                "unitValue": round(price / 100),
                                "unitWeightInGrams": 200,
                            }
                        ],
                    }
                ],
                "orderDate": order_date,
                "subtotal": round(price / 100),
                "shippingCostCharged": round(app.config["SHIPPING_COST"] / 100, 2),
                "total": round((price + app.config["SHIPPING_COST"]) / 100, 2),
                "currencyCode": "GBP",
                "postageDetails": {
                    "sendNotificationsTo": "recipient",
                    "serviceCode": "TOLP48",
                    "receiveEmailNotification": True,
                    "receiveSmsNotification": False,
                    "requestSignatureUponDelivery": False,
                },
            }
        ]
    }

    response = requests.post(
        api_endpoint,
        headers={
            "Authorization": f"Bearer {app.config["ROYAL_MAIL_KEY"]}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        json=payload,
    )

    response_json = response.json()

    if response.status_code >= 400:
        app.logger.error(
            f"Error creating Royal Mail order: {response_json.get("code", response.status_code)} - MESSAGE: {response_json.get("message")} | DETAILS: {response_json.get("details")}"
        )


def get_log_entries():
    log_path = os.path.join(app.config["LOGS_DIRECTORY"], "app.log")

    if not os.path.isfile(log_path):
        abort(404)

    try:
        with open(log_path, "r") as file:
            logs = file.read().strip()
    except Exception as error:
        return f"There was an error trying to access logs with error: {error}"

    LOGS_READ_PATTERN = r"\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3}].*LOGS READ\n?"
    DATE_PATTERN = r"(?=\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3}])"

    raw_clear_periods = re.split(LOGS_READ_PATTERN, logs)[::-1]
    clear_periods = []

    for raw_log in raw_clear_periods:
        period = re.split(DATE_PATTERN, raw_log)
        entries = [e.strip() for e in period if e.strip()]
        entries = entries[::-1]
        clear_periods.append(entries)

    new_logs = clear_periods[0]
    seen_logs = flatten_list(clear_periods[1:])

    return new_logs, seen_logs


def parse_log_entries(log_entries):
    HEADER_PATTERN = r"\[(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2}),\d+\]\s+(ERROR|WARNING|INFO|DEBUG)\s+in\s+\S+\s+\((\w+)\):\s+(.+)"
    parsed_entries = {}
    for entry in log_entries:
        header_match = re.match(HEADER_PATTERN, entry, re.IGNORECASE)
        if header_match:
            header, *body = entry.split("\n", 1)
            date, time, level, source, title = header_match.groups()
            pretty_date = pretty_datetime(datetime.strptime(date, "%Y-%m-%d"))
            entry_data = {
                "time": time,
                "level": level,
                "source": source,
                "title": title,
                "body": body[0] if body else "",
            }
            if pretty_date in parsed_entries:
                parsed_entries[pretty_date].append(entry_data)
            else:
                parsed_entries[pretty_date] = [entry_data]

    return parsed_entries


def mark_logs_as_read():
    app.logger.info("LOGS READ")
