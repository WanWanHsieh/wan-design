"""上傳與請求大小上限:在內容被整份讀進記憶體或暫存檔之前就擋下。"""

from fastapi import HTTPException, UploadFile
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MB = 1024 * 1024
# 要和 frontend/admin/src/utils/importLimits.ts 一致
MAX_IMPORT_CSV_BYTES = 2 * MB
MAX_IMPORT_ZIP_BYTES = 100 * MB

MAX_MULTIPART_BYTES = MAX_IMPORT_ZIP_BYTES + 5 * MB  # 含 CSV 與表單格式本身
MAX_BODY_BYTES = 2 * MB  # 檔案上傳以外的一般請求

TOO_LARGE = "上傳內容太大"


def check_import_files(csv_file: UploadFile, zip_file: UploadFile | None) -> None:
    for file, limit, label in (
        (csv_file, MAX_IMPORT_CSV_BYTES, "CSV 檔案"),
        (zip_file, MAX_IMPORT_ZIP_BYTES, "照片 ZIP"),
    ):
        if file is not None and (file.size or 0) > limit:
            raise HTTPException(413, f"{label}不可超過 {limit // MB}MB")


class BodySizeLimitMiddleware:
    """FastAPI 會先收完整個請求才檢查登入,所以總量上限要在這一層擋。"""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope["headers"])
        is_multipart = headers.get(b"content-type", b"").lower().startswith(b"multipart/form-data")
        limit = MAX_MULTIPART_BYTES if is_multipart else MAX_BODY_BYTES

        declared = headers.get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            response = JSONResponse({"detail": TOO_LARGE}, status_code=413)
            await response(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            # 沒有標示長度(分段傳送)時,邊收邊算
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                raise HTTPException(413, TOO_LARGE)
            return message

        await self.app(scope, limited_receive, send)
