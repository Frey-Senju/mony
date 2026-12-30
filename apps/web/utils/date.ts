/**
 * Returns YYYY-MM-DD in the user's local timezone (avoids UTC day-rollover bug
 * after 21:00 in Brazil UTC-3 caused by `date.toISOString().slice(0, 10)`).
 */
export function localDateISO(date: Date = new Date()): string {
  const y = date.getFullYear()
  const m = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}
