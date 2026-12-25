/** 後端給使用者看的說明是中文字串;英文訊息或驗證錯誤陣列不直接顯示,改用 fallback。 */
export function apiErrorMessage(err: unknown, fallback: string): string {
  const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
  return typeof detail === 'string' && /[\u4e00-\u9fff]/.test(detail) ? detail : fallback
}
