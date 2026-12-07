import pytest

from app import create_app
from app.config import ProductionConfig


def test_create_app_testing_config():
    app = create_app("testing")
    assert app.config["TESTING"] is True
    assert app.config["WTF_CSRF_ENABLED"] is False


def test_production_config_rejects_default_secret(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "replace-with-random-secret")
    monkeypatch.setenv("DATABASE_URL", "mysql+pymysql://u:p@127.0.0.1:3306/db")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        ProductionConfig.validate()
