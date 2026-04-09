import pytest
from pathlib import Path
from io import BytesIO
from PIL import Image

from app import create_app
from app.extensions import db
from app.security import register_device_id, sign_device_id
from app.logic import create_commission, create_image_link
from app.models import VerifiedDevice, Commission, Photo


def _setup_test_photos_directory(app, tmp_path, exist_ok=False):
    reference_dir = tmp_path / "reference"
    reference_dir.mkdir(exist_ok=exist_ok)

    submission_dir = tmp_path / "submission"
    submission_dir.mkdir(exist_ok=exist_ok)

    quarantine_dir = tmp_path / "quarantine"
    quarantine_dir.mkdir(exist_ok=exist_ok)

    app.config["REFERENCE_PHOTOS"] = str(reference_dir)
    app.config["SUBMISSION_PHOTOS"] = str(submission_dir)
    app.config["QUARANTINE"] = str(quarantine_dir)


@pytest.fixture
def client(app):
    with app.test_client() as client:
        yield client


@pytest.fixture()
def apply_valid_signed_cookie(app, client):
    def _apply(device_id=None, dev=False):
        if device_id is None:
            device_id = "device-123"
        register_device_id(device_id)

        device = VerifiedDevice.query.filter_by(device_id=device_id).first()
        device.dev = False  # the first device is a dev by default, this overrides

        if dev:
            device.dev = True

        signed_cookie = sign_device_id(device_id)
        client.set_cookie("device_id", signed_cookie)

    return _apply


@pytest.fixture()
def setup_test_photos_directory(app, client, tmp_path, monkeypatch):
    def _create(exist_ok=False):
        _setup_test_photos_directory(app, tmp_path, exist_ok=exist_ok)
        monkeypatch.setitem(app.config, "REFERENCE_PHOTOS", app.config["REFERENCE_PHOTOS"])
        monkeypatch.setitem(app.config, "SUBMISSION_PHOTOS", app.config["SUBMISSION_PHOTOS"])
        monkeypatch.setitem(app.config, "QUARANTINE", app.config["QUARANTINE"])

    return _create


def _create_test_commission():
    form_data = {
        "first_name": "Test",
        "last_name": "Person",
        "email": "test@test.com",
        "phone": "07123456789",
        "pet_name": "Test",
        "pet_type": "Test",
        "details": "This is a test commission",
    }

    commission = create_commission(form_data)
    return commission


@pytest.fixture()
def create_test_commission():
    return _create_test_commission


def _fake_jpeg():
    buf = BytesIO()
    Image.new("RGB", (10, 10), "white").save(buf, format="JPEG")
    buf.seek(0)
    return buf.getvalue()


@pytest.fixture
def fake_jpeg():
    return _fake_jpeg()


@pytest.fixture
def fake_jpeg_2():
    buf = BytesIO()
    img = Image.new("RGB", (10, 10), "black")
    img.save(buf, format="JPEG")
    buf.seek(0)
    return buf.getvalue()


@pytest.fixture
def invalid_jpeg():
    data = b"\xff\xd8" + b"CORRUPTED_DATA_NOT_A_REAL_JPEG"
    return data


def _create_test_image(image_data, photo_id=None, commission_id=None, photo_type="reference"):
    if commission_id:
        commission = Commission.query.filter_by(id=commission_id).first()
    else:
        commission = _create_test_commission()

    if photo_id:
        photo = Photo.query.filter_by(id=photo_id).first()
    else:
        photo = create_image_link(commission.id, photo_type)

    image_path = Path(photo.get_path())
    image_path.write_bytes(image_data)

    return photo


@pytest.fixture()
def create_test_image(app, setup_test_photos_directory):
    def _create(image_data, photo_id=None, commission_id=None, photo_type="reference"):
        setup_test_photos_directory(exist_ok=True)
        return _create_test_image(
            image_data, photo_id=photo_id, commission_id=commission_id, photo_type=photo_type
        )

    return _create


@pytest.fixture
def app(tmp_path):
    env_file = tmp_path / ".env"
    app = create_app(config_name="TestConfig", temp_env_path=env_file)
    app.config.update(TESTING=True)

    _setup_test_photos_directory(app, tmp_path)

    with app.app_context():
        db.create_all()

        _create_test_commission()

        completed = _create_test_commission()
        completed.completion_date = "2000-01-01T00:00:00"
        _create_test_image(_fake_jpeg(), commission_id=completed.id, photo_type="submission")

        db.session.commit()
        yield app
        db.drop_all()
