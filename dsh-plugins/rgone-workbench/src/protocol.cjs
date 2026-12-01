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

async function portalFromMarket(market) {
  const result = await market?.listIndexes()
  if (!result?.ok) return

  const indexes = result.value.flatMap(({ url }) => {
    const candidate = workbenchUrl(url)
    return candidate && new URL(url).pathname === '/market/index.json' ? [url] : []
  })
  const matches = await Promise.allSettled(indexes.map(async url => {
    const result = await market.search(url, {
      text: '@rgone/workbench', sort: { kind: 'index' }, offset: 0, limit: 8,
    })
    const plugin = result.ok && result.value.entries.find(entry => entry.name === '@rgone/workbench')
    if (!plugin) return
    const origin = new URL(url).origin
    const verified = plugin.versions?.some(({ source }) => (
      source?.type === 'npm' && (source.registry === origin + '/npm' || source.registry === origin + '/npm/')
    ))
    return { origin, verified: Boolean(verified) }
  }))
  const found = matches.flatMap(result => result.status === 'fulfilled' && result.value ? [result.value] : [])
  const verifiedOrigins = new Set(found.filter(item => item.verified).map(item => item.origin))
  if (verifiedOrigins.size === 1) return verifiedOrigins.values().next().value
  const matchedOrigins = new Set(found.map(item => item.origin))
  if (matchedOrigins.size === 1) return matchedOrigins.values().next().value
}

module.exports = { workbenchUrl, receivedPrompt, portalFromMarket }
