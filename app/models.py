from __future__ import annotations

from sqlalchemy import text, null
from sqlalchemy.dialects.sqlite import DATETIME
import os
from PIL import Image, ImageOps, ImageFilter
import pillow_avif
import pillow_heif
from datetime import datetime, timezone
import json
from math import ceil

from app import db
import app.logic as logic
from flask import current_app as app


class BaseModel(db.Model):
    __abstract__ = True

    def to_dict(self):
        return {c.name: getattr(self, c.name) for c in self.__table__.columns}

    def to_context(self):
        return self.to_dict()


class Commission(BaseModel):
    __tablename__ = "commissions"
    __table_args__ = (
        db.Index("idx_commissions_completion_date", "completion_date"),
        db.Index("idx_commissions_hide_completion", "hide", "completion_date"),
        db.Index("idx_commissions_selected_reference", "selected_reference"),
    )

    id = db.Column(db.String, primary_key=True, server_default=text("lower(hex(randomblob(16)))"))
    first_name = db.Column(db.String, nullable=False)
    last_name = db.Column(db.String, nullable=False)
    email = db.Column(db.String, nullable=False)
    phone = db.Column(db.String, nullable=False)
    pet_name = db.Column(db.String, nullable=False)
    pet_type = db.Column(db.String, nullable=False)
    details = db.Column(db.String)
    creation_date = db.Column(db.String, nullable=False, server_default=text("datetime('now')"))
    completion_date = db.Column(db.String)
    hide = db.Column(db.Boolean, nullable=False, server_default=db.text("0"))
    price = db.Column(db.Integer, nullable=False, server_default=db.text("0"))
    shipping_cost = db.Column(db.Integer, nullable=False, server_default=db.text("0"))
    other_paid = db.Column(db.Integer, nullable=False, server_default=db.text("0"))
    payment_note = db.Column(db.String)
    selected_reference = db.Column(db.String, db.ForeignKey("photos.id"), nullable=True)
    testimonial_first_name = db.Column(db.String, nullable=True)
    testimonial_last_name = db.Column(db.String, nullable=True)
    testimonial = db.Column(db.String, nullable=True)

    payments = db.relationship(
        "StripePayment",
        backref="commission",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def update(self, form_data, admin=False):
        self.first_name = form_data["first_name"]
        self.last_name = form_data["last_name"]
        self.email = form_data["email"]
        self.phone = form_data["phone"]
        self.pet_name = form_data["pet_name"]
        self.pet_type = form_data["pet_type"]
        self.details = form_data["details"]

        if admin:
            self.price = form_data["price"]
            self.shipping_cost = form_data["shipping_cost"]
            self.other_paid = form_data["other_paid"]
            self.payment_note = form_data["payment_note"]
            self.selected_reference = form_data.get("selected_reference")
            self.testimonial_first_name = form_data.get("testimonial_first_name")
            self.testimonial_last_name = form_data.get("testimonial_last_name")
            self.testimonial = form_data.get("testimonial")

    def set_completion(self, status):
        if status:
            if self.completion_date is None:
                self.completion_date = datetime.now(timezone.utc).isoformat()
        else:
            self.completion_date = None

    def is_paid_for(self):
        stripe_payments = StripePayment.query.filter_by(commission_id=self.id).all()

        other_paid = self.other_paid
        stripe_paid = sum([t.amount + t.shipping_cost for t in stripe_payments])
        paid = other_paid + stripe_paid

        total_price = self.price + self.shipping_cost
        return paid >= total_price

    def get_selected_reference(self):
        return Photo.query.filter_by(id=self.selected_reference, type="reference").first()

    def get_photos(self, photo_type: str = None) -> list[Photo]:
        if photo_type:
            return Photo.query.filter_by(commission_id=self.id, type=photo_type).all()
        else:
            return Photo.query.filter_by(commission_id=self.id).all()

    def get_photo_ids(self, photo_type, single=False):
        photos = self.get_photos(photo_type)
        photo_ids = [r.id for r in photos]

        if single:
            return logic.pick_singular(photo_ids)

        return photo_ids

    def get_photo_details(self, photo_type, single=False):
        photos = self.get_photos(photo_type)

        photo_details = []
        for photo in photos:
            photo_details.append(photo.get_details())

        if single:
            return logic.pick_singular(photo_details)

        return photo_details

    def get_full_name(self):
        full_name = self.first_name
        if self.last_name:
            full_name += " " + self.last_name

        return full_name

    def to_context(self):
        commission_dict = self.to_dict()
        commission_dict["reference_photos"] = self.get_photo_ids("reference")
        commission_dict["paid_for"] = self.is_paid_for()

        stripe_payments = StripePayment.query.filter_by(commission_id=self.id).all()
        stripe_payments_dict = [payment.to_dict() for payment in stripe_payments]

        for payment in stripe_payments_dict:
            payment["address"] = json.loads(payment["address"])
            payment["time"] = logic.pretty_datetime(payment["time"], time=True)

        commission_dict["stripe_payments"] = stripe_payments_dict

        commission_dict["request_date"] = logic.pretty_iso(self.creation_date)

        if self.completion_date:
            commission_dict["pretty_submission"] = logic.pretty_iso(self.completion_date)
        else:
            commission_dict["pretty_submission"] = None

        commission_dict["reference_photo"] = logic.pick_singular(self.get_photo_ids("reference"))
        commission_dict["submission_photo"] = logic.pick_singular(self.get_photo_ids("submission"))

        return commission_dict

    def add_photos(self, paths, photo_type):
        temp_photos = []
        photos = []

        for photo in paths:
            try:
                temp_photos.append(logic.process_commission_photo(photo, self.id, photo_type))
            except Exception as error:
                raise ValueError(error)

        for safe_temp, final_path, photo in temp_photos:
            os.replace(safe_temp, final_path)
            photos.append(photo)

        return photos

    def add_photo(self, path, photo_type):
        return logic.pick_singular(self.add_photos([path], photo_type))

    def remove_photos(self, photos_to_delete=None):
        photos = self.get_photos()

        if photos_to_delete is not None:
            photos = list(filter(lambda x: x in photos, photos_to_delete))

        image_type_mapping = {
            "reference": app.config["REFERENCE_PHOTOS"],
            "submission": app.config["SUBMISSION_PHOTOS"],
        }

        for photo in photos:
            try:
                sub_path = image_type_mapping[photo.type]
                photo_path = os.path.join(sub_path, f"{photo.id}.jpg")
                if os.path.exists(photo_path):
                    os.remove(photo_path)

                for thumb_type in ("thumb", "small", "reduced", "large"):
                    thumb_path = os.path.join(sub_path, f"{photo.id}.{thumb_type}.webp")
                    if os.path.exists(thumb_path):
                        os.remove(thumb_path)

                db.session.delete(photo)
                db.session.flush()

            except Exception:
                app.logger.exception("Error trying to remove commission photo")

    def get_pretty_comparison(self, old_commission_data):
        # Get form differences
        new_form_data = self.to_dict()
        old_form_data = old_commission_data["data"]

        new_completion_date = new_form_data["completion_date"]
        old_completion_date = old_form_data["completion_date"]

        # Make completion date pretty
        if new_completion_date:
            dt = datetime.fromisoformat(new_completion_date)
            new_form_data["completion_date"] = dt.strftime("%d/%m/%y %H:%M")

        if old_completion_date:
            dt = datetime.fromisoformat(old_completion_date)
            old_form_data["completion_date"] = dt.strftime("%d/%m/%y %H:%M")

        # Make prices pretty
        for price_field in ("price", "other_paid", "shipping_cost"):
            pretty_price = "£{:.2f}".format(old_form_data[price_field] / 100)
            old_form_data[price_field] = pretty_price

        for price_field in ("price", "other_paid", "shipping_cost"):
            pretty_price = "£{:.2f}".format(new_form_data[price_field] / 100)
            new_form_data[price_field] = pretty_price

        output = logic.get_json_differences(
            old_form_data, new_form_data, ignore=("selected_reference",)
        )

        # Append differenc in selected reference
        if old_form_data["selected_reference"] != new_form_data["selected_reference"]:
            output += "Updated selected reference image\n"

        # Appending reference photo differences
        current_references = self.get_photo_ids("reference")

        added_refs = len(set(current_references) - set(old_commission_data["references"]))
        removed_refs = len(set(old_commission_data["references"]) - set(current_references))

        if added_refs > 0:
            output += f"Added {added_refs} reference photo{logic.s(added_refs)}\n"
        if removed_refs > 0:
            output += f"Removed {removed_refs} reference photo{logic.s(removed_refs)}\n"

        # Appending submission photo differences
        current_submission = self.get_photo_ids("submission")
        if (len(current_submission) + len(old_commission_data["submission"])) == 1:
            if len(current_submission) > len(old_commission_data["submission"]):
                output += "Added submission photo\n"
            elif len(current_submission) < len(old_commission_data["submission"]):
                output += "Removed submission photo\n"
        elif current_submission != old_commission_data["submission"]:
            output += "Updated submission photo\n"

        return output.strip()


class Photo(BaseModel):
    __tablename__ = "photos"
    __table_args__ = (db.Index("idx_photos_commission_id_type", "commission_id", "type"),)

    id = db.Column(db.String, primary_key=True, server_default=text("lower(hex(randomblob(16)))"))
    commission_id = db.Column(
        db.String,
        db.ForeignKey(
            "commissions.id",
            ondelete="CASCADE",
            name="fk_photos_commission_id_commissions",
        ),
        nullable=False,
    )
    type = db.Column(db.String, nullable=False)
    width = db.Column(db.Integer, nullable=False, server_default=db.text("0"))
    height = db.Column(db.Integer, nullable=False, server_default=db.text("0"))

    def get_path(self):
        photo_type_mapping = {
            "reference": app.config["REFERENCE_PHOTOS"],
            "submission": app.config["SUBMISSION_PHOTOS"],
        }

        base_path = photo_type_mapping[self.type]
        return os.path.join(base_path, f"{self.id}.jpg")

    def get_details(self):
        photo_width, photo_height = self.get_image_size()

        commission = logic.get_commission(self.commission_id)

        return {
            "id": self.id,
            "width": photo_width,
            "height": photo_height,
            "title": commission.pet_name,
            "selected": (commission.selected_reference == self.id),
            "reference": commission.selected_reference,
            "commission_id": commission.id,
        }

    def make_thumbnails(self, modes=("thumb", "small", "reduced", "large")):
        size_map = {"thumb": 400, "small": 800, "reduced": 1200, "large": 2400}
        save_map = {
            "reference": app.config["REFERENCE_PHOTOS"],
            "submission": app.config["SUBMISSION_PHOTOS"],
        }
        photo_folder = save_map[self.type]
        source_path = os.path.join(photo_folder, f"{self.id}.jpg")

        with Image.open(source_path) as img:
            img = img.convert("RGB")
            for mode in modes:
                if mode not in size_map:
                    continue

                image_size = size_map[mode]
                output_path = os.path.join(photo_folder, f"{self.id}.{mode}.webp")

                sized = img.copy()
                sized.thumbnail((image_size, image_size), Image.Resampling.LANCZOS)
                sized = sized.filter(ImageFilter.UnsharpMask(radius=1.2, percent=120, threshold=3))
                sized.save(output_path, "WEBP", quality=80, method=6, optimize=True)

    def make_thumbnail(self, mode):
        self.make_thumbnails(modes=(mode,))

    def get_thumbnail_path(self, mode):
        photo_type_mapping = {
            "reference": app.config["REFERENCE_PHOTOS"],
            "submission": app.config["SUBMISSION_PHOTOS"],
        }

        base_path = photo_type_mapping[self.type]

        if mode in ("thumb", "small", "reduced", "large"):
            image_filename = f"{self.id}.{mode}.webp"
            image_path = os.path.join(base_path, image_filename)
            if not os.path.isfile(image_path):
                self.make_thumbnail(mode)

            return image_path
        return None

    def get_image_size(self):
        if (not self.width) or (not self.height):
            image_type_mapping = {
                "reference": app.config["REFERENCE_PHOTOS"],
                "submission": app.config["SUBMISSION_PHOTOS"],
            }

            path = os.path.join(image_type_mapping[self.type], f"{self.id}.jpg")
            self.width, self.height = logic.get_image_size(path)
            db.session.commit()

        return self.width, self.height


class VerifiedDevice(BaseModel):
    __tablename__ = "verifiedDevices"
    __table_args__ = (db.Index("idx_verified_devices_block_dev", "block", "dev"),)

    device_id = db.Column(db.String, primary_key=True)
    registered = db.Column(db.String, nullable=False, server_default=text("datetime('now')"))
    last_renewed = db.Column(db.String, server_default=text("datetime('now')"))
    dev = db.Column(db.Boolean, nullable=False, server_default=db.text("0"))
    block = db.Column(db.Boolean, nullable=False, server_default=db.text("0"))
    label = db.Column(db.String, nullable=True)

    def get_events(self, newest_first):
        sorting = Event.time
        if newest_first:
            sorting = Event.time.desc()

        return Event.query.filter_by(actor=self.device_id).order_by(sorting).all()

    def to_context(self):
        def add_pretty_values(basic_dict):
            time_since_seen = logic.pretty_past_date(datetime.fromisoformat(self.last_renewed))
            basic_dict["time_since_seen"] = time_since_seen

            time_since_registered = logic.pretty_past_date(datetime.fromisoformat(self.registered))
            basic_dict["time_since_registered"] = time_since_registered

            if basic_dict["label"] is None:
                basic_dict["label"] = "Unnamed Device"

            return basic_dict

        def get_activity(events):
            activity = [0 for _ in range(7)]

            for event in events:
                if event.success:
                    days_ago = (
                        datetime.now(timezone.utc).date()
                        - event.time.replace(tzinfo=timezone.utc).date()
                    ).days

                    if days_ago <= 6:
                        activity[6 - days_ago] += 0.34
            activity = [min(ceil(count), 6) for count in activity]

            return activity

        all_activity = self.get_events(newest_first=True)

        device_dict = self.to_dict()
        device_dict = add_pretty_values(device_dict)

        device_dict["activity"] = get_activity(all_activity)
        device_dict["events"] = [event.to_context() for event in all_activity]

        return device_dict


class Event(BaseModel):
    __tablename__ = "events"
    __table_args__ = (
        db.Index("idx_events_actor", "actor"),
        db.Index("idx_events_action_actor", "action", "actor"),
        db.Index("idx_events_actor_time", "actor", "time"),
    )

    id = db.Column(db.Integer, primary_key=True)
    action = db.Column(db.String, nullable=False)
    time = db.Column(DATETIME, server_default=text("datetime('now')"), nullable=False)
    actor = db.Column(db.String, nullable=True)
    entity = db.Column(db.String, nullable=True)
    success = db.Column(db.Boolean, nullable=False, server_default=db.text("1"))
    message = db.Column(db.String, nullable=True)
    headers = db.Column(db.String, nullable=True)

    def get_pretty_action(self):
        conversion = {
            "commission.create": "Create Commission",
            "commission.update": "Update Commission",
            "commission.view": "View Commission",
            "commission.delete": "Delete Commission",
            "commission.mark_status": "Set Commission Completion Status",
            "commission.hidden": "Hide Commission",
            "commission.unhidden": "Show Commission",
            "device.register": "Register Device",
            "device.rename": "Rename Device",
            "device.blocked": "Block Device",
            "device.unblocked": "Unblocked Device",
            "device.delete": "Delete Device",
            "settings.update": "Update Settings",
            "secret-key-regenerated": "Regenerate Secret Key",
            "registration-key-regenerated": "Regenerate Registration Key",
            "accept_new_devices.toggle": "Toggle Accepting New Devices",
        }

        return conversion.get(self.action, self.action)

    def to_context(self):
        event_dict = self.to_dict()
        event_dict["time_since"] = logic.pretty_past_date(self.time)
        event_dict["action_pretty"] = self.get_pretty_action()
        event_dict["entity_label"] = None
        event_dict["entity_link"] = None

        entity_type = self.action.split(".")[0]
        if entity_type == "commission":
            event_commission = logic.get_commission(self.entity)
            if event_commission:
                event_dict["entity_label"] = event_commission.pet_name
                event_dict["entity_link"] = f"/admin/commission/view/{self.entity}"
            else:
                event_dict["entity_label"] = "[Deleted Commission]"

        elif entity_type == "device":
            if self.entity is not None:
                event_device = logic.get_device(self.entity)
                if event_device:
                    event_dict["entity_label"] = event_device.label
                    event_dict["entity_link"] = f"/dev/device/view/{self.entity}"
                else:
                    event_dict["entity_label"] = "[Deleted Device]"

        if not event_dict["entity_label"]:
            if self.entity is None:
                event_dict["entity_label"] = "—"
            else:
                event_dict["entity_label"] = self.entity

        return event_dict


class StripePayment(BaseModel):
    __tablename__ = "payments"
    __table_args__ = (db.Index("idx_payments_commission_id", "commission_id"),)

    payment_intent = db.Column(db.String, primary_key=True)
    commission_id = db.Column(
        db.String, db.ForeignKey("commissions.id", ondelete="CASCADE"), nullable=False
    )
    amount = db.Column(db.Integer, nullable=False)
    shipping_cost = db.Column(db.Integer, nullable=False, server_default=db.text("0"))
    full_name = db.Column(db.String, nullable=False)
    address = db.Column(db.String, nullable=False)
    email = db.Column(db.String, nullable=False)
    time = db.Column(DATETIME, server_default=text("datetime('now')"), nullable=False)
