# config.py
import os


class BaseConfig:
    ROOT_PATH = os.path.dirname(os.path.abspath(__file__))
    APP_PATH = os.path.join(ROOT_PATH, "app")
    INSTANCE_PATH = os.path.join(ROOT_PATH, "instance")

    LOCAL = False
    MAX_CONTENT_LENGTH = 20 * 25 * 1024 * 1024  # 20 x 25MB photos
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///georgiarose.db"

    SHIPPING_COST = 355

    CONTACT_EMAIL = "contact@georgiarose.art"

    DOMAIN = "https://georgiarose.art"

    SCHEMA_DIRECTORY = os.path.join(APP_PATH, "schemas")
    LOGS_DIRECTORY = os.path.join(INSTANCE_PATH, "logs")

    REFERENCE_PHOTOS = os.path.join(INSTANCE_PATH, "photos/reference")
    SUBMISSION_PHOTOS = os.path.join(INSTANCE_PATH, "photos/submission")
    QUARANTINE = os.path.join(INSTANCE_PATH, "photos/quarantine")

    SETTINGS_FILE = os.path.join(INSTANCE_PATH, "settings.json")
    WATERMARK = os.path.join(APP_PATH, "assets/watermark.png")

    ENV_VALUES = {
        "required": [
            "REGISTRATION_KEY",
            "SECRET_KEY",
            "ACCEPT_NEW_DEVICES",
            "GEORGIAROSE_LOGIN_EMAIL",
            "GEORGIAROSE_EMAIL_PASSWORD",
            "STRIPE_API_KEY",
            "STRIPE_PUBLIC_API_KEY",
            "STRIPE_ENDPOINT_SECRET",
            "STRIPE_ACCOUNT_ID",
            "ROYAL_MAIL_KEY",
        ],
        "optional": [
            "R2_ACCOUNT_ID",
            "R2_ACCESS_KEY_ID",
            "R2_SECRET_ACCESS_KEY",
            "R2_BUCKET_NAME",
            "MAILSAC_API_KEY",
        ],
    }

    DEVICE_ACCESS_TIME = 60 * 60 * 24 * 30

    DEFAULT_COMMISSION_PRICE = 4500

    RATELIMIT_ENABLED = True

    FORCE_EMAIL_SENDING = False  # Used for testing


class LocalConfig(BaseConfig):
    LOCAL = True
    DEVELOPMENT = True
    TALISMAN_FORCE_HTTPS = False
    SESSION_COOKIE_SECURE = False
    DOMAIN = "http://127.0.0.1:3124"
    CONTACT_EMAIL = "georgiaroseart@mailsac.com"
    RATELIMIT_ENABLED = False


class DevConfig(LocalConfig):
    DEBUG = True


class TestConfig(LocalConfig):
    TESTING = True
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"


class ProdConfig(BaseConfig):
    DEVELOPMENT = False
    DEBUG = False
    SESSION_COOKIE_SECURE = True
    TALISMAN_FORCE_HTTPS = True
