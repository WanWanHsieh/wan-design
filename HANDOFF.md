# HANDOFF（交接）— Wan's Design 丸藝手作坊

更新日期：2026-12-17（限流上線後）。給下一個對話接續用，先讀這份再動手。

## 專案
- 倉庫：`C:\Users\olive\Desktop\購物網站`（GitHub `WanWanHsieh/wan-design`，主分支 `main`）。
- 後端：FastAPI + SQLAlchemy 2.0 + Alembic + PostgreSQL（Supabase），部署在 Render。
- 前端：`frontend/storefront`（Tailwind v4、Pinia、Vue Router）與 `frontend/admin`（Element Plus），部署在 Vercel。圖片放 Cloudflare R2。
- 正式網址：
  - 店面 `https://wan-design-storefront-sable.vercel.app`
  - 後台 `https://wan-design-admin.vercel.app`
  - 後端 `https://wan-design-backend.onrender.com`
- 店主用繁體中文溝通；規則見 `~/.claude/CLAUDE.md`（commit 不加 AI 署名、push／合併／刪除／改設定前要先問）。

## 目前狀態（main 已是最新）
- 店面視覺改版試過兩次（PR #3、#4），店主覺得不好看，**已在 PR #5 整個還原成改版前的樣子**（`frontend/storefront` 與 `9bc8b26` 完全相同）。不要再主動提改版；店主若再提，先問清楚喜歡舊版的哪些地方。
- 已上線的審核修正：訂單金額不會被後台儲存時重算、商品編輯不會覆蓋庫存、規格就地更新、加購商品 `requires_material` 建立時會存、後台儲存失敗顯示後端原因（`1dcd685`、`86fb71b`）。
- 已上線的登入／下單限流（PR #7）：記憶體內滑動視窗、依 IP 計算，超過回 429。後台與店面登入／註冊／改自己密碼 15 分鐘 10 次（共用一桶）、換憑證 15 分鐘 60 次、送單 1 小時 10 筆、查單 10 分鐘 20 次。程式在 `backend/app/core/rate_limiter.py`、`backend/app/api/rate_limit.py`，測試在 `backend/tests/`（`pytest` 需要先裝 fastapi、httpx、pydantic-settings）。
- 店主已確認 Render 的 `JWT_SECRET_KEY` 是隨機值，且預設管理員帳號密碼已改掉（2026-12-17，只聽店主口頭確認，沒看到實際值）。
- 本機有未追蹤的 `.claude/`、`console.log('err'`（0 byte）、`debug_notes13.txt`，都不是專案檔，**不要 `git add .`**，只加指定檔案。

## 待確認：限流抓到的 IP 是不是客人本人（店主說先不管）
- Render 的代理鏈沒有官方說明清楚。程式取 `X-Forwarded-For` 由右數第 `RATE_LIMIT_XFF_FROM_RIGHT` 個（預設 1）。若最右邊其實是 Render／Cloudflare 的共用位址，全站會共用同一個計數，有人亂試登入就會把所有人鎖住。
- `backend/app/api/rate_limit.py` 內有**暫時的診斷紀錄**：每次啟動後前 5 次受限流保護的請求，會把 `xff / cf-connecting-ip / peer / picked` 寫進 Render Logs（關鍵字 `rate-limit ip check`）。
- 要確認：請店主用手機行動網路登入一次後台或查一次訂單，再把那一行紀錄貼過來（IP 可遮後兩段）。若 `picked` 是共用代理位址，到 Render 把 `RATE_LIMIT_XFF_FROM_RIGHT` 設成 2；確認後把診斷紀錄刪掉。
- 緊急關閉：店主若登不進後台，在 Render 把 `RATE_LIMIT_ENABLED` 設為 `false`（存檔後服務會重啟）。
- 計數只在程序記憶體，重啟或重新部署就歸零；Render 免費方案只跑單一 uvicorn 程序，所以夠用。若之後改多程序或多實例，要換成共用儲存。

## 還沒處理的項目（等店主選）
1. 登入限流的延伸：驗證碼、啟動時的設定檢查（正式環境用到預設密鑰或預設管理員密碼就拒絕啟動）。
2. **設計師提出的購買流程改善**：現貨商品詳細頁沒有加入購物車、「訂購清單／購物車」用詞不一致、訂單成功頁的 LINE 按鈕不夠明顯、總額不含運費等。
3. 移除用不到的店面公開 `/register`、`/login` 端點（前端沒有畫面在用）；共用後台帳號密碼要加強。
4. **圖片載入慢**：R2 的 `r2.dev` 網址在美國西岸、沒有快取，每張約 0.7–1.2 秒。選項：R2 綁自訂網域（最好，要付費）、免費的 Cloudflare Worker 快取代理、前端 preconnect／淡入。店主還沒選。
5. 其他：套件版本固定、角色權限可自我提升、合併訂單未檢查同一客戶。
6. 店面有兩個已知小問題，沒修：字型寫在 CSS 的 `@import`，位置錯誤，上線版很可能沒載入；文字對比有幾處偏低（磚紅、鼠尾草綠）。修了字型畫面會跟店主熟悉的不同，修之前先問。

## 環境注意事項
- 後端 `.venv` 壞了（指向不存在的 `C:\Python312`），系統 Python 為 3.14。
- 本機後端會連**正式** Supabase，沒問過店主不要跑。需要預覽店面時，可用環境變數 `VITE_API_BASE_URL=https://wan-design-backend.onrender.com` 與 `VITE_UPLOADS_BASE_URL=https://pub-7d8992ec79004455bb975d4ecd25dd6d.r2.dev` 在 `frontend/storefront` 執行 `npm run dev`，只讀公開 API。
- Render 免費方案冷啟動約 24 秒；UptimeRobot 每 5 分鐘 GET `/api/v1/storefront/categories` 保持喚醒（HEAD 會回 405）。Supabase 免費方案閒置約一週會暫停。Render 免費時數與 K 線研究室共用 750 小時。
- 內建瀏覽器截圖偶爾失敗，可改用 JS 檢查；`smooth` 捲動在測試環境不會動。
- Vue `<script setup>` 頂層 `let` 不會跨元件重新掛載保留，跨頁狀態要用 sessionStorage 或 store。
- 派子代理前先載入 `team-lead` skill；同一對話累計超過 10 個要先問店主。

## 建議下一步
先問店主有沒有時間做 IP 確認（上面「待確認」）；沒有的話，問想做「還沒處理的項目」哪一項（我的建議：2 → 3）。
