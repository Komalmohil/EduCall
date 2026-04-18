/** True when a phone value is present and usable (not a placeholder, enough digits to dial). */
export function hasCallablePhone(phone: string | null | undefined): boolean {
  if (phone == null || typeof phone !== 'string') return false
  const p = phone.trim()
  if (!p || p === '-' || p === '—') return false
  const digits = p.replace(/\D/g, '')
  return digits.length >= 7
}
