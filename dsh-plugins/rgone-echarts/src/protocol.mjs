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

function component(value, style) {
  return Array.isArray(value) ? value.map(item => style(item ?? {})) : style(value ?? {})
}

function hasText(value) {
  return typeof value === 'string' && value.trim().length > 0
}

function isWhiteColor(value) {
  return typeof value === 'string' && /^(?:#fff(?:fff)?|white|rgb\(\s*255\s*,\s*255\s*,\s*255\s*\))$/i.test(value.trim())
}

function sanitizeToolbox(toolbox) {
  if (!toolbox || typeof toolbox !== 'object') return undefined
  if (!toolbox.feature || typeof toolbox.feature !== 'object') return toolbox
  const { saveAsImage: _ignored, ...restFeatures } = toolbox.feature
  if (Object.keys(restFeatures).length === 0) return undefined
  return { ...toolbox, feature: restFeatures }
}

/** Normalize theme tokens and enforce universal cartesian/pie layout guardrails. */
export function displayOption(option, colors) {
  const styleText = value => ({
    ...value,
    textStyle: { ...value.textStyle, color: colors.foreground },
  })
  const axis = value => ({
    ...value,
    nameTextStyle: { ...value.nameTextStyle, color: colors.foreground },
    axisLabel: { ...value.axisLabel, color: colors.foreground },
    axisLine: { ...value.axisLine, lineStyle: { ...value.axisLine?.lineStyle, color: colors.grid } },
    splitLine: { ...value.splitLine, lineStyle: { ...value.splitLine?.lineStyle, color: colors.grid } },
  })
  const rendered = {
    ...styleText(option),
    backgroundColor: colors.background,
    tooltip: component(option.tooltip, item => ({
      ...styleText(item),
      // Canvas rich text keeps MCP output out of an HTML tooltip.
      renderMode: 'richText',
      confine: true,
      backgroundColor: colors.background,
      borderColor: colors.grid,
      ...(typeof item.formatter === 'string' ? { formatter: item.formatter.replace(/<br\s*\/?>/gi, '\n') } : {}),
    })),
  }
  const cleanToolbox = sanitizeToolbox(option.toolbox)
  if (cleanToolbox) rendered.toolbox = cleanToolbox
  else delete rendered.toolbox

  for (const key of ['xAxis', 'yAxis', 'radiusAxis', 'angleAxis', 'radar']) {
    if (option[key]) rendered[key] = component(option[key], axis)
  }
  if (option.title) {
    rendered.title = component(option.title, item => ({
      ...styleText(item),
      subtextStyle: { ...item.subtextStyle, color: colors.foreground },
    }))
  }
  if (option.legend) rendered.legend = component(option.legend, styleText)

  if (option.xAxis || option.yAxis || option.grid) {
    const titles = Array.isArray(option.title) ? option.title : option.title ? [option.title] : []
    const yAxes = Array.isArray(option.yAxis) ? option.yAxis : option.yAxis ? [option.yAxis] : []
    const hasTitle = titles.some(t => hasText(t?.text))
    const hasSubtitle = titles.some(t => hasText(t?.subtext))
    const hasYName = yAxes.some(y => hasText(y?.name))
    let minTop = 24
    if (hasSubtitle && hasYName) minTop = 104
    else if (hasTitle && hasYName) minTop = 78
    else if (hasSubtitle) minTop = 72
    else if (hasTitle) minTop = 56

    const patchGrid = item => {
      const top = typeof item.top === 'number' ? Math.max(item.top, minTop) : (item.top ?? minTop)
      return { ...item, top, containLabel: true }
    }
    rendered.grid = option.grid ? component(option.grid, patchGrid) : patchGrid({})
  }

  if (Array.isArray(option.series)) {
    rendered.series = option.series.map(item => {
      if (!item || typeof item !== 'object') return item
      if (item.type === 'pie') {
        const itemStyle = item.itemStyle && typeof item.itemStyle === 'object' ? { ...item.itemStyle } : {}
        if (isWhiteColor(itemStyle.borderColor) || (itemStyle.borderWidth && !itemStyle.borderColor)) {
          itemStyle.borderColor = colors.background
        }
        return { ...item, itemStyle }
      }
      if (item.type === 'graph' || item.type === 'tree' || item.type === 'sankey') {
        const next = { ...item }
        if (!item.label?.color) {
          next.label = { ...item.label, color: colors.foreground }
        }
        if (item.type === 'graph' && !item.edgeLabel?.color) {
          next.edgeLabel = { ...item.edgeLabel, color: colors.foreground }
        }
        if ((item.type === 'graph' || item.type === 'tree') && item.roam === undefined) {
          next.roam = true
        }
        return next
      }
      return item
    })
  }
  return rendered
}
