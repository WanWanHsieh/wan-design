"""測試隔離:本檔必須在任何 `app.*` import 之前完成環境設定。

backend/.env 指向正式環境,所以這裡做三層防護:
1. 匯入 app.core.config 時把工作目錄換到空的暫存目錄,`.env` 完全不會被讀到。
2. 所有設定值都由本檔指定,資料庫網址先過 db_guard,不合格立刻中止整個測試。
3. 擋掉所有非本機的 socket 連線,並把 LINE / SMTP / R2 換成假的。

預設用暫存目錄裡的 SQLite;要改用本機 PostgreSQL 請設定 TEST_DATABASE_URL。
(注意:測試會清空該資料庫的資料表。)
"""

import atexit
import os
import shutil
import socket
import sys
import tempfile
from datetime import UTC, datetime

import pytest
from db_guard import UnsafeTestDatabaseError, assert_safe_test_database_url

if "app.core.config" in sys.modules:
    pytest.exit("app 在測試隔離設定之前就被匯入,中止測試", returncode=3)

_TMP_DIR = tempfile.mkdtemp(prefix="shop-tests-")
atexit.register(shutil.rmtree, _TMP_DIR, ignore_errors=True)

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL") or (
    "sqlite:///" + os.path.join(_TMP_DIR, "test.db").replace("\\", "/")
)
try:
    assert_safe_test_database_url(TEST_DATABASE_URL)
except UnsafeTestDatabaseError as exc:
    pytest.exit(f"中止測試,資料庫不是測試用:{exc}", returncode=3)

TEST_ENV = {
    "RENDER": "false",
    "DATABASE_URL": TEST_DATABASE_URL,
    "JWT_SECRET_KEY": "test-only-secret",
    "JWT_ALGORITHM": "HS256",
    "RATE_LIMIT_ENABLED": "true",
    "RATE_LIMIT_XFF_FROM_RIGHT": "1",
    "ACCESS_TOKEN_EXPIRE_MINUTES": "30",
    "REFRESH_TOKEN_EXPIRE_DAYS": "30",
    "CORS_ORIGINS": "http://localhost:5173",
    "BOOTSTRAP_ADMIN_EMAIL": "admin@example.com",
    "BOOTSTRAP_ADMIN_PASSWORD": "test-only-password",
    "BOOTSTRAP_ADMIN_NAME": "Test Admin",
    "UPLOAD_DIR": os.path.join(_TMP_DIR, "uploads"),
    "SMTP_HOST": "",
    "SMTP_PORT": "587",
    "SMTP_USER": "",
    "SMTP_PASSWORD": "",
    "SMTP_FROM_EMAIL": "",
    "NOTIFY_TO_EMAIL": "",
    "R2_ACCOUNT_ID": "",
    "R2_ACCESS_KEY_ID": "",
    "R2_SECRET_ACCESS_KEY": "",
    "R2_BUCKET_NAME": "",
    "R2_PUBLIC_URL": "",
    "LINE_CHANNEL_ACCESS_TOKEN": "",
    "LINE_CHANNEL_SECRET": "",
    "LINE_ADMIN_USER_ID": "",
}
os.environ.update(TEST_ENV)
# libpq 的環境變數可能把「localhost」導向別處
for _name in [n for n in os.environ if n.upper().startswith("PG")]:
    del os.environ[_name]

_LOOPBACK = {"localhost", "127.0.0.1", "::1"}
_real_connect = socket.socket.connect
_real_connect_ex = socket.socket.connect_ex


def _check_address(address) -> None:
    if isinstance(address, tuple) and address[0] not in _LOOPBACK:
        raise RuntimeError("測試中禁止對外連線")


def _guarded_connect(self, address):
    _check_address(address)
    return _real_connect(self, address)


def _guarded_connect_ex(self, address):
    _check_address(address)
    return _real_connect_ex(self, address)


socket.socket.connect = _guarded_connect
socket.socket.connect_ex = _guarded_connect_ex

_original_cwd = os.getcwd()
os.chdir(_TMP_DIR)  # Settings 的 env_file=".env" 是相對工作目錄,這裡沒有 .env
try:
    from app.core.config import settings
finally:
    os.chdir(_original_cwd)

if settings.DATABASE_URL != TEST_DATABASE_URL or settings.r2_configured or settings.line_configured:
    pytest.exit("測試設定沒有生效,中止測試", returncode=3)

from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm.attributes import set_committed_value

from app.api import rate_limit
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.main import app
from app.models import *
from app.services import line_service, notification_service, storage_service

if engine.dialect.name == "sqlite":

    @compiles(JSONB, "sqlite")
    def _jsonb_as_json(type_, compiler, **kw):
        return "JSON"

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    # SQLite 不保存時區;PostgreSQL 的 timestamptz 讀回來帶時區,這裡補上 UTC 讓行為一致
    def _restore_utc(target, *_args):
        for key, value in list(target.__dict__.items()):
            if isinstance(value, datetime) and value.tzinfo is None:
                set_committed_value(target, key, value.replace(tzinfo=UTC))

    event.listen(Base, "load", _restore_utc, propagate=True)
    event.listen(Base, "refresh", _restore_utc, propagate=True)


@pytest.fixture(autouse=True)
def external_calls(monkeypatch):
    """LINE / SMTP / R2 一律換成假的;回傳呼叫紀錄供測試檢查。"""
    calls = {"line": [], "email": [], "storage": []}
    monkeypatch.setattr(line_service, "push_message", lambda user_id, text: calls["line"].append(text))
    monkeypatch.setattr(
        notification_service, "notify_new_order", lambda order: calls["email"].append(order.order_no)
    )
    monkeypatch.setattr(storage_service, "save_file", lambda key, data: calls["storage"].append(key))
    return calls


@pytest.fixture()
def database():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    rate_limit.limiter.reset()
    yield
    rate_limit.limiter.reset()
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def db(database):
    session = SessionLocal()
    yield session
    session.close()


@pytest.fixture()
def client(database):
    return TestClient(app)
