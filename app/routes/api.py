import platform
import sys
from pathlib import Path

from flask import (
    Blueprint,
    jsonify,
    current_app as app,
    g,
    request,
    make_response,
    abort,
    send_file,
)
import json
from json import JSONDecodeError
import os
from datetime import datetime, timezone
from jsonschema import ValidationError

import stripe

import app.logic as logic
from app.models import db, Commission, VerifiedDevice, Photo
from app.extensions import csrfProtect, limiter
import app.security as security

from app.logic import log_event
from app.security import require_admin

api_bp = Blueprint("api", __name__, url_prefix="/api")


@api_bp.route("/device/register", methods=["POST"])
@limiter.limit("5 per hour")
def register_device():
    try:
        data = request.get_json()
        registration_key = data.get("registration_key")
        device_id = data.get("device_id")

        if device_id is None:
            if not app.config["ACCEPT_NEW_DEVICES"]:
                return "", 403

            device_id = security.generate_device_id()
        else:
            if not security.device_exists(device_id):
                device_id = security.generate_device_id()

        if not security.verify_registration_key(registration_key):
            return "", 401

        signed_device_id = security.sign_device_id(device_id)
        if not security.verify_device_id(device_id):
            security.register_device_id(device_id)

        response = make_response({"device_id": device_id})
        response.set_cookie(
            "device_id",
            signed_device_id,
            max_age=60 * 60 * 24 * 365,
            path="/",
            httponly=True,
            secure=not app.config["LOCAL"],
            samesite="Lax",
        )
        log_event("device.register", device_id, None)
        db.session.commit()
        return response, 200

    except Exception:
        app.logger.exception("Error registering new device")
        return "", 500


@api_bp.route("/commission/submit", methods=["POST"])
@limiter.limit("10 per day")
def request_commission():
    error_message = None

    sent_from_admin_page = request.form.get("admin", "False") == "True"
    admin = sent_from_admin_page and security.verify_device_id(g.device_id)

    commission_id = admin and request.form.get("id", None)

    modifying = bool(commission_id)
    action = {True: "commission.update", False: "commission.create"}[modifying]

    redirect_path = "/commission/success"

    # Abort if commission doesn't exist
    commission = None
    if commission_id:
        commission = logic.get_commission(commission_id, True)

    try:
        # Turn form data into workable dicts
        form_data = logic.create_commission_form_json(request.form, admin=admin)
        reference_photos = logic.create_form_files_json(request.files, field="pet_refs")
        submission_photo = logic.create_form_files_json(request.files, field="submission_photo")
        removed_photos = json.loads(request.form.get("removed_photos", "[]"))
        selected_reference = request.form.get("selected_reference")

        # Get selected reference
        try:
            if commission and (selected_reference in commission.get_photo_ids("reference")):
                form_data["selected_reference"] = selected_reference
            elif int(selected_reference) < len(reference_photos):
                selected_reference = int(selected_reference)
        except Exception as error:
            print(error)
            pass  # Invalid selected_reference given, can be ignored

        # Get updated reference photo count
        reference_photo_count = len(reference_photos)  # Uploaded in form
        if modifying:
            existing_references = commission.get_photo_ids("reference")
            reference_photo_count += len(existing_references)

            removed_references = list(filter(lambda x: x in existing_references, removed_photos))
            reference_photo_count -= len(removed_references)

        form_data["reference_count"] = reference_photo_count

        # Verify forms
        schema_folder = "commissions/" + {True: "admin", False: "public"}[admin] + "/"
        logic.validate_form(form_data, schema_folder + "general.json")
        logic.validate_form(reference_photos, schema_folder + "photo.json")

        old_commission_data = {}

        # Create commission
        if not modifying:
            commission = logic.create_commission(form_data)
            if admin:
                redirect_path = f"/admin/commission/view/{commission.id}"

        # Update commission
        else:
            redirect_path = f"/admin/commission/view/{commission.id}"
            old_commission_data = {
                "data": commission.to_dict(),
                "references": commission.get_photo_ids("reference"),
                "submission": commission.get_photo_ids("submission"),
            }

            commission.update(form_data, admin=admin)

        # Add reference photos + generate thumbnails
        reference_photo_paths = [p.get("path") for p in reference_photos]
        added_references = commission.add_photos(reference_photo_paths, "reference")

        # Set selected_reference
        if isinstance(selected_reference, int):
            selected_reference_id = added_references[selected_reference].id
            commission.selected_reference = selected_reference_id

        # Add submission photo + generate thumbs
        submission_photo = logic.pick_singular(submission_photo)
        old_submission_photos = commission.get_photos("submission")
        if submission_photo:
            submission_path = submission_photo["path"]
            submission = commission.add_photo(submission_path, "submission")
            submission.make_thumbnails()

            commission.remove_photos(old_submission_photos)

        if modifying:
            photos_to_remove = logic.get_photos_from_ids(removed_photos)
            commission.remove_photos(photos_to_remove)

        # Update completion status
        submission_exists = len(commission.get_photos("submission")) > 0
        commission.set_completion(submission_exists)

        # Log differences
        if modifying:
            differences_string = commission.get_pretty_comparison(old_commission_data)
            if differences_string != "":
                log_event(action, g.device_id, commission.id, message=differences_string)
            else:
                log_event(action, g.device_id, commission.id)

        # Public made a new commission - send an email
        allow_sending = (not app.config["TESTING"]) or app.config["FORCE_EMAIL_SENDING"]
        if (not modifying) and (not admin) and allow_sending:
            view_url = f"{app.config['DOMAIN']}/admin/commission/view/{commission.id}"
            logic.send_commission_email(logic.get_full_name(form_data), view_url)

        db.session.commit()

        return jsonify({"status": "ok", "redirect": redirect_path}), 200

    except ValidationError:
        error_message = "Please fill out entire form"
        app.logger.exception("Form failed schema validation")

    except ValueError:
        error_message = "There was a problem with your images"
        app.logger.exception("Failed to process images")

    except Exception:
        app.logger.exception("Commission error")

    db.session.rollback()
    logic.empty_quarantine()

    if error_message is None:
        error_message = "It seems an error has occurred, please try again later"

    return (
        jsonify(
            {
                "status": "error",
                "msg": error_message,
            }
        ),
        400,
    )


