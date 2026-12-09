const BEIJING_FORMATTER = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
})

const HAS_TZ_SUFFIX_RE = /(?:Z|[+-]\d{2}:?\d{2})$/i
const DATE_ONLY_RE = /^\d{4}-\d{2}-\d{2}$/
const NAIVE_DATETIME_RE = /^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?$/

/**
 * 统一将后端返回的时间字符串/时间戳格式化为北京时间 (Asia/Shanghai) YYYY-MM-DD HH:mm:ss。
 * 兼容：
 * - 带 'Z' 或 '+08:00' 偏移量的 ISO-8601 字符串
 * - 不带时区偏移量的 ISO 或 'YYYY-MM-DD HH:mm:ss'（按 UTC 解析后再转换到北京时间）
 * - 纯日期 'YYYY-MM-DD' 直接原样返回
 */
export function formatBeijingTime(
  input?: string | number | Date | null,
  fallback = '-',
): string {
  if (input === null || input === undefined) return fallback

  if (typeof input === 'string') {
    const trimmed = input.trim()
    if (!trimmed || trimmed === '-') return fallback
    if (DATE_ONLY_RE.test(trimmed)) return trimmed

    let normalized = trimmed
    if (!HAS_TZ_SUFFIX_RE.test(normalized) && NAIVE_DATETIME_RE.test(normalized)) {
      normalized = `${normalized.replace(' ', 'T')}Z`
    }

    const parsed = new Date(normalized)
    if (Number.isNaN(parsed.getTime())) return trimmed
    return formatDateParts(parsed)
  }

  const parsed = input instanceof Date ? input : new Date(input)
  if (Number.isNaN(parsed.getTime())) return fallback
  return formatDateParts(parsed)
}

function formatDateParts(date: Date): string {
  const parts = BEIJING_FORMATTER.formatToParts(date)
  const map: Record<string, string> = {}
  for (const p of parts) {
    if (p.type !== 'literal') {
      map[p.type] = p.value
    }
  }
  const hour = map.hour === '24' ? '00' : (map.hour ?? '00')
  return `${map.year}-${map.month}-${map.day} ${hour}:${map.minute}:${map.second}`
}
