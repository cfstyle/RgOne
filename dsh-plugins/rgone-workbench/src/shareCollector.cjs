const ARTIFACT_TYPE = 'rgone.echarts.v1'
const MAX_TEXT_LENGTH = 2_000_000
const DROPPED_KEYS = new Set([
  '__proto__', 'constructor', 'prototype', 'image', 'link', 'sublink', 'href', 'dataView',
])
const VALID_ECHARTS_SERIES_TYPES = new Set([
  'bar', 'line', 'pie', 'scatter', 'effectScatter', 'radar',
  'tree', 'treemap', 'sunburst', 'boxplot', 'candlestick', 'heatmap',
  'map', 'parallel', 'lines', 'graph', 'sankey', 'funnel',
  'gauge', 'pictorialBar', 'themeRiver', 'custom',
])
const SERVICE_DISPLAY_NAMES = {
  'echarts-viz': '图表可视化',
  'db-query': '多源数据库查询',
  'daas-query': 'DaaS 指标查询',
  'daas-hr': '人事数据查询',
  'policy-query': '制度政策检索',
  'ticm-query': 'TICM 资管查询',
  xiaomishu: '小秘书通知',
  ruyicha: '如意查',
  'rgone-portal': 'RgOne 门户助手',
}

function isRecord(value) {
  if (value === null || typeof value !== 'object') return false
  const proto = Object.getPrototypeOf(value)
  return proto === Object.prototype || proto === null
}

function parseJson(text) {
  if (typeof text !== 'string' || text.length > MAX_TEXT_LENGTH) return undefined
  try {
    return JSON.parse(text)
  } catch {
    return undefined
  }
}