@api_bp.route("/commission/delete/<commission_id>", methods=["POST"])
@require_admin()
def delete_commission(commission_id):
    try:
        commission = logic.get_commission(commission_id, True)

        # Removes the foreign key constraint
        commission.selected_reference = None
        db.session.flush()

        commission.remove_photos()
        db.session.delete(commission)

        log_event("commission.delete", g.device_id, commission_id)

        return jsonify({"status": "ok"}), 200

    except Exception as error:
        app.logger.exception("Deletion Error")
        log_event(
            "commission.delete",
            g.device_id,
            commission_id,
            message=error,
            success=False,
        )
        return jsonify({"status": "error"}), 400

    finally:
        db.session.commit()


@api_bp.route("/message/submit", methods=["POST"])
@limiter.limit("10 per day")
def contact_message():
    error_message = None

    try:
        message_data = logic.create_contact_form_json(request.form)
        logic.validate_form(message_data, "contact/form.json")

        # pytest stops async functions from finishing
        logic.send_contact_email(message_data, send_async=not app.config["TESTING"])
        return jsonify({"status": "ok", "redirect": "/contact/success"}), 200

    except ValidationError as error:
        error_message = "Please fill out entire form"
        app.logger.warning(f"Invalid contact message form data: {error.message}")

    except Exception as error:
        app.logger.error(f"Contact Message Error: {error}")

    if error_message is None:
        error_message = "It seems an error has occurred, please try again later"
    return (
        jsonify(
            {
                "status": "error",
                "msg": error_message,
            }
        ),
        400,
    )


