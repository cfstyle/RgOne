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
  if (!Array.isArray(block?.content)) return ''
  return block.content.filter(item => item?.type === 'text' && typeof item.text === 'string')
    .map(item => item.text).join('\n')
}

export function parseToolArtifact(block) {
  if (!Array.isArray(block?.content)) return undefined
  for (const part of block.content) {
    if (part?.type !== 'text') continue
    const result = artifact(parseJson(part.text))
    if (result) return result
  }
  return artifact(parseJson(toolText(block)))
}

export function parseMarkdownChart(code, streaming = false) {
  if (streaming) return undefined
  const json = parseJson(code)
  if (isRecord(json) && Object.hasOwn(json, 'artifact_type')) return artifact(json)
  const option = sanitizeOption(json)
  return option ? { option, title: titleFrom(option), label: '' } : undefined
}
