export const UNAVAILABLE = 'Unavailable'

function roundedScaledInteger(integer: bigint, divisor: bigint): string {
  const tenths = (integer * 10n + divisor / 2n) / divisor
  return `${tenths / 10n}.${tenths % 10n}`
}

export function formatCurrency(value: string | null): string {
  if (value === null) return UNAVAILABLE
  const match = value.trim().match(/^(-?)(\d+)(?:\.\d+)?$/)
  if (!match) return UNAVAILABLE
  const [, sign, digits] = match
  const integer = BigInt(digits)
  const prefix = sign ? '-$' : '$'
  if (integer >= 1_000_000_000_000n) {
    return `${prefix}${roundedScaledInteger(integer, 1_000_000_000_000n)}T`
  }
  if (integer >= 1_000_000_000n) {
    return `${prefix}${roundedScaledInteger(integer, 1_000_000_000n)}B`
  }
  if (integer >= 1_000_000n) {
    return `${prefix}${roundedScaledInteger(integer, 1_000_000n)}M`
  }
  return `${prefix}${integer.toLocaleString('en-US')}`
}

export function formatPercent(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return UNAVAILABLE
  return new Intl.NumberFormat('en-US', {
    style: 'percent',
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  }).format(value)
}

export function formatFiscalYear(year: number): string {
  return `FY${year}`
}

export function formatDate(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return UNAVAILABLE
  return new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(date)
}

export function isStale(
  publishedAt: string,
  now: Date = new Date(),
  maximumAgeDays = 7,
): boolean {
  const timestamp = new Date(publishedAt).getTime()
  if (Number.isNaN(timestamp)) return true
  return now.getTime() - timestamp > maximumAgeDays * 24 * 60 * 60 * 1000
}
