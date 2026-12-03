export const ARTIFACT_TYPE = 'rgone.echarts.v1'
const maxTextLength = 2_000_000
const droppedKeys = new Set([
  '__proto__', 'constructor', 'prototype', 'image', 'link', 'sublink', 'href', 'dataView',
])

function isRecord(value) {
  if (value === null || typeof value !== 'object') return false
  const prototype = Object.getPrototypeOf(value)
  return prototype === Object.prototype || prototype === null
}

function parseJson(text) {
  if (typeof text !== 'string' || text.length > maxTextLength) return undefined
  try {
    return JSON.parse(text)
  } catch {
    return undefined
  }
}

/** Return a detached JSON tree. Remote image loading is disabled for offline charts. */
export function sanitizeOption(input) {
  let visited = 0
  function copy(value, depth) {
    if (++visited > 150_000 || depth > 48) throw new RangeError('Chart option is too large or deep')
    if (value === null || typeof value === 'boolean') return value
    if (typeof value === 'number') return Number.isFinite(value) ? value : null
    if (typeof value === 'string') return /^\s*image:\/\//i.test(value) ? undefined : value
    if (Array.isArray(value)) {
      if (value.length > 150_000) throw new RangeError('Chart array is too large')
      return Array.from({ length: value.length }, (_, i) => {
        const descriptor = Object.getOwnPropertyDescriptor(value, String(i))
        return descriptor && 'value' in descriptor ? copy(descriptor.value, depth + 1) ?? null : null
      })
    }
    if (!isRecord(value)) return undefined
    const result = {}
    for (const [key, field] of Object.entries(Object.getOwnPropertyDescriptors(value))) {
      if (droppedKeys.has(key) || !field.enumerable || !('value' in field)) continue
      const item = copy(field.value, depth + 1)
      if (item !== undefined) result[key] = item
    }
    return result
  }

  try {
    return isRecord(input) ? copy(input, 0) : undefined
  } catch {
    return undefined
  }
}

function titleFrom(option) {
  const title = Array.isArray(option.title) ? option.title[0] : option.title
  return typeof title?.text === 'string' ? title.text : '交互式图表'
}

function artifact(value) {
  if (!isRecord(value) || value.artifact_type !== ARTIFACT_TYPE) return undefined
  const option = sanitizeOption(value.echarts_option)
  if (!option) return undefined
  return {
    option,
    title: typeof value.title === 'string' && value.title.trim() ? value.title : titleFrom(option),
    label: typeof value.chart_type_label === 'string' ? value.chart_type_label : '',
    summary: sanitizeOption(value.summary),
  }
}

export function toolText(block) {
  if (typeof block === 'string') return block
  if (!isRecord(block)) return ''
  if (typeof block.text === 'string') return block.text
  if (typeof block.content === 'string') return block.content
  if (Array.isArray(block.content)) {
    return block.content
      .filter(item => item?.type === 'text' && typeof item.text === 'string')
      .map(item => item.text)
      .join('\n')
  }
  if (typeof block.result === 'string') return block.result
  if (typeof block.output === 'string') return block.output
  return ''
}

function tryExtractArtifact(candidate, depth = 0) {
  if (depth > 4 || candidate === undefined || candidate === null) return undefined
  if (typeof candidate === 'string') {
    const parsed = parseJson(candidate)
    return parsed !== undefined ? tryExtractArtifact(parsed, depth + 1) : undefined
  }
  if (Array.isArray(candidate)) {
    for (const item of candidate) {
      const hit = tryExtractArtifact(item, depth + 1)
      if (hit) return hit
    }
    return undefined
  }
  if (!isRecord(candidate)) return undefined

  const direct = artifact(candidate)
  if (direct) return direct

  if (candidate.type === 'text' && typeof candidate.text === 'string') {
    const fromText = tryExtractArtifact(candidate.text, depth + 1)
    if (fromText) return fromText
  }

  for (const key of ['structuredContent', 'structured_content', 'result', 'output', 'data', 'payload']) {
    if (key in candidate) {
      const nested = tryExtractArtifact(candidate[key], depth + 1)
      if (nested) return nested
    }
  }

  if (typeof candidate.content === 'string') {
    const fromContentStr = tryExtractArtifact(candidate.content, depth + 1)
    if (fromContentStr) return fromContentStr
  }
  if (Array.isArray(candidate.content)) {
    for (const part of candidate.content) {
      const fromPart = tryExtractArtifact(part, depth + 1)
      if (fromPart) return fromPart
    }
    const joined = toolText(candidate)
    if (joined) {
      const fromJoined = tryExtractArtifact(joined, depth + 1)
      if (fromJoined) return fromJoined
    }
  }

  return undefined
}

export function parseToolArtifact(block) {
  return tryExtractArtifact(block, 0)
}

export function isEchartsToolName(name) {
  if (typeof name !== 'string') return false
  return /(?:^|[_:/])build_(?:echarts_chart|histogram)$/.test(name.trim())
}

export function parseMarkdownChart(code, streaming = false) {
  if (streaming) return undefined
  const json = parseJson(code)
  if (isRecord(json) && Object.hasOwn(json, 'artifact_type')) return artifact(json)
  const option = sanitizeOption(json)
  return option ? { option, title: titleFrom(option), label: '' } : undefined
}

const VALID_ECHARTS_SERIES_TYPES = new Set([
  'bar', 'line', 'pie', 'scatter', 'effectScatter', 'radar',
  'tree', 'treemap', 'sunburst', 'boxplot', 'candlestick', 'heatmap',
  'map', 'parallel', 'lines', 'graph', 'sankey', 'funnel',
  'gauge', 'pictorialBar', 'themeRiver', 'custom',
])

function isStrictEchartsOption(value) {
  if (!isRecord(value) || !Array.isArray(value.series) || value.series.length === 0) return false
  return value.series.every(
    item => isRecord(item) && typeof item.type === 'string' && VALID_ECHARTS_SERIES_TYPES.has(item.type),
  )
}

/** Strict parser for ```json fences so ordinary JSON code blocks stay untouched. */
export function parseJsonFenceChart(code, streaming = false) {
  if (streaming) return undefined
  const json = parseJson(code)
  if (!isRecord(json)) return undefined
  if (Object.hasOwn(json, 'artifact_type')) return artifact(json)
  if (!isStrictEchartsOption(json)) return undefined
  const option = sanitizeOption(json)
  return option ? { option, title: titleFrom(option), label: '' } : undefined
}
