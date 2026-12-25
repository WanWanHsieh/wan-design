# Wan's Design 丸藝手作坊 — 購物網站

手作商品（圍兜兜、飾品、平安符等）電商平台：**前台購物＋後台管理**，已上線並實際接單使用。

**技術棧**：FastAPI（Python）· Vue 3＋TypeScript · PostgreSQL · Docker · Vercel／Render／Supabase／Cloudflare R2

> 🎡 更多作品都在 **[小丸童樂園](https://wanwanhsieh.github.io/xiaowantong-park/)**

![前台商品列表](docs/images/storefront-home.png)

## 線上網址

| 服務 | 網址 | 備註 |
|---|---|---|
| 前台購物網站 | https://wan-design-storefront-sable.vercel.app | 可直接瀏覽 |
| 後台管理系統 | https://wan-design-admin.vercel.app | 需管理員帳號 |
| 後端 API | https://wan-design-backend.onrender.com/docs | Swagger 文件；Render 免費方案閒置後第一次開啟需等 30～60 秒 |

## 目錄

- [功能](#功能)
- [架構](#架構)
- [技術選型與理由](#技術選型與理由)
- [實作重點](#實作重點)
- [專案結構](#專案結構)
- [本機開發](#本機開發docker-compose)
- [測試](#測試)
- [已知限制與後續規劃](#已知限制與後續規劃)

## 功能

**前台（顧客）**

- 商品瀏覽：分類、現貨／訂製商品、本週主打
- 布料瀏覽：依產地、種類篩選與排序，可看實際作品參考圖
- 結帳：現貨購物車＋訂製項目合併下單、布料視覺化選擇彈窗、下單前即時檢查庫存
- 訂單查詢（姓名＋電話）、購物須知頁（運費／付款方式／保養說明）
- 響應式排版（手機／平板／桌面）

![布料列表：依產地、種類篩選](docs/images/storefront-materials.png)

**後台（店家）**

- 商品／現貨商品／原材料／分類 CRUD
- 批次匯入：CSV＋圖片 ZIP 一次上架
- 訂單管理：狀態流程、金額調整、合併重複訂單
- 角色權限（RBAC）與後台人員管理
- 網站公告、低庫存提醒、新訂單 LINE 推播通知

## 架構

```mermaid
flowchart LR
  customer[顧客瀏覽器] --> storefront[前台 storefront<br/>Vue 3 + Tailwind<br/>Vercel]
  staff[店家瀏覽器] --> admin[後台 admin<br/>Vue 3 + Element Plus<br/>Vercel]
  storefront -->|REST /api/v1/storefront| api[FastAPI 後端<br/>Render · Docker]
  admin -->|REST /api/v1/admin<br/>JWT| api
  api --> db[(PostgreSQL<br/>Supabase)]
  api --> r2[(Cloudflare R2<br/>商品／布料圖片)]
  api -->|新訂單通知| line[LINE Messaging API]
  cron[GitHub Actions 排程] -->|每日 /health/db| api
```

- 前台與後台是**兩個獨立的 Vue 專案**，共用同一套後端 API，但 API 依 `storefront/`、`admin/` 分成兩組路由，後台路由全部需要登入與權限。
- 後端分層：`api/`（路由）→ `services/`（商業邏輯）→ `models/`（SQLAlchemy）；輸入輸出用 `schemas/`（Pydantic）定義。

## 技術選型與理由

| 層 | 選擇 | 理由 |
|---|---|---|
| 後端 | FastAPI＋SQLAlchemy 2＋Alembic | 型別提示即驗證，自動產生 Swagger；Alembic 管理資料庫結構變更（目前 25 個 migration） |
| 前台 | Vue 3＋TypeScript＋Vite＋Tailwind CSS | 顧客端重視視覺客製化，用 Tailwind 自己做版面 |
| 後台 | Vue 3＋TypeScript＋Vite＋Element Plus | 後台以表格、表單為主，用元件庫加快開發 |
| 狀態管理 | Pinia | 購物車、登入狀態跨頁共用 |
| 資料庫 | PostgreSQL（Supabase） | 訂單與庫存需要交易與資料列鎖定；Supabase 有免費方案 |
| 圖片 | Cloudflare R2（S3 相容，boto3） | 沒有流量費；後端上傳時先壓縮並產生縮圖 |
| 部署 | Vercel（前端）＋Render（後端 Docker） | 都有免費方案，push 後自動部署 |

## 實作重點

- **庫存不會超賣**：下單、改單、取消時，用 `SELECT ... FOR UPDATE`（`with_for_update()`）鎖住商品／規格那一列再扣庫存或補回。改單時只比對增減的品項，維持「未取消的訂單，現貨品項都已預留庫存」這個規則（`backend/app/services/order_service.py`）。
- **權限控管**：JWT 登入，加上角色→權限碼的 RBAC。每個後台路由用 `require_permission("products.write")` 這類依賴宣告所需權限，沒有權限回 403（`backend/app/api/deps.py`）。
- **圖片處理**：上傳時用 Pillow 限制格式、把長邊縮到 2000px 以內並另存縮圖，前台列表與布料選擇彈窗載入縮圖，減少流量（`backend/app/services/image_service.py`）。
- **批次上架**：後台上傳 CSV 加圖片 ZIP，後端解析後一次建立多筆商品（`backend/app/services/bulk_import_service.py`）。
- **新訂單即時通知**：成立訂單後透過 LINE Messaging API 推播摘要給店家（`backend/app/services/notification_service.py`）。
- **免費方案維運**：GitHub Actions 每天呼叫一次 `/health/db`，避免 Supabase 免費專案因 7 天沒有活動被暫停（`.github/workflows/`）。

## 專案結構

```
backend/                FastAPI API 服務
  app/api/v1/storefront/  前台 API（商品、布料、下單、查單）
  app/api/v1/admin/       後台 API（全部需 JWT＋權限）
  app/services/           商業邏輯（訂單、庫存、圖片、匯入、通知）
  app/models/             SQLAlchemy 資料表
  app/schemas/            Pydantic 輸入輸出格式
  alembic/                資料庫遷移
frontend/storefront/    前台購物網站（Vue 3＋Tailwind CSS）
frontend/admin/         後台管理系統（Vue 3＋Element Plus）
docker-compose.yml      本機一鍵啟動（資料庫＋後端＋前後台）
```

## 本機開發（Docker Compose）

```bash
cp backend/.env.example backend/.env   # 依需要修改
docker compose -p shopping-site up --build
```

啟動後：

- 後端 API：http://localhost:8000（文件在 `/docs`）
- 前台：http://localhost:5173
- 後台：http://localhost:5174

### 初始化資料庫

第一次啟動後，執行資料庫遷移與預設資料：

```bash
docker compose -p shopping-site exec backend alembic upgrade head
docker compose -p shopping-site exec backend python -m app.db.init_db
```

種子腳本會建立預設角色（SuperAdmin／ProductManager／Viewer）和一個管理員帳號，
帳密設定在 `backend/.env` 的 `BOOTSTRAP_ADMIN_EMAIL`／`BOOTSTRAP_ADMIN_PASSWORD`
（預設為 `admin@example.com`／`ChangeMe123!`，正式環境務必更改）。

### 不使用 Docker

**後端**

```bash
cd backend
python -m venv .venv
./.venv/Scripts/activate   # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install --require-hashes -r requirements-dev.txt
alembic upgrade head
python -m app.db.init_db
uvicorn app.main:app --reload
```

**前端**

```bash
cd frontend/storefront && npm install && npm run dev
cd frontend/admin && npm install && npm run dev
```

## 測試

```bash
cd backend
pip install --require-hashes -r requirements-dev.txt
pytest
```

### 更新後端套件

套件版本固定在 `backend/requirements.txt`（正式環境）與 `backend/requirements-dev.txt`（多了測試工具）。
改了 `pyproject.toml` 或要升級套件時，在 `backend` 用 [uv](https://docs.astral.sh/uv/) 重新產生，兩個都要更新（要升級就在兩行都加 `--upgrade`）：

```bash
uv pip compile pyproject.toml --universal --python-version 3.12 --generate-hashes --no-annotate -o requirements.txt
uv pip compile pyproject.toml --universal --python-version 3.12 --generate-hashes --no-annotate --extra dev -c requirements.txt -o requirements-dev.txt
```

測試不會讀 `backend/.env`，預設使用暫存的 SQLite，LINE／Email／R2 都換成假的。
要改用本機 PostgreSQL，請設定 `TEST_DATABASE_URL`：主機必須是 localhost，資料庫名稱要以 `test_` 開頭或 `_test` 結尾，否則測試會直接中止。
**測試會清空該資料庫的資料表。**

push 到 `main` 或開 PR 時，GitHub Actions 會跑後端 pytest、後端映像檔的建置與啟動檢查，以及兩個前端的 build（`.github/workflows/test.yml`）。

## 已知限制與後續規劃

- 自動化測試目前只涵蓋訂單金額、庫存、商品編輯與後台登入／權限（加上限流）；合併訂單、訂單查詢、品項完成狀態、布料、分類、批次匯入、圖片上傳與前端畫面還沒有測試，CI 也還沒有 lint。一般測試用 SQLite，同時取消、下單與換發憑證的併發測試需要 PostgreSQL（未設定 `TEST_DATABASE_URL` 時會略過）；Alembic migration 還沒有測試。
- 後端在 Render 免費方案，閒置一段時間後第一次請求較慢。
- 付款目前採匯款／貨到付款，由店家人工對帳，尚未串接線上金流。
