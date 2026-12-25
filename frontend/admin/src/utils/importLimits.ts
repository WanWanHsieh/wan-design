/** 批量匯入的檔案上限,要和 backend/app/api/upload_limits.py 一致。 */
const MB = 1024 * 1024
export const MAX_CSV_MB = 2
export const MAX_ZIP_MB = 100

/** 檔案太大時回傳提示文字,沒問題回傳 null。 */
export function importSizeError(csv: File, zip: File | null): string | null {
  if (csv.size > MAX_CSV_MB * MB) return `CSV 檔案不可超過 ${MAX_CSV_MB}MB`
  if (zip && zip.size > MAX_ZIP_MB * MB) return `照片 ZIP 不可超過 ${MAX_ZIP_MB}MB,請分批匯入`
  return null
}
