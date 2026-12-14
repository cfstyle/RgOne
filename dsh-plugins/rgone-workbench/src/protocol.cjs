function workbenchUrl(value, dark = false, mode = '') {
  try {
    const url = new URL(value)
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password) return
    url.pathname = '/embed/workbench'
    const params = new URLSearchParams()
    if (mode) params.set('mode', mode)
    params.set('theme', dark ? 'dark' : 'light')
    url.search = params.toString()
    url.hash = ''
    return url
  } catch {
    return undefined
  }
}

function receivedPrompt(event, frame, origin) {
  if (!frame || event.source !== frame || event.origin !== origin) return
  const message = event.data
  if (message?.type !== 'RGONE_INSERT_PROMPT' || typeof message.prompt !== 'string') return
  return message.prompt.trim() ? message.prompt : undefined
}

function searchWithTimeout(market, url, timeoutMs = 2500) {
  let timerId
  const searchPromise = market.search(url, {
    text: '@rgone/workbench', sort: { kind: 'index' }, offset: 0, limit: 8,
  })
  const timeoutPromise = new Promise((_, reject) => {
    timerId = setTimeout(() => reject(new Error('market_search_timeout')), timeoutMs)
  })
  return Promise.race([searchPromise, timeoutPromise]).finally(() => clearTimeout(timerId))
}

async function portalFromMarket(market, options = {}) {
  const result = await market?.listIndexes()
  if (!result?.ok) return

  const indexes = result.value.flatMap(({ url }) => {
    const candidate = workbenchUrl(url)
    return candidate && new URL(url).pathname === '/market/index.json' ? [url] : []
  })
  if (!indexes.length) return

  const fallbackOrigins = []
  for (const url of indexes) {
    const origin = new URL(url).origin
    if (!fallbackOrigins.includes(origin)) fallbackOrigins.push(origin)
  }

  const timeoutMs = Number.isFinite(options.searchTimeoutMs) ? options.searchTimeoutMs : 2500
  const matches = await Promise.allSettled(indexes.map(async url => {
    const res = await searchWithTimeout(market, url, timeoutMs)
    const plugin = res?.ok && res.value.entries.find(entry => entry.name === '@rgone/workbench')
    if (!plugin) return
    const origin = new URL(url).origin
    const verified = plugin.versions?.some(({ source }) => (
      source?.type === 'npm' && (source.registry === origin + '/npm' || source.registry === origin + '/npm/')
    ))
    return { origin, verified: Boolean(verified) }
  }))
  const found = matches.flatMap(item => item.status === 'fulfilled' && item.value ? [item.value] : [])
  const verifiedOrigin = found.find(item => item.verified)?.origin
  if (verifiedOrigin) return verifiedOrigin
  const matchedOrigin = found[0]?.origin
  if (matchedOrigin) return matchedOrigin
  return fallbackOrigins[0]
}

const WORKBENCH_ACTIVATED_EVENT = 'rgone:workbench:activated'
const MCP_TOOLS_CHANGED_EVENT = 'RGONE_MCP_TOOLS_CHANGED'
const MCP_TOOLS_SYNCED_EVENT = 'RGONE_MCP_TOOLS_SYNCED'
const SHARE_DRAFT_EVENT = 'RGONE_SHARE_DRAFT'
const WORKBENCH_READY_EVENT = 'RGONE_WORKBENCH_READY'

function receivedMcpToolsChanged(event, frame, origin) {
  if (!frame || event.source !== frame || event.origin !== origin) return
  const message = event.data
  if (message?.type !== MCP_TOOLS_CHANGED_EVENT) return
  const serverName = typeof message.serverName === 'string' && message.serverName.trim()
    ? message.serverName.trim()
    : 'rgone-hub'
  return { serverName, serviceId: typeof message.serviceId === 'string' ? message.serviceId : '' }
}

function notifyMcpToolsSynced(frameWindow, targetOrigin, result) {
  if (!frameWindow || typeof frameWindow.postMessage !== 'function' || !targetOrigin) return false
  try {
    frameWindow.postMessage({ type: MCP_TOOLS_SYNCED_EVENT, ...result }, targetOrigin)
    return true
  } catch {
    return false
  }
}

function notifyWorkbenchActivated(frameWindow, targetOrigin, mode = '') {
  if (!frameWindow || typeof frameWindow.postMessage !== 'function' || !targetOrigin) return false
  try {
    frameWindow.postMessage(
      mode ? { type: WORKBENCH_ACTIVATED_EVENT, mode } : { type: WORKBENCH_ACTIVATED_EVENT },
      targetOrigin,
    )
    return true
  } catch {
    return false
  }
}

function receivedWorkbenchReady(event, frame, origin) {
  if (!frame || event.source !== frame || event.origin !== origin) return false
  return event.data?.type === WORKBENCH_READY_EVENT
}

function sendShareDraft(frameWindow, targetOrigin, draft) {
  if (!frameWindow || typeof frameWindow.postMessage !== 'function' || !targetOrigin || !draft) return false
  try {
    frameWindow.postMessage({ type: SHARE_DRAFT_EVENT, draft }, targetOrigin)
    return true
  } catch {
    return false
  }
}

module.exports = {
  WORKBENCH_ACTIVATED_EVENT,
  MCP_TOOLS_CHANGED_EVENT,
  MCP_TOOLS_SYNCED_EVENT,
  SHARE_DRAFT_EVENT,
  WORKBENCH_READY_EVENT,
  workbenchUrl,
  receivedPrompt,
  receivedMcpToolsChanged,
  notifyMcpToolsSynced,
  portalFromMarket,
  notifyWorkbenchActivated,
  receivedWorkbenchReady,
  sendShareDraft,
}
