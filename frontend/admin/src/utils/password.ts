/** 後台新密碼的最短長度,要和 backend/app/schemas/auth.py 的 NewAdminPassword 一致。 */
export const MIN_PASSWORD_LENGTH = 12

export const PASSWORD_HINT = `至少 ${MIN_PASSWORD_LENGTH} 個字`

/** 以字元(code point)計算,和後端的算法相同。 */
export function isPasswordTooShort(password: string): boolean {
  return [...password].length < MIN_PASSWORD_LENGTH
}