@api_bp.route("/device/rename/<device_id>", methods=["POST"])
@require_admin(dev=True)
def rename_device(device_id):
    try:
        device = logic.get_device(device_id, True)

        new_name = request.get_json().get("new_name", None)
        if not new_name:
            abort(400)

        old_name = device.label
        device.label = new_name
        if old_name != new_name:
            if old_name is None:
                old_name = "Unnamed Device"
            log_event(
                "device.rename",
                g.device_id,
                device_id,
                message=f"Renamed from '{old_name}' to '{new_name}'",
            )
        db.session.commit()
        return "", 200

    except Exception:
        app.logger.exception("Error renaming device")
        return "", 500


@api_bp.route("/device/delete/<device_id>", methods=["POST"])
@require_admin(dev=True)
def delete_device(device_id):
    try:
        device = VerifiedDevice.query.filter_by(device_id=device_id).first()
        if not device:
            abort(404)
        device_name = device.label
        if not device_name:
            device_name = "Unnamed Device"
        db.session.delete(device)

        log_event("device.delete", g.device_id, device_id, message=f"Deleted '{device_name}'")
        db.session.commit()
        return "", 200

    except Exception:
        app.logger.exception("Error deleting device")
        return "", 500


@api_bp.route("/device/toggle-block/<device_id>", methods=["POST"])
@require_admin(dev=True)
def block_device(device_id):
    try:
        device = VerifiedDevice.query.filter_by(device_id=device_id).first()
        if not device:
            abort(404)
        current_block_status = device.block
        device.block = not current_block_status
        if device.block:
            action = "blocked"
        else:
            action = "unblocked"

        log_event(f"device.{action}", g.device_id, device_id)
        db.session.commit()
        return jsonify({"status": action}), 200

    except Exception:
        app.logger.exception("Error toggling block for device")
        return "", 500


@api_bp.route("/device/toggle-dev/<device_id>", methods=["POST"])
@require_admin(dev=True)
def toggle_dev(device_id):
    try:
        device = VerifiedDevice.query.filter_by(device_id=device_id).first()
        if not device:
            abort(404)
        current_dev_status = device.dev
        device.dev = not current_dev_status
        if device.dev:
            action = "marked_dev"
        else:
            action = "unmarked_dev"

        log_event(f"device.{action}", g.device_id, device_id)
        db.session.commit()
        return jsonify({"status": action}), 200

    except Exception:
        app.logger.exception("Error toggling developer for device")
        return "", 500


@api_bp.route("/commission/toggle-hide/<commission_id>", methods=["POST"])
@require_admin()
def hide_submission(commission_id):
    try:
        commission = logic.get_commission(commission_id, True)
        current_hide_status = commission.hide
        commission.hide = not current_hide_status
        if commission.hide:
            action = "hidden"
        else:
            action = "unhidden"

        log_event(f"commission.{action}", g.device_id, commission_id)
        db.session.commit()
        return jsonify({"hidden": commission.hide}), 200

    except Exception:
        app.logger.exception("Error toggling hide for commission")
        return "", 500


@api_bp.route("/stripe/create-checkout-session/<commission_id>", methods=["POST"])
@limiter.limit("5 per hour")
def create_checkout_session(commission_id):
    try:
        commission = logic.get_commission(commission_id, True)

        if commission.is_paid_for():
            abort(404)

        session = stripe.checkout.Session.create(
            ui_mode="embedded_page",
            billing_address_collection="auto",
            shipping_address_collection={
                "allowed_countries": ["GB"],
            },
            shipping_options=[
                {
                    "shipping_rate_data": {
                        "type": "fixed_amount",
                        "fixed_amount": {
                            "amount": commission.shipping_cost,
                            "currency": "gbp",
                        },
                        "display_name": "Royal Mail 48 + cover",
                        "delivery_estimate": {
                            "minimum": {"unit": "business_day", "value": 2},
                            "maximum": {"unit": "business_day", "value": 2},
                        },
                    },
                },
            ],
            line_items=[
                {
                    "price_data": {
                        "currency": "gbp",
                        "product_data": {"name": f"Paw-trait of {commission.pet_name}"},
                        "unit_amount": commission.price,
                    },
                    "quantity": 1,
                },
            ],
            metadata={"commission_id": commission_id},
            payment_intent_data={
                "metadata": {
                    "Commission ID": commission_id,
                }
            },
            mode="payment",
            return_url=app.config["DOMAIN"] + "/return?session_id={CHECKOUT_SESSION_ID}",
        )
    except Exception as error:
        app.logger.exception(error)
        return jsonify({})

    return jsonify(clientSecret=session.client_secret)


