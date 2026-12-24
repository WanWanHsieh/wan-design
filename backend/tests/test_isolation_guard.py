import os
import socket

import pytest
from conftest import TEST_ENV
from db_guard import UnsafeTestDatabaseError, assert_safe_test_database_url
from sqlalchemy.engine import make_url

from app.core.config import Settings, settings
from app.db.session import engine


@pytest.mark.parametrize(
    "url",
    [
        "sqlite://",
        "sqlite:////tmp/x.db",
        "postgresql+psycopg://u:p@localhost:5432/shop_test",
        "postgresql+psycopg://u:p@127.0.0.1/test_shop",
    ],
)
def test_guard_accepts_local_test_databases(url):
    assert_safe_test_database_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://u:p@db.example.supabase.co:5432/shop_test",
        "postgresql+psycopg://u:p@pooler.example.com:6543/postgres",
        "postgresql+psycopg://u:p@localhost:5432/ecommerce",
        "postgresql+psycopg://u:p@localhost/shop_test?host=db.example.com",
        "postgresql+psycopg://u:p@localhost/shop_test?hostaddr=203.0.113.1",
        "postgresql+psycopg://u:p@/shop_test",
        "mysql://u:p@localhost/shop_test",
        "not a url",
    ],
)
def test_guard_rejects_everything_else(url):
    with pytest.raises(UnsafeTestDatabaseError):
        assert_safe_test_database_url(url)


def test_every_setting_is_pinned_so_dotenv_cannot_leak_in():
    # 新增設定欄位時,要一併加到 conftest.TEST_ENV
    assert set(Settings.model_fields) <= set(TEST_ENV)
    assert engine.url == make_url(os.environ["DATABASE_URL"])


def test_external_services_are_unconfigured():
    assert not settings.r2_configured
    assert not settings.line_configured
    assert not settings.smtp_configured


def test_outbound_sockets_are_blocked():
    with socket.socket() as sock, pytest.raises(RuntimeError):
        sock.connect(("203.0.113.1", 443))
