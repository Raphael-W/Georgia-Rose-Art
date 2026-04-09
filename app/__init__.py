import logging
from logging.handlers import RotatingFileHandler
from datetime import datetime, timezone

from sqlalchemy.log import rootlogger
from sqlalchemy import event
from sqlalchemy.engine import Engine
from werkzeug.exceptions import HTTPException
from flask import Flask, render_template
from pathlib import Path
import stripe
import os
from dotenv import dotenv_values

from flask import request, g
from werkzeug.exceptions import MethodNotAllowed

from .extensions import db, migrate, csrfProtect, talisman, limiter
from .security import (
    is_device_verified,
    get_device_id,
    is_developer,
    generate_registration_key,
    generate_secret_key,
)
from .logic import static_url


class NewLogCounter(logging.Handler):
    def __init__(self):
        super().__init__()
        self.count = 0

    def init_count(self, app):
        with app.app_context():
            new_logs, seen_logs = logic.get_log_entries()
            self.count = len(new_logs)

    def emit(self, record):
        if record.message == "LOGS READ":
            self.count = 0
        else:
            self.count += 1


log_counter = NewLogCounter()


def configure_logging(app, config_name):
    if app.config.get("TESTING", False):
        return

    log_dir = Path(app.config["LOGS_DIRECTORY"])
    log_dir.mkdir(exist_ok=True)

    log_path = log_dir / "app.log"

    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=1_000_000,  # ~1MB
        backupCount=5,  # keep 5 old files: app.log.1, app.log.2...
    )

    formatter = logging.Formatter(
        "[%(asctime)s] %(levelname)s in %(module)s (%(funcName)s): %(message)s"
    )

    file_handler.setFormatter(formatter)

    if app.config.get("DEV", False):
        level = logging.DEBUG
    else:
        level = logging.INFO

    file_handler.setLevel(level)
    app.logger.addHandler(log_counter)
    log_counter.init_count(app)

    if config_name == "ProdConfig":
        root_logger = logging.getLogger()
        root_logger.setLevel(level)
        root_logger.addHandler(file_handler)
    else:
        app.logger.setLevel(level)
        app.logger.addHandler(file_handler)

    logging.getLogger("stripe").setLevel(logging.WARNING)


def create_app(config_name="DevConfig", temp_env_path=None):
    app = Flask(__name__)

    app.config.from_object(f"config.{config_name}")

    env_path = Path(__file__).parent.parent / ".env"
    if temp_env_path:
        if env_path.exists():
            temp_env_path.write_text(env_path.read_text())
        env_path = temp_env_path

    env_path.touch(exist_ok=True)
    env_values = dotenv_values(dotenv_path=env_path)

    env_content = env_path.read_text()
    add_new_line = not (env_content.endswith("\n") or (not env_content))
    with open(env_path, "a") as env:
        if add_new_line:
            env.write("\n")
        for key_type in app.config["ENV_VALUES"].values():
            for key in key_type:
                if key not in env_values:
                    default = ""
                    if key == "REGISTRATION_KEY":
                        default = generate_registration_key()
                    elif key == "SECRET_KEY":
                        default = generate_secret_key()
                    elif key == "ACCEPT_NEW_DEVICES":
                        default = "True"

                    env.write(f"{key}={'\"'+default+'\"' if default else ''}\n")

    app.config["ENV_PATH"] = env_path

    env_values = dotenv_values(dotenv_path=app.config["ENV_PATH"])
    for key in env_values:
        app.config[key] = env_values[key]
        if key == "ACCEPT_NEW_DEVICES":
            app.config[key] = env_values[key] == "True"

    if not app.config["TESTING"]:
        missing_values = []
        for key in env_values:
            if (env_values[key] == "") and (key in app.config["ENV_VALUES"]["required"]):
                missing_values.append(key)

        if len(missing_values) > 0:
            missing_values_string = ", ".join(missing_values)
            raise ValueError(
                f"The following values in your .env files are missing: {missing_values_string}"
            )

    # Extensions
    db.init_app(app)
    migrate.init_app(app, db)
    csrfProtect.init_app(app)
    limiter.init_app(app)

    stripe.api_key = app.config["STRIPE_API_KEY"]

    configure_logging(app, config_name)

    talisman.init_app(
        app,
        content_security_policy={
            "default-src": "'self'",
            "script-src": [
                "'self'",
                "'unsafe-inline'",
                "https://code.jquery.com",
                "https://js.stripe.com",
                "https://static.cloudflareinsights.com",
            ],
            "style-src": ["'self'", "'unsafe-inline'", "https://fonts.googleapis.com"],
            "font-src": ["'self'", "https://fonts.gstatic.com"],
            "img-src": ["'self'", "data:", "blob:"],
            "connect-src": ["'self'", "https://api.stripe.com"],
            "frame-src": "https://js.stripe.com",
        },
        force_https=app.config.get("TALISMAN_FORCE_HTTPS"),
        session_cookie_secure=app.config["SESSION_COOKIE_SECURE"],
    )

    Path(app.config["REFERENCE_PHOTOS"]).mkdir(parents=True, exist_ok=True)
    Path(app.config["SUBMISSION_PHOTOS"]).mkdir(parents=True, exist_ok=True)
    Path(app.config["SCHEMA_DIRECTORY"]).mkdir(parents=True, exist_ok=True)
    Path(app.config["QUARANTINE"]).mkdir(parents=True, exist_ok=True)

    Path(app.config["SETTINGS_FILE"]).touch(exist_ok=True)

    from app.routes.public import public_bp
    from app.routes.admin import admin_bp
    from app.routes.api import api_bp
    from app.routes.dev import dev_bp
    from app.routes.webhook import webhook_bp

    app.register_blueprint(public_bp)
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(api_bp, url_prefix="/api")
    app.register_blueprint(dev_bp, url_prefix="/dev")
    app.register_blueprint(webhook_bp, url_prefix="/webhook")

    @event.listens_for(Engine, "connect")
    def enable_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        if os.environ.get("RUNNING_MIGRATIONS") == "1":
            cursor.execute("PRAGMA foreign_keys=OFF;")
        else:
            cursor.execute("PRAGMA foreign_keys=ON;")

        cursor.close()

    @app.before_request
    def load_device():
        get_device_id()

    @app.context_processor
    def update_new_count():
        new_commission_count = 0
        new_dev_log_count = 0

        if is_device_verified():
            new_commission_count = logic.get_new_commission_count(g.device_id)

            if is_developer():
                new_dev_log_count = log_counter.count

        return {
            "new_commission_count": new_commission_count,
            "new_dev_log_count": new_dev_log_count,
        }

    @app.context_processor
    def inject_is_in_development():
        return {"development": app.config["DEVELOPMENT"]}

    @app.context_processor
    def inject_device_verification():
        return {"verified_device": is_device_verified(), "developer": is_developer()}

    @app.context_processor
    def inject_static_url():
        return dict(static_url=static_url)

    @app.context_processor
    def inject_now():
        return dict(now=datetime.now(timezone.utc))

    @app.errorhandler(Exception)
    def handle_errors(e):
        status_code = e.code if isinstance(e, HTTPException) else 500

        if status_code in (405,):
            status_code = 404

        if status_code not in (404, 405):
            app.logger.exception(e)

        return render_template("error.html", code=status_code), status_code

    return app
