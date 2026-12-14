const DROPPED_KEYS = new Set([
  '__proto__',
  'constructor',
  'prototype',
  'image',
  'link',
  'sublink',
  'href',
  'dataView',
  'extraCssText',
])

function isPlainRecord(value: unknown): value is Record<string, unknown> {
  if (value === null || typeof value !== 'object') return false
  const proto = Object.getPrototypeOf(value)
  return proto === Object.prototype || proto === null
}

function copySafeValue(value: unknown, depth: number, counter: { visited: number }): unknown {
  if (++counter.visited > 150_000 || depth > 48) {
    throw new RangeError('Chart option is too large or deep')
  }
  if (value === null || typeof value === 'boolean') return value
  if (typeof value === 'number') return Number.isFinite(value) ? value : null
  if (typeof value === 'string') return /^\s*image:\/\//i.test(value) ? undefined : value
  if (Array.isArray(value)) {
    if (value.length > 150_000) throw new RangeError('Chart array is too large')
    return Array.from({ length: value.length }, (_, idx) => {
      const desc = Object.getOwnPropertyDescriptor(value, String(idx))
      return desc && 'value' in desc ? copySafeValue(desc.value, depth + 1, counter) ?? null : null
    })
  }
  if (!isPlainRecord(value)) return undefined
  const out: Record<string, unknown> = {}
  for (const [key, field] of Object.entries(Object.getOwnPropertyDescriptors(value))) {
    if (DROPPED_KEYS.has(key) || !field.enumerable || !('value' in field)) continue
    const copied = copySafeValue(field.value, depth + 1, counter)
    if (copied !== undefined) out[key] = copied
  }
  return out
}

function normalizeTooltipEntry(entry: unknown): Record<string, unknown> {
  const base = isPlainRecord(entry) ? { ...entry } : {}
  base.renderMode = 'richText'
  base.confine = true
  if (typeof base.formatter === 'string') {
    base.formatter = base.formatter.replace(/<br\s*\/?>/gi, '\n')
  }
  return base
}

export function sanitizeShareChartOption(rawOption: Record<string, unknown>): Record<string, unknown> {
  const safe = copySafeValue(rawOption, 0, { visited: 0 })
  const normalized: Record<string, unknown> = isPlainRecord(safe) ? safe : {}
  const tooltip = normalized.tooltip
  if (Array.isArray(tooltip)) {
    normalized.tooltip = tooltip.map(normalizeTooltipEntry)
  } else {
    normalized.tooltip = normalizeTooltipEntry(tooltip)
  }
  return normalized
}
