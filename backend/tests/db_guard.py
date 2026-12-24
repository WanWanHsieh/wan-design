"""測試資料庫的硬性防護:只允許 SQLite,或本機且名稱標明為測試用的 PostgreSQL。

只解析字串,不建立任何連線。
"""

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class UnsafeTestDatabaseError(RuntimeError):
    pass


def assert_safe_test_database_url(raw_url: str) -> None:
    # 錯誤訊息不可包含網址本身(可能含密碼)
    try:
        url = make_url(raw_url)
    except (ArgumentError, ValueError):
        raise UnsafeTestDatabaseError("TEST_DATABASE_URL 無法解析") from None

    backend = url.get_backend_name()
    if backend == "sqlite":
        return
    if backend != "postgresql":
        raise UnsafeTestDatabaseError("測試只支援 SQLite 或本機 PostgreSQL")
    if url.host not in LOCAL_HOSTS:
        raise UnsafeTestDatabaseError("PostgreSQL 主機必須是 localhost / 127.0.0.1 / ::1")
    # ?host= / ?hostaddr= / ?dbname= / ?service= 會覆蓋上面檢查過的值,一律拒絕
    if url.query:
        raise UnsafeTestDatabaseError("測試資料庫網址不可帶查詢參數")
    name = url.database or ""
    if not (name.startswith("test_") or name.endswith("_test")):
        raise UnsafeTestDatabaseError("PostgreSQL 資料庫名稱必須以 test_ 開頭或 _test 結尾")
