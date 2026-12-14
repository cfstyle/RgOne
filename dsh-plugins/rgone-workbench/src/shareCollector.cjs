const ARTIFACT_TYPE = 'rgone.echarts.v1'
const MAX_TEXT_LENGTH = 2_000_000
const NODE_TOOL_KINDS = new Set([
  'tool', 'tool_call', 'tool-call', 'toolcall',
  'tool_result', 'tool-result', 'toolresult',
])
const SKIP_TEXT_KINDS = new Set([
  'thinking', 'reasoning', 'thought', 'analysis',
  'system', 'context', 'reminder', 'command', 'meta', 'status',
])
const ALLOWED_TEXT_BLOCK_TYPES = new Set([
  'text', 'markdown', 'message', 'answer', 'output',
  'assistant', 'assistant-step', 'paragraph', 'content', 'mdx',
])
const NODE_WRAPPER_KEYS = ['data', 'payload', 'message', 'body']
const NODE_CHILD_LIST_KEYS = ['blocks', 'parts', 'steps', 'entries', 'items']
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

function isObjectNode(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value) && !(value instanceof Map) && !(value instanceof Set)
}

function isMapLike(value) {
  return value instanceof Map || (Boolean(value) && typeof value.get === 'function' && typeof value.values === 'function')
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
  if (!isObjectNode(block)) return undefined

  const direct = artifactFromObject(block)
  if (direct) return direct

  if (block.type === 'text' && typeof block.text === 'string') {
    const fromText = parseToolArtifact(block.text, depth + 1)
    if (fromText) return fromText
  }

  for (const key of ['structuredContent', 'structured_content', 'result', 'output', 'data', 'payload', 'response', 'message', 'body', 'artifacts']) {
    if (key in block) {
      const nested = parseToolArtifact(block[key], depth + 1)
      if (nested) return nested
    }
  }

  if (typeof block.content === 'string' || Array.isArray(block.content) || isObjectNode(block.content)) {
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

function normalizeChartTitle(title) {
  if (typeof title !== 'string') return ''
  const cleaned = title
    .toLowerCase()
    .replace(/[\s()（）[\]【】:：\-—·.,，。!！?？]/g, '')
  if (!cleaned || cleaned === '交互式图表') return ''
  return cleaned
}

function buildSeriesDataSignature(option) {
  if (!isRecord(option) || !Array.isArray(option.series) || option.series.length === 0) return ''
  const parts = []
  for (const s of option.series) {
    if (!isRecord(s)) continue
    const type = typeof s.type === 'string' ? s.type.trim().toLowerCase() : ''
    const rawData = Array.isArray(s.data) ? s.data : []
    const vals = rawData.map((item) => {
      if (isRecord(item) && 'value' in item) return item.value ?? null
      return item ?? null
    })
    parts.push(`${type}:${JSON.stringify(vals)}`)
  }
  return parts.length > 0 ? parts.join('|') : ''
}

function createChartRegistry() {
  const charts = []
  const fpToId = new Map()
  const titleToId = new Map()
  const seriesToId = new Map()

  const register = (chart) => {
    if (!chart || !chart.option) return null
    const fp = JSON.stringify(chart.option)
    const titleKey = normalizeChartTitle(chart.title)
    const seriesKey = buildSeriesDataSignature(chart.option)

    const existingId = fpToId.get(fp)
      || (titleKey ? titleToId.get(titleKey) : null)
      || (seriesKey ? seriesToId.get(seriesKey) : null)

    if (existingId) {
      const existingChart = charts.find(c => c.id === existingId)
      if (existingChart && !existingChart.summary && chart.summary) {
        existingChart.summary = chart.summary
      }
      if (!fpToId.has(fp)) fpToId.set(fp, existingId)
      if (titleKey && !titleToId.has(titleKey)) titleToId.set(titleKey, existingId)
      if (seriesKey && !seriesToId.has(seriesKey)) seriesToId.set(seriesKey, existingId)
      return existingId
    }

    const id = `chart-${charts.length + 1}`
    fpToId.set(fp, id)
    if (titleKey) titleToId.set(titleKey, id)
    if (seriesKey) seriesToId.set(seriesKey, id)
    charts.push({
      id,
      title: chart.title || '交互式图表',
      option: chart.option,
      summary: chart.summary ?? null,
    })
    return id
  }
  return { charts, register }
}

function extractChartsFromMarkdown(markdown) { return extractAndStripChartsFromMarkdown(markdown).charts }

function extractAndStripChartsFromMarkdown(markdown, registerChart = null) {
  if (typeof markdown !== 'string' || !markdown) {
    return { charts: [], cleanedMarkdown: typeof markdown === 'string' ? markdown : '' }
  }
  const localRegistry = registerChart ? null : createChartRegistry()
  const register = registerChart || localRegistry.register
  const localCharts = []
  const cleaned = markdown
    .replace(/```(echarts|json)\s*\r?\n([\s\S]*?)```/gi, (fullMatch, rawLang, code) => {
      const parsed = parseMarkdownFenceChart(rawLang.toLowerCase(), code)
      if (!parsed) return fullMatch
      const chartId = register(parsed)
      if (!chartId) return fullMatch
      if (registerChart) localCharts.push({ ...parsed, id: chartId })
      return `\n\n[[RGONE_CHART:${chartId}]]\n\n`
    })
    .replace(/\n{3,}/g, '\n\n')
    .trim()
  return {
    charts: localRegistry ? localRegistry.charts : localCharts,
    cleanedMarkdown: cleaned,
  }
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

function isAllowedTextBlock(blk) {
  if (!isObjectNode(blk)) return true
  if (isHiddenNode(blk)) return false
  const bt = String(blk.kind ?? blk.type ?? blk.role ?? '').toLowerCase()
  if (!bt) return true
  if (NODE_TOOL_KINDS.has(bt) || SKIP_TEXT_KINDS.has(bt)) return false
  return ALLOWED_TEXT_BLOCK_TYPES.has(bt) || bt.startsWith('text') || bt.startsWith('markdown')
}

function extractTextFromNode(node, parts = [], seen = new Set(), { strictBlocks = false } = {}) {
  if (typeof node === 'string') {
    if (node.trim()) parts.push(node)
    return parts
  }
  if (Array.isArray(node)) {
    for (const item of node) extractTextFromNode(item, parts, seen, { strictBlocks })
    return parts
  }
  if (isMapLike(node)) {
    for (const item of node.values()) extractTextFromNode(item, parts, seen, { strictBlocks })
    return parts
  }
  if (!isObjectNode(node) || seen.has(node)) return parts
  seen.add(node)

  if (isHiddenNode(node)) return parts
  const nodeKind = String(node.kind ?? node.type ?? node.role ?? '').toLowerCase()
  if (NODE_TOOL_KINDS.has(nodeKind) || SKIP_TEXT_KINDS.has(nodeKind)) return parts
  if (strictBlocks && !isAllowedTextBlock(node)) return parts

  let foundDirectText = false
  if (typeof node.markdown === 'string' && node.markdown.trim()) {
    parts.push(node.markdown)
    foundDirectText = true
  } else if (typeof node.text === 'string' && node.text.trim()) {
    parts.push(node.text)
    foundDirectText = true
  } else if (typeof node.content === 'string' && node.content.trim()) {
    parts.push(node.content)
    foundDirectText = true
  } else if (Array.isArray(node.content)) {
    for (const part of node.content) {
      if (typeof part === 'string' && part.trim()) {
        parts.push(part)
        foundDirectText = true
      } else if (isObjectNode(part)) {
        const partType = String(part.kind ?? part.type ?? '').toLowerCase()
        if (!partType || partType === 'text' || partType === 'markdown') {
          const before = parts.length
          extractTextFromNode(part, parts, seen, { strictBlocks })
          if (parts.length > before) foundDirectText = true
        }
      }
    }
  }

  if (!foundDirectText) {
    for (const wrapKey of NODE_WRAPPER_KEYS) {
      const wrapped = node[wrapKey]
      if (wrapped === undefined || wrapped === null) continue
      if (typeof wrapped === 'string') {
        if (wrapKey !== 'payload' && wrapped.trim()) parts.push(wrapped)
      } else {
        extractTextFromNode(wrapped, parts, seen, { strictBlocks })
      }
    }
  }

  for (const key of NODE_CHILD_LIST_KEYS) {
    const childList = node[key]
    if (Array.isArray(childList)) {
      for (const blk of childList) {
        if (!isAllowedTextBlock(blk)) continue
        extractTextFromNode(blk, parts, seen, { strictBlocks: true })
      }
    } else if (isMapLike(childList)) {
      for (const blk of childList.values()) {
        if (!isAllowedTextBlock(blk)) continue
        extractTextFromNode(blk, parts, seen, { strictBlocks: true })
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
  if (isMapLike(node)) {
    for (const item of node.values()) collectToolNodes(item, out, seen, inToolCollection)
    return out
  }

  const nodeKind = String(node.kind ?? node.type ?? node.role ?? '').toLowerCase()
  const looksLikeToolNode = inToolCollection
    || NODE_TOOL_KINDS.has(nodeKind)
    || node.result !== undefined
    || node.output !== undefined
    || node.structuredContent !== undefined
    || node.structured_content !== undefined
  const nestedToolName = looksLikeToolNode
    ? (node.name || node.data?.toolName || node.data?.tool_name || node.data?.name || node.payload?.toolName || node.payload?.tool_name || node.payload?.name)
    : ''
  const toolName = node.toolName || node.tool_name || node.function?.name || node.tool?.name || nestedToolName
  if (typeof toolName === 'string' && toolName.trim()) {
    out.push({
      name: toolName.trim(),
      payload: node.result ?? node.output ?? node.response ?? node.structuredContent ?? node.structured_content ?? node.content ?? node.payload ?? node.data ?? node,
    })
  }
  for (const key of ['toolCalls', 'tool_calls', 'subCalls', 'sub_calls', 'calls']) {
    if (node[key]) collectToolNodes(node[key], out, seen, true)
  }
  for (const key of ['steps', 'blocks', 'parts', 'artifacts', ...NODE_WRAPPER_KEYS, 'entries', 'items']) {
    if (node[key]) collectToolNodes(node[key], out, seen, false)
  }
  return out
}

function messageIdOf(msg) {
  const raw = msg?.messageId ?? msg?.message_id ?? msg?.data?.messageId ?? msg?.data?.message_id
    ?? msg?.message?.id ?? msg?.message?.messageId
    ?? msg?.id ?? msg?.key ?? msg?.seq ?? msg?.anchorSeq
    ?? msg?.data?.id ?? msg?.data?.key ?? msg?.message?.key
  return raw === undefined || raw === null ? null : String(raw)
}

function matchesMessageId(msg, targetId) {
  if (!msg || typeof msg !== 'object' || targetId === null || targetId === undefined) return false
  const target = String(targetId)
  const candidates = [
    msg.messageId,
    msg.message_id,
    msg.data?.messageId,
    msg.data?.message_id,
    msg.message?.id,
    msg.message?.messageId,
    msg.id,
    msg.key,
    msg.seq,
    msg.anchorSeq,
    msg.data?.id,
    msg.data?.key,
    msg.message?.key,
  ]
  return candidates.some(v => v !== undefined && v !== null && String(v) === target)
}

function messageRoleOf(msg) {
  return String(
    msg?.role
    ?? msg?.kind
    ?? msg?.type
    ?? msg?.author?.role
    ?? msg?.sender
    ?? msg?.data?.role
    ?? msg?.data?.kind
    ?? msg?.data?.type
    ?? msg?.message?.role
    ?? msg?.message?.kind
    ?? ''
  ).toLowerCase()
}

function isAssistantRole(msg) {
  const role = messageRoleOf(msg)
  return role === 'assistant' || role === 'assistant-step' || role.startsWith('assistant')
}

function isUserRole(msg) {
  return messageRoleOf(msg) === 'user'
}

function isHiddenNode(msg) {
  return String(msg?.visibility ?? msg?.data?.visibility ?? '').toLowerCase() === 'hidden'
}

function extractNodesList(snapshot) {
  if (!snapshot || typeof snapshot !== 'object') return null
  const raw = snapshot.messages ?? snapshot.nodes ?? snapshot.items
  if (Array.isArray(raw)) {
    return raw.length > 0 ? raw : null
  }
  if (isMapLike(raw)) {
    if (Array.isArray(snapshot.order) && snapshot.order.length > 0) {
      const ordered = snapshot.order
        .map(k => (raw.has?.(k) ? raw.get(k) : raw.get(String(k))))
        .filter(Boolean)
      if (ordered.length > 0) return ordered
    }
    const all = Array.from(raw.values()).filter(Boolean)
    return all.length > 0 ? all : null
  }
  return null
}

function normalizeSnapshot(snapshot) {
  if (!snapshot || typeof snapshot !== 'object') return null
  const nodes = extractNodesList(snapshot)
  if (nodes) {
    return { ...snapshot, nodes, messages: nodes }
  }
  if (Array.isArray(snapshot.turns) && snapshot.turns.length > 0) {
    return snapshot
  }
  return null
}

function collectSnapshotCandidates(convState, chatState) {
  const chatView = typeof convState?.views?.get === 'function'
    ? convState.views.get('chat')
    : convState?.views?.chat
  const candidates = [
    chatState,
    chatState?.legacy,
    chatView,
    chatView?.legacy,
    convState,
    convState?.currentTurn ? { turns: [convState.currentTurn] } : null,
  ]
  const seen = new Set()
  const out = []
  for (const item of candidates) {
    if (item && typeof item === 'object' && !seen.has(item)) {
      seen.add(item)
      out.push(item)
    }
  }
  return out
}

function extractTurnMarkdown(assistantNodes) {
  const mdParts = []
  for (const node of assistantNodes) {
    if (!isMarkdownCandidateNode(node)) continue
    extractTextFromNode(node, mdParts)
  }
  return mdParts.join('\n\n').trim()
}

function hasVisibleTurnContent(turn) {
  const visibleNodes = (turn.assistantNodes || []).filter(n => !isHiddenNode(n))
  if (visibleNodes.length === 0) return false
  if (extractTurnMarkdown(visibleNodes)) return true
  if (collectToolNodes(visibleNodes).length > 0) return true
  return visibleNodes.some(
    n => isAssistantRole(n) || ['turn-process', 'model', 'ai'].includes(messageRoleOf(n)),
  )
}

function buildOrderedTurns(flat) {
  if (!Array.isArray(flat) || flat.length === 0) return []

  const hasLocationTurn = flat.some(
    n => n?.location?.turn !== undefined && n?.location?.turn !== null,
  )
  const rawTurns = []

  if (hasLocationTurn) {
    const groups = new Map()
    let lastKey = null
    for (const node of flat) {
      const turnVal = node?.location?.turn
      const key = turnVal !== undefined && turnVal !== null ? String(turnVal) : lastKey
      if (key === null) continue
      lastKey = key
      if (!groups.has(key)) {
        groups.set(key, { turnId: turnVal ?? key, nodes: [] })
      }
      groups.get(key).nodes.push(node)
    }
    for (const group of groups.values()) {
      const userMsgs = group.nodes.filter(n => isUserRole(n))
      const assistantNodes = group.nodes.filter(n => !isUserRole(n))
      rawTurns.push({
        turnId: group.turnId,
        userMsg: userMsgs.length > 0 ? (userMsgs.length === 1 ? userMsgs[0] : userMsgs) : null,
        assistantNodes,
        allNodes: group.nodes,
      })
    }
  } else {
    let current = { turnId: null, userMsg: null, assistantNodes: [], allNodes: [] }
    for (const node of flat) {
      if (isUserRole(node)) {
        if (current.userMsg || current.assistantNodes.length > 0) {
          rawTurns.push(current)
          current = { turnId: null, userMsg: node, assistantNodes: [], allNodes: [node] }
        } else {
          current.userMsg = node
          current.allNodes.push(node)
        }
      } else {
        current.assistantNodes.push(node)
        current.allNodes.push(node)
      }
    }
    if (current.userMsg || current.assistantNodes.length > 0) {
      rawTurns.push(current)
    }
  }

  return rawTurns.filter(hasVisibleTurnContent)
}

function buildOrderedTurnsFromSnapshot(snapshot) {
  if (!snapshot || typeof snapshot !== 'object') return []
  const flat = extractNodesList(snapshot)
  if (Array.isArray(flat) && flat.length > 0) {
    return buildOrderedTurns(flat)
  }
  const turns = snapshot.turns
  if (Array.isArray(turns) && turns.length > 0) {
    const out = []
    for (const t of turns) {
      if (!t || typeof t !== 'object') continue
      const assistantNodes = []
      if (t.assistantMessage) assistantNodes.push(t.assistantMessage)
      if (Array.isArray(t.messages)) {
        assistantNodes.push(...t.messages.filter(m => !isUserRole(m)))
      }
      if (Array.isArray(t.blocks)) assistantNodes.push({ blocks: t.blocks })
      if (Array.isArray(t.toolCalls)) assistantNodes.push({ toolCalls: t.toolCalls })
      const userFromMessages = Array.isArray(t.messages)
        ? t.messages.find(m => isUserRole(m))
        : null
      const userMsg = t.userMessage ?? t.request ?? userFromMessages ?? null
      const allNodes = [userMsg, ...assistantNodes].filter(Boolean)
      const turn = {
        turnId: t.id ?? t.turnId ?? t.turn ?? null,
        userMsg,
        assistantNodes,
        allNodes,
        rawTurn: t,
      }
      if (hasVisibleTurnContent(turn)) out.push(turn)
    }
    return out
  }
  return []
}

function findTurnContext(snapshot, messageId) {
  const ordered = buildOrderedTurnsFromSnapshot(snapshot)
  if (ordered.length === 0) return null
  if (messageId !== null && messageId !== undefined) {
    const target = String(messageId)
    const hit = ordered.find(t => (
      (t.turnId !== null && t.turnId !== undefined && String(t.turnId) === target)
      || t.allNodes.some(n => matchesMessageId(n, target))
    ))
    if (hit) return hit
  }
  return ordered[ordered.length - 1]
}

function extractPropMatchers(props) {
  const propIds = []
  const propTurns = []
  const seenIds = new Set()
  const seenTurns = new Set()

  const addId = (val) => {
    if (val === undefined || val === null || val === '') return
    const s = String(val)
    if (!seenIds.has(s)) {
      seenIds.add(s)
      propIds.push(s)
    }
  }
  const addTurn = (val) => {
    if (val === undefined || val === null || val === '') return
    const s = String(val)
    if (!seenTurns.has(s)) {
      seenTurns.add(s)
      propTurns.push(s)
    }
  }

  const objects = [
    props,
    props?.message,
    props?.node,
    props?.item,
    props?.entry,
    props?.data,
  ].filter(o => o && typeof o === 'object')

  for (const obj of objects) {
    for (const k of ['messageId', 'message_id', 'id', 'turnId', 'anchorSeq', 'seq', 'key']) {
      addId(obj[k])
    }
    for (const k of ['turn', 'turnIndex']) {
      addTurn(obj[k])
    }
    if (obj.location && typeof obj.location === 'object') {
      addTurn(obj.location.turn)
    }
  }

  const textCandidates = [
    props?.text,
    props?.content,
    props?.markdown,
    props?.copyText,
    props?.message?.text,
    props?.message?.content,
  ]
  let anchorText = ''
  for (const raw of textCandidates) {
    if (typeof raw === 'string' && raw.trim()) {
      anchorText = raw.replace(/\s+/g, ' ').trim()
      break
    }
  }

  return { propIds, propTurns, anchorText }
}

function buildSuggestedTitle(question, markdown, charts) {
  const chartTitle = typeof charts?.[0]?.title === 'string' ? charts[0].title.trim() : ''
  if (chartTitle && chartTitle !== '交互式图表') {
    return chartTitle.replace(/[`*_>#]/g, '').trim().slice(0, 60) || 'AI 分析成果'
  }
  const mdLines = (markdown || '').split(/\r?\n/).map(l => l.trim()).filter(Boolean)
  const heading = mdLines.find(l => /^#{1,3}\s+/.test(l))
  const raw = heading
    ? heading.replace(/^#{1,3}\s+/, '').trim()
    : (question || '').split(/\r?\n/)[0]?.trim() || mdLines[0] || 'AI 分析成果'
  return raw.replace(/[`*_>#]/g, '').trim().slice(0, 60) || 'AI 分析成果'
}

function isMarkdownCandidateNode(node) {
  if (!isObjectNode(node) || isHiddenNode(node)) return false
  const role = messageRoleOf(node)
  if (SKIP_TEXT_KINDS.has(role) || NODE_TOOL_KINDS.has(role)) return false
  return isAssistantRole(node) || role === 'turn-process' || role === 'model' || role === 'ai' || role === ''
}

function collectTurnFromProps(props = {}, snapshots = {}) {
  const convState = snapshots?.convState
  const chatState = snapshots?.chatState
  const buttonIndex = Number.isInteger(snapshots?.buttonIndex) ? snapshots.buttonIndex : -1
  const buttonCount = Number.isInteger(snapshots?.buttonCount) ? snapshots.buttonCount : 0
  const { propIds, propTurns, anchorText } = extractPropMatchers(props)

  const candidates = collectSnapshotCandidates(convState, chatState)
  const normalizedEntries = []
  let fallbackSampleNode = null
  for (const candidate of candidates) {
    const normalized = normalizeSnapshot(candidate)
    if (!normalized) continue
    if (!fallbackSampleNode && Array.isArray(normalized.nodes) && normalized.nodes.length > 0) {
      fallbackSampleNode = normalized.nodes[normalized.nodes.length - 1]
    }
    const orderedTurns = buildOrderedTurnsFromSnapshot(normalized)
    if (orderedTurns.length > 0) {
      normalizedEntries.push({ normalized, orderedTurns })
    }
  }

  let turnCtx = null

  // 第 1 级：跨全部 candidate 进行 ID / Turn 精确匹配
  if (propIds.length > 0 || propTurns.length > 0) {
    for (const { orderedTurns } of normalizedEntries) {
      turnCtx = orderedTurns.find((t) => {
        if (propTurns.length > 0) {
          const turnVal = t.turnId !== null && t.turnId !== undefined ? String(t.turnId) : null
          if (turnVal !== null && propTurns.includes(turnVal)) return true
          if (t.allNodes.some(n => n?.location?.turn !== undefined && n?.location?.turn !== null && propTurns.includes(String(n.location.turn)))) {
            return true
          }
        }
        if (propIds.length > 0) {
          const rawId = t.rawTurn?.id !== undefined && t.rawTurn?.id !== null ? String(t.rawTurn.id) : null
          if (rawId !== null && propIds.includes(rawId)) return true
          if (t.allNodes.some(n => propIds.some(id => matchesMessageId(n, id)))) return true
        }
        return false
      }) || null
      if (turnCtx) break
    }
  }

  // 第 2 级：文本锚点匹配
  if (!turnCtx && anchorText) {
    for (const { orderedTurns } of normalizedEntries) {
      turnCtx = orderedTurns.find((t) => {
        const turnMd = extractTurnMarkdown(t.assistantNodes).replace(/\s+/g, ' ').trim()
        return Boolean(turnMd) && (turnMd.includes(anchorText) || anchorText.includes(turnMd))
      }) || null
      if (turnCtx) break
    }
  }

  // 第 3 级：DOM 按钮序号对齐
  if (!turnCtx && buttonIndex >= 0) {
    for (const { orderedTurns } of normalizedEntries) {
      const len = orderedTurns.length
      if (len === 0) continue
      if (buttonCount === len && buttonIndex < len) {
        turnCtx = orderedTurns[buttonIndex]
        break
      }
      if (buttonCount > 0 && buttonCount < len) {
        const alignedIdx = len - buttonCount + buttonIndex
        if (alignedIdx >= 0 && alignedIdx < len) {
          turnCtx = orderedTurns[alignedIdx]
          break
        }
      }
    }
  }

  // 第 4 级：最终兜底取最后一个可见轮次
  if (!turnCtx && normalizedEntries.length > 0) {
    const firstOrdered = normalizedEntries[0].orderedTurns
    turnCtx = firstOrdered[firstOrdered.length - 1]
  }

  let question = ''
  const assistantNodes = []
  if (turnCtx) {
    question = extractTextFromNode(turnCtx.userMsg).join('\n').trim()
    assistantNodes.push(...turnCtx.assistantNodes)
  } else if (props.message) {
    assistantNodes.push(props.message)
  }

  let markdown = extractTurnMarkdown(assistantNodes)
  if (!markdown && typeof props.text === 'string') {
    markdown = props.text.trim()
  }

  const registry = createChartRegistry()
  const charts = registry.charts
  const services = []
  const seenServices = new Set()

  for (const toolCall of collectToolNodes(assistantNodes)) {
    const svc = extractServiceFromToolName(toolCall.name)
    if (svc && !seenServices.has(svc.id)) {
      seenServices.add(svc.id)
      services.push(svc)
    }
    const artifact = parseToolArtifact(toolCall.payload)
    if (artifact) registry.register(artifact)
  }

  const extracted = extractAndStripChartsFromMarkdown(markdown, registry.register)
  markdown = extracted.cleanedMarkdown

  if (!markdown && charts.length === 0 && typeof console !== 'undefined' && typeof console.warn === 'function') {
    const sampleNode = assistantNodes[assistantNodes.length - 1] ?? turnCtx?.userMsg ?? fallbackSampleNode ?? null
    console.warn('[rgone-share] empty draft', {
      propKeys: props && typeof props === 'object' ? Object.keys(props) : [],
      convKeys: convState && typeof convState === 'object' ? Object.keys(convState) : [],
      chatKeys: chatState && typeof chatState === 'object' ? Object.keys(chatState) : [],
      sampleNodeKeys: sampleNode && typeof sampleNode === 'object' ? Object.keys(sampleNode) : [],
    })
  }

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
  normalizeSnapshot,
  extractServiceFromToolName,
  extractChartsFromMarkdown,
  extractAndStripChartsFromMarkdown,
  parseToolArtifact,
}
