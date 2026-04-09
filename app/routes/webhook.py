import json
from datetime import datetime, timezone
import stripe

from flask import Blueprint, jsonify, current_app as app, request, make_response, abort
import app.logic as logic
from app.models import db
from app.extensions import csrfProtect


webhook_bp = Blueprint("webhook", __name__, url_prefix="/webhook")
csrfProtect.exempt(webhook_bp)


@webhook_bp.route("/stripe", methods=["POST"])
def stripe_checkout_complete():
    payment_data = {}

    payload = request.data
    sig_header = request.headers.get("stripe-signature")

    try:
        event = stripe.Webhook.construct_event(
            payload, sig_header, app.config["STRIPE_ENDPOINT_SECRET"]
        )
    except stripe.error.SignatureVerificationError:
        return jsonify(success=False), 400

    if event and event["type"] == "checkout.session.completed":
        payment_intent = event["data"]["object"]

        payment_data["payment_intent"] = payment_intent["payment_intent"]
        payment_data["amount"] = payment_intent["amount_subtotal"]
        payment_data["shipping_cost"] = payment_intent["shipping_cost"]["amount_total"]
        payment_data["full_name"] = payment_intent["customer_details"]["name"]
        payment_data["address"] = json.dumps(payment_intent["customer_details"]["address"])
        payment_data["email"] = payment_intent["customer_details"]["email"]
        payment_data["time"] = datetime.fromtimestamp(payment_intent["created"], tz=timezone.utc)
        payment_data["commission_id"] = payment_intent["metadata"]["commission_id"]

        logic.create_payment(payment_data)

        logic.create_royal_mail_order(
            payment_data["commission_id"],  # commission_id
            payment_data["full_name"],  # full_name
            payment_intent["customer_details"]["address"],  # address
            payment_data["email"],  # email_address
            payment_data["amount"],
            payment_data["time"].strftime("%Y-%m-%dT%H:%M:%SZ"),
        )

        logic.send_payment_confirmation_email(
            payment_data["full_name"],
            payment_data["amount"],
            payment_data["shipping_cost"],
            payment_data["commission_id"],
            payment_data["payment_intent"],
        )

        db.session.commit()

    return jsonify(success=True), 200
