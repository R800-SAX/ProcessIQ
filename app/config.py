import os
from datetime import timedelta
from typing import ClassVar

import certifi
from dotenv import load_dotenv

load_dotenv()


def normalize_database_url(db_url: str) -> str:
    """Normalize mysql:// URIs to mysql+pymysql:// for SQLAlchemy."""
    if db_url.startswith("mysql://"):
        return "mysql+pymysql://" + db_url[len("mysql://") :]
    return db_url


def build_engine_options(db_url: str) -> dict:
    """Build SQLAlchemy engine options with dynamic certifi SSL for PyMySQL."""
    options: dict = {
        "pool_pre_ping": True,
        "pool_recycle": 280,
    }
    if db_url.startswith("mysql+pymysql://"):
        options["pool_size"] = int(os.environ.get("DB_POOL_SIZE", "3"))
        options["max_overflow"] = int(os.environ.get("DB_MAX_OVERFLOW", "2"))
        options["connect_args"] = {
            "ssl_ca": certifi.where(),
            "ssl_verify_cert": True,
            "ssl_verify_identity": True,
        }
    return options


_IS_EPHEMERAL_CLOUD = bool(os.environ.get("VERCEL") or os.environ.get("RENDER"))
_DEFAULT_DB_URL = normalize_database_url(
    os.environ.get("DATABASE_URL", "sqlite:///processiq_dev.db")
)
_DEFAULT_UPLOAD_DIR = os.environ.get(
    "UPLOAD_DIR",
    "/tmp/processiq_instance/uploads"
    if _IS_EPHEMERAL_CLOUD
    else "instance/uploads",
)
_REDIS_URL = os.environ.get("REDIS_URL", "").strip()


class BaseConfig:
    """Base configuration shared across all environments."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-insecure-secret-key")
    SQLALCHEMY_DATABASE_URI = _DEFAULT_DB_URL
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS: ClassVar[dict] = build_engine_options(_DEFAULT_DB_URL)

    REDIS_URL = _REDIS_URL
    CELERY_BROKER_URL = os.environ.get(
        "CELERY_BROKER_URL", _REDIS_URL or "memory://"
    )
    CELERY_RESULT_BACKEND = os.environ.get(
        "CELERY_RESULT_BACKEND", _REDIS_URL or "cache+memory://"
    )
    TASKS_EAGER = (
        os.environ.get("TASKS_EAGER", "true").lower() == "true"
        or not bool(_REDIS_URL)
    )

    STORAGE_BACKEND = os.environ.get("STORAGE_BACKEND", "local")
    UPLOAD_DIR = _DEFAULT_UPLOAD_DIR
    MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "25"))
    MAX_CONTENT_LENGTH = MAX_UPLOAD_MB * 1024 * 1024
    MAX_EVENT_ROWS = int(os.environ.get("MAX_EVENT_ROWS", "250000"))

    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
    GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "")
    AI_ENABLED = os.environ.get("AI_ENABLED", "false").lower() == "true"

    APP_TIMEZONE = os.environ.get("APP_TIMEZONE", "UTC")
    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=12)
    WTF_CSRF_ENABLED = True

    RATELIMIT_STORAGE_URI = _REDIS_URL or "memory://"


class DevelopmentConfig(BaseConfig):
    """Local development configuration."""

    DEBUG = True
    SESSION_COOKIE_SECURE = False


class TestingConfig(BaseConfig):
    """Test suite configuration."""

    TESTING = True
    DEBUG = False
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "TEST_DATABASE_URL", "sqlite:///:memory:"
    )
    SQLALCHEMY_ENGINE_OPTIONS: ClassVar[dict] = {
        "pool_pre_ping": True,
    }
    WTF_CSRF_ENABLED = False
    TASKS_EAGER = True
    RATELIMIT_ENABLED = False
    RATELIMIT_STORAGE_URI = "memory://"


class ProductionConfig(BaseConfig):
    """Production configuration with strict secret and cookie checks."""

    DEBUG = False
    SESSION_COOKIE_SECURE = True
    RATELIMIT_STORAGE_URI = _REDIS_URL or "memory://"

    @classmethod
    def validate(cls) -> None:
        secret = os.environ.get("SECRET_KEY", "")
        if not secret or secret == "replace-with-random-secret":
            raise RuntimeError("Production requires a strong SECRET_KEY.")
        if not os.environ.get("DATABASE_URL"):
            raise RuntimeError("Production requires DATABASE_URL.")


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