@api_bp.route("/stripe/session-status", methods=["GET"])
@limiter.limit("5 per hour")
def session_status():
    session = stripe.checkout.Session.retrieve(request.args.get("session_id"))

    return jsonify(status=session.status, commission_id=session.metadata.get("commission_id"))


@api_bp.route("/update-settings", methods=["POST"])
@require_admin()
def update_settings():
    try:
        with open(app.config["SETTINGS_FILE"], "r") as file:
            try:
                old_settings = json.load(file)
            except JSONDecodeError:
                old_settings = {}

        settings = request.get_json()
        with open(app.config["SETTINGS_FILE"], "w") as file:
            json.dump(settings, file)

        differences = logic.get_json_differences(old_settings, settings, new_line=False)

        log_event(f"settings.update", g.device_id, None, differences)
        db.session.commit()

        return "", 200

    except Exception:
        app.logger.exception("Error updating settings")
        return "", 500


@api_bp.route("/watermark", methods=["POST"])
@require_admin()
@csrfProtect.exempt
def watermark_image():
    if "image" not in request.files:
        abort(400, "No image provided")

    file = request.files["image"]

    save_path = Path(app.config["QUARANTINE"] + "/pre-watermark-photo")
    output_path = Path(app.config["QUARANTINE"] + "/post-watermark_photo")

    file.save(save_path)

    try:
        logic.watermark_photo(save_path, output_path)

        return send_file(
            output_path,
            mimetype="image/jpeg",
            as_attachment=False,
            conditional=True,
        )
    except Exception:
        abort(415)

    finally:
        save_path.unlink(missing_ok=True)
        output_path.unlink(missing_ok=True)


@api_bp.route("/regenerate-secret-key", methods=["POST"])
@require_admin(dev=True)
def regenerate_secret_key():
    try:
        old_key = app.config["SECRET_KEY"]
        new_key = security.generate_secret_key()
        app.config["SECRET_KEY"] = new_key
        security.rewrite_env_from_config()

        log_event(f"secret-key-regenerated", g.device_id, None, f"{old_key} to {new_key}")
        db.session.commit()
        return security.refresh_device_cookie(make_response(), g.device_id), 200

    except Exception:
        app.logger.exception("Failed to regenerate secret key")
        return "Failed to regenerate secret key", 500


@api_bp.route("/regenerate-registration-key", methods=["POST"])
@require_admin(dev=True)
def regenerate_registration_key():
    try:
        old_key = app.config["REGISTRATION_KEY"]
        new_key = security.generate_registration_key()
        app.config["REGISTRATION_KEY"] = new_key
        security.rewrite_env_from_config()

        log_event(
            f"registration-key-regenerated",
            g.device_id,
            None,
            f"{old_key} to {new_key}",
        )
        db.session.commit()
        return "", 200

    except Exception:
        app.logger.exception("Failed to regenerate registration key")
        return "Failed to regenerate registration key", 500


@api_bp.route("/toggle-accept-new-devices", methods=["POST"])
@require_admin(dev=True)
def toggle_accept_new_devices():
    try:
        old_value = app.config["ACCEPT_NEW_DEVICES"]
        new_value = not old_value
        app.config["ACCEPT_NEW_DEVICES"] = new_value
        security.rewrite_env_from_config()

        log_event(
            f"accept_new_devices.toggle",
            g.device_id,
            None,
            f"{old_value} to {new_value}",
        )
        db.session.commit()
        return jsonify({"accepting": new_value}), 200

    except Exception:
        app.logger.exception("Failed to toggle accepting new devices")
        return "Failed to toggle accepting new devices", 500


@api_bp.route("/clear-logs", methods=["POST"])
@require_admin(dev=True)
def clear_logs():
    logic.mark_logs_as_read()
    return "", 200
