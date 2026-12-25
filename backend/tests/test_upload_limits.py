"""批量匯入與請求大小上限。"""

import io
import zipfile

import pytest
from factories import auth_header, make_admin
from PIL import Image

from app.api import upload_limits
from app.models.material import Material
from app.models.product import Product
from app.services import bulk_import_service

CASES = [
    ("products", "名稱,價格,照片檔名\n圍兜,260,a.jpg\n", Product),
    ("materials", "名稱,成本,照片檔名\n棉布,150,a.jpg\n", Material),
]


def photo_zip() -> bytes:
    image, archive = io.BytesIO(), io.BytesIO()
    Image.new("RGB", (20, 20), "red").save(image, "JPEG")
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("照片/a.jpg", image.getvalue())
    return archive.getvalue()


def do_import(client, db, kind, csv_text, zip_bytes=None):
    files = {"csv_file": ("a.csv", csv_text.encode())}
    if zip_bytes is not None:
        files["zip_file"] = ("a.zip", zip_bytes)
    headers = auth_header(make_admin(db, f"{kind}.write"))
    return client.post(f"/api/v1/admin/{kind}/bulk-import", files=files, headers=headers)


@pytest.mark.parametrize(("kind", "csv_text", "model"), CASES)
def test_normal_import_still_works(client, db, external_calls, kind, csv_text, model):
    response = do_import(client, db, kind, csv_text, photo_zip())
    assert response.json() == {"created": 1, "errors": []}
    assert len(external_calls["storage"]) == 2  # 原圖與縮圖


@pytest.mark.parametrize(("kind", "csv_text", "model"), CASES)
@pytest.mark.parametrize(
    ("limit", "label"), [("MAX_IMPORT_CSV_BYTES", "CSV"), ("MAX_IMPORT_ZIP_BYTES", "ZIP")]
)
def test_oversized_import_is_rejected(client, db, monkeypatch, kind, csv_text, model, limit, label):
    monkeypatch.setattr(upload_limits, limit, 10)
    response = do_import(client, db, kind, csv_text, photo_zip())
    assert response.status_code == 413
    assert label in response.json()["detail"]
    assert db.query(model).count() == 0


@pytest.mark.parametrize(("kind", "csv_text", "model"), CASES)
def test_oversized_photo_in_zip_is_skipped(
    client, db, monkeypatch, external_calls, kind, csv_text, model
):
    monkeypatch.setattr(bulk_import_service, "MAX_IMAGE_BYTES", 10)
    result = do_import(client, db, kind, csv_text, photo_zip()).json()
    assert result["created"] == 1
    assert "超過 15MB" in result["errors"][0]["message"]
    assert external_calls["storage"] == []


def test_invalid_or_empty_zip_does_not_break_import(client, db):
    kind, csv_text, _ = CASES[0]
    for broken in (b"", b"not a zip"):
        result = do_import(client, db, kind, csv_text, broken).json()
        assert result["created"] == 1
        assert "找不到" in result["errors"][0]["message"]


LOGIN = "/api/v1/admin/auth/login"
IMPORT = "/api/v1/admin/products/bulk-import"
MULTIPART = {"Content-Type": "multipart/form-data; boundary=x"}
JSON = {"Content-Type": "application/json"}
PART = b'--x\r\nContent-Disposition: form-data; name="csv_file"; filename="a.csv"\r\n\r\n'


@pytest.mark.parametrize("chunked", [False, True])
@pytest.mark.parametrize(
    ("url", "headers", "limit", "body"),
    [
        (LOGIN, JSON, "MAX_BODY_BYTES", b" " * 500),
        (IMPORT, MULTIPART, "MAX_MULTIPART_BYTES", PART + b"a" * 500 + b"\r\n--x--\r\n"),
    ],
)
def test_oversized_request_is_stopped_before_login_check(
    client, monkeypatch, chunked, url, headers, limit, body
):
    monkeypatch.setattr(upload_limits, limit, 200)
    content = iter([body[:150], body[150:]]) if chunked else body
    response = client.post(
        url, content=content, headers=headers | {"Origin": "http://localhost:5173"}
    )
    assert response.status_code == 413
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