function sanitizeOption(input) {
  let visited = 0
  function copy(value, depth) {
    if (++visited > 150_000 || depth > 48) throw new RangeError('Chart option too deep')
    if (value === null || typeof value === 'boolean') return value
    if (typeof value === 'number') return Number.isFinite(value) ? value : null
    if (typeof value === 'string') return /^\s*image:\/\//i.test(value) ? undefined : value
    if (Array.isArray(value)) {
      if (value.length > 150_000) throw new RangeError('Chart array too large')
      return Array.from({ length: value.length }, (_, idx) => {
        const desc = Object.getOwnPropertyDescriptor(value, String(idx))
        return desc && 'value' in desc ? copy(desc.value, depth + 1) ?? null : null
      })
    }
    if (!isRecord(value)) return undefined
    const result = {}
    for (const [key, field] of Object.entries(Object.getOwnPropertyDescriptors(value))) {
      if (DROPPED_KEYS.has(key) || !field.enumerable || !('value' in field)) continue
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

function titleFromOption(option) {
  const title = Array.isArray(option?.title) ? option.title[0] : option?.title
  return typeof title?.text === 'string' && title.text.trim() ? title.text.trim() : '交互式图表'
}

function artifactFromObject(value) {
  if (!isRecord(value) || value.artifact_type !== ARTIFACT_TYPE) return undefined
  const option = sanitizeOption(value.echarts_option)
  if (!option) return undefined
  return {
    title: typeof value.title === 'string' && value.title.trim() ? value.title.trim() : titleFromOption(option),
    option,
    summary: sanitizeOption(value.summary) ?? null,
  }
}

function isStrictEchartsOption(value) {
  if (!isRecord(value) || !Array.isArray(value.series) || value.series.length === 0) return false
  return value.series.every(
    item => isRecord(item) && typeof item.type === 'string' && VALID_ECHARTS_SERIES_TYPES.has(item.type),
  )
}

function parseToolArtifact(block, depth = 0) {
  if (depth > 5 || block === undefined || block === null) return undefined
  if (typeof block === 'string') {
    const parsed = parseJson(block)
    return parsed !== undefined ? parseToolArtifact(parsed, depth + 1) : undefined
  }
  if (Array.isArray(block)) {
    for (const item of block) {
      const hit = parseToolArtifact(item, depth + 1)
      if (hit) return hit
    }
    return undefined
  }
  if (!isRecord(block)) return undefined

  const direct = artifactFromObject(block)
  if (direct) return direct

  if (block.type === 'text' && typeof block.text === 'string') {
    const fromText = parseToolArtifact(block.text, depth + 1)
    if (fromText) return fromText
  }

  for (const key of ['structuredContent', 'structured_content', 'result', 'output', 'data', 'payload', 'response']) {
    if (key in block) {
      const nested = parseToolArtifact(block[key], depth + 1)
      if (nested) return nested
    }
  }

  if (typeof block.content === 'string' || Array.isArray(block.content)) {
    const fromContent = parseToolArtifact(block.content, depth + 1)
    if (fromContent) return fromContent
  }
  return undefined
}

function parseMarkdownFenceChart(lang, code) {
  const json = parseJson(code)
  if (!isRecord(json)) return undefined
  if (Object.hasOwn(json, 'artifact_type')) return artifactFromObject(json)
  if (lang === 'echarts') {
    const option = sanitizeOption(json)
    return option ? { title: titleFromOption(option), option, summary: null } : undefined
  }
  if (lang === 'json' && isStrictEchartsOption(json)) {
    const option = sanitizeOption(json)
    return option ? { title: titleFromOption(option), option, summary: null } : undefined
  }
  return undefined
}

function extractChartsFromMarkdown(markdown) { return extractAndStripChartsFromMarkdown(markdown).charts }

function extractAndStripChartsFromMarkdown(markdown) {
  if (typeof markdown !== 'string' || !markdown) {
    return { charts: [], cleanedMarkdown: typeof markdown === 'string' ? markdown : '' }
  }
  const charts = []
  const cleaned = markdown
    .replace(/```(echarts|json)\s*\r?\n([\s\S]*?)```/gi, (fullMatch, rawLang, code) => {
      const parsed = parseMarkdownFenceChart(rawLang.toLowerCase(), code)
      if (!parsed) return fullMatch
      charts.push(parsed)
      return ''
    })
    .replace(/\n{3,}/g, '\n\n')
    .trim()
  return { charts, cleanedMarkdown: cleaned }
}

function extractServiceFromToolName(rawName) {
  if (typeof rawName !== 'string' || !rawName.trim()) return null
  const name = rawName.trim()
  let rest = name
  for (const prefix of [
    'mcp__rgone-hub__',
    'mcp__ai-capability-hub__',
    'rgone-hub__',
    'ai-capability-hub__',
  ]) {
    if (rest.startsWith(prefix)) {
      rest = rest.slice(prefix.length)
      break
    }
  }
  let serviceId = ''
  if (rest !== name) {
    if (rest.includes('__')) serviceId = rest.split('__', 1)[0]
    else if (rest.includes('_')) serviceId = rest.split('_', 1)[0]
    else serviceId = rest
  } else if (name.startsWith('mcp__')) {
    const parts = name.slice(5).split('__')
    if (parts.length >= 2) serviceId = parts[0]
  }
  if (!serviceId) return null
  return {
    id: serviceId,
    name: SERVICE_DISPLAY_NAMES[serviceId] || serviceId,
  }
}

function extractTextFromNode(node, parts = []) {
  if (typeof node === 'string') {
    if (node.trim()) parts.push(node)
    return parts
  }
  if (Array.isArray(node)) {
    for (const item of node) extractTextFromNode(item, parts)
    return parts
  }
  if (!isRecord(node)) return parts
  if (typeof node.markdown === 'string' && node.markdown.trim()) {
    parts.push(node.markdown)
  } else if (typeof node.text === 'string' && node.text.trim()) {
    parts.push(node.text)
  } else if (typeof node.content === 'string' && node.content.trim()) {
    parts.push(node.content)
  } else if (Array.isArray(node.content)) {
    for (const part of node.content) {
      if (typeof part === 'string' && part.trim()) parts.push(part)
      else if (isRecord(part) && (!part.type || part.type === 'text' || part.type === 'markdown')) {
        extractTextFromNode(part, parts)
      }
    }
  }
  for (const key of ['blocks', 'parts']) {
    if (Array.isArray(node[key])) {
      for (const blk of node[key]) {
        if (isRecord(blk) && ['tool', 'tool_call', 'toolCall', 'tool_result'].includes(blk.type)) continue
        extractTextFromNode(blk, parts)
      }
    }
  }
  return parts
}

function collectToolNodes(node, out = [], seen = new Set(), inToolCollection = false) {
  if (!node || typeof node !== 'object' || seen.has(node)) return out
  seen.add(node)
  if (Array.isArray(node)) {
    for (const item of node) collectToolNodes(item, out, seen, inToolCollection)
    return out
  }
  const looksLikeToolNode = inToolCollection
    || ['tool', 'tool_call', 'toolCall', 'tool_result'].includes(node.type)
    || node.result !== undefined
    || node.output !== undefined
    || node.structuredContent !== undefined
  const toolName = node.toolName || node.tool_name || node.function?.name || (looksLikeToolNode ? node.name : '')
  if (typeof toolName === 'string' && toolName.trim()) {
    out.push({
      name: toolName.trim(),
      payload: node.result ?? node.output ?? node.response ?? node.content ?? node.structuredContent ?? node,
    })
  }
  for (const key of ['toolCalls', 'tool_calls', 'subCalls', 'sub_calls', 'calls']) {
    if (node[key]) collectToolNodes(node[key], out, seen, true)
  }
  for (const key of ['steps', 'blocks', 'parts', 'artifacts']) {
    if (node[key]) collectToolNodes(node[key], out, seen, false)
  }
  return out
}

function messageIdOf(msg) {
  return msg?.id ?? msg?.messageId ?? msg?.message_id ?? null
}

function messageRoleOf(msg) {
  return String(msg?.role ?? msg?.author?.role ?? msg?.sender ?? '').toLowerCase()
}

function findTurnContext(snapshot, messageId) {
  if (!snapshot || typeof snapshot !== 'object') return null
  const flat = snapshot.messages ?? snapshot.nodes ?? snapshot.items
  if (Array.isArray(flat) && flat.length > 0) {
    let idx = messageId ? flat.findIndex(m => messageIdOf(m) === messageId) : -1
    if (idx < 0) {
      for (let i = flat.length - 1; i >= 0; i -= 1) {
        if (messageRoleOf(flat[i]) === 'assistant') {
          idx = i
          break
        }
      }
    }
    if (idx >= 0) {
      let start = idx
      while (start > 0 && messageRoleOf(flat[start - 1]) !== 'user') start -= 1
      const userMsg = start > 0 && messageRoleOf(flat[start - 1]) === 'user' ? flat[start - 1] : null
      return { userMsg, assistantNodes: flat.slice(start, idx + 1) }
    }
  }
  const turns = snapshot.turns
  if (Array.isArray(turns) && turns.length > 0) {
    const matchedTurn = (messageId && turns.find(t => (
      t?.id === messageId
      || messageIdOf(t?.assistantMessage) === messageId
      || (Array.isArray(t?.messages) && t.messages.some(m => messageIdOf(m) === messageId))
    ))) || turns[turns.length - 1]
    if (matchedTurn) {
      const assistantNodes = []
      if (matchedTurn.assistantMessage) assistantNodes.push(matchedTurn.assistantMessage)
      if (Array.isArray(matchedTurn.messages)) {
        assistantNodes.push(...matchedTurn.messages.filter(m => messageRoleOf(m) !== 'user'))
      }
      if (Array.isArray(matchedTurn.blocks)) assistantNodes.push({ blocks: matchedTurn.blocks })
      if (Array.isArray(matchedTurn.toolCalls)) assistantNodes.push({ toolCalls: matchedTurn.toolCalls })
      const userFromMessages = Array.isArray(matchedTurn.messages)
        ? matchedTurn.messages.find(m => messageRoleOf(m) === 'user')
        : null
      return {
        userMsg: matchedTurn.userMessage ?? matchedTurn.request ?? userFromMessages ?? null,
        assistantNodes,
      }
    }
  }
  return null
}

function buildSuggestedTitle(question, markdown, charts) {
  const mdLines = (markdown || '').split(/\r?\n/).map(l => l.trim()).filter(Boolean)
  const heading = mdLines.find(l => /^#{1,3}\s+/.test(l))
  const raw = heading
    ? heading.replace(/^#{1,3}\s+/, '').trim()
    : (question || '').split(/\r?\n/)[0]?.trim() || charts[0]?.title || mdLines[0] || 'AI 分析成果'
  return raw.replace(/[`*_>#]/g, '').trim().slice(0, 60) || 'AI 分析成果'
}

function collectTurnFromProps(props = {}, snapshots = {}) {
  const convState = snapshots?.convState
  const chatState = snapshots?.chatState
  const messageId = props.messageId ?? props.message?.id ?? null

  const turnCtx = findTurnContext(convState, messageId)
    || findTurnContext(chatState, messageId)
    || findTurnContext(convState?.currentTurn ? { turns: [convState.currentTurn] } : null, messageId)

  let question = ''
  const assistantNodes = []
  if (turnCtx) {
    question = extractTextFromNode(turnCtx.userMsg).join('\n').trim()
    assistantNodes.push(...turnCtx.assistantNodes)
  } else if (props.message) {
    assistantNodes.push(props.message)
  }

  const mdParts = []
  for (const node of assistantNodes) {
    extractTextFromNode(node, mdParts)
  }
  let markdown = mdParts.join('\n\n').trim()
  if (!markdown && typeof props.text === 'string') {
    markdown = props.text.trim()
  }

  const charts = []
  const chartFingerprints = new Set()
  const services = []
  const seenServices = new Set()

  const addChart = (chart) => {
    if (!chart || !chart.option) return
    const fp = JSON.stringify(chart.option)
    if (chartFingerprints.has(fp)) return
    chartFingerprints.add(fp)
    charts.push({
      id: `chart-${charts.length + 1}`,
      title: chart.title || '交互式图表',
      option: chart.option,
      summary: chart.summary ?? null,
    })
  }

  for (const toolCall of collectToolNodes(assistantNodes)) {
    const svc = extractServiceFromToolName(toolCall.name)
    if (svc && !seenServices.has(svc.id)) {
      seenServices.add(svc.id)
      services.push(svc)
    }
    const artifact = parseToolArtifact(toolCall.payload)
    if (artifact) addChart(artifact)
  }

  const extracted = extractAndStripChartsFromMarkdown(markdown)
  for (const mdChart of extracted.charts) {
    addChart(mdChart)
  }
  markdown = extracted.cleanedMarkdown

  return {
    suggested_title: buildSuggestedTitle(question, markdown, charts),
    question,
    markdown,
    charts,
    used_services: services,
  }
}

module.exports = {
  collectTurnFromProps,
  extractServiceFromToolName,
  extractChartsFromMarkdown,
  extractAndStripChartsFromMarkdown,
  parseToolArtifact,
}
