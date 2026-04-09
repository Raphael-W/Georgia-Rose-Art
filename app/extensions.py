from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_wtf import CSRFProtect
from flask_talisman import Talisman
from flask_limiter import Limiter

from flask_limiter.util import get_remote_address
from flask import request


def _get_client_ip():
    return request.headers.get("CF-Connecting-IP") or get_remote_address()


db = SQLAlchemy()
migrate = Migrate()
csrfProtect = CSRFProtect()
talisman = Talisman()
limiter = Limiter(_get_client_ip, default_limits=[])
