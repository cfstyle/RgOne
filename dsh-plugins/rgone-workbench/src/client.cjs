const { createElement: h, useEffect, useRef, useState } = require('react')
const { notifyMcpToolsSynced, notifyWorkbenchActivated, portalFromMarket, receivedMcpToolsChanged, receivedPrompt, receivedWorkbenchReady, workbenchUrl } = require('./protocol.cjs')
const { ShareActionButton, createShareBridge } = require('./shareTrigger.cjs')

const sidebarSlot = 'sidebar.panellist'
const mainSlot = 'main'
const inputLeftSlot = 'conversation.input.left'
const rightSidebarTabSlot = 'sidebar.right.pane.tab'
const assistantActionsSlot = 'conversation.chat.assistant-actions'
const pluginId = 'rgone-workbench'
const tilesTabId = 'rgone-tiles'
const storageKey = 'rgone-workbench.portal'
const title = 'RgOne 个人工作台'
const buildDefaultOrigin = typeof __RGONE_DEFAULT_PORTAL_URL__ === 'string' ? __RGONE_DEFAULT_PORTAL_URL__ : ''
const styles = `
.rgone-wb-panel {
  --wb-border: color-mix(in srgb, CanvasText 14%, Canvas);
  --wb-muted: color-mix(in srgb, CanvasText 68%, Canvas);
  --wb-surface: color-mix(in srgb, CanvasText 3%, Canvas);
  --wb-action: light-dark(#233d7b, #cedbff);
  --wb-action-text: light-dark(#fff, #172746);
  display: flex; flex-direction: column; width: 100%; height: 100%; min-height: 0;
  overflow: hidden; box-sizing: border-box;
  color-scheme: light; color: CanvasText; background: Canvas; line-height: 1.45;
}
.rgone-wb-panel[data-theme="dark"] { color-scheme: dark; }
.rgone-wb-panel button,
.rgone-wb-panel input,
.rgone-wb-panel textarea { font: inherit; box-sizing: border-box; }
.rgone-wb-header {
  display: flex; align-items: center; justify-content: space-between; flex-shrink: 0;
  gap: 10px; padding: 10px 16px; border-bottom: 1px solid var(--wb-border);
  background: var(--wb-surface);
}
.rgone-wb-header strong { font-size: 14px; font-weight: 650; }
.rgone-wb-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
.rgone-wb-panel .rgone-wb-button {
  appearance: none; border: 1px solid var(--wb-border); border-radius: 8px;
  padding: 5px 11px; color: inherit; background: Canvas; cursor: pointer; font-size: 12px;
}
.rgone-wb-panel .rgone-wb-button:hover { filter: brightness(.94); }
.rgone-wb-panel .rgone-wb-primary {
  color: var(--wb-action-text); border-color: transparent; background: var(--wb-action);
}
.rgone-wb-body {
  position: relative; display: flex; flex-direction: column; flex: 1 1 0; min-height: 0; overflow: auto;
}
.rgone-wb-frame-host {
  position: relative; flex: 1 1 0; width: 100%; height: 100%; min-height: 0;
  background: Canvas;
}
.rgone-wb-frame { display: block; width: 100%; height: 100%; border: 0; }
.rgone-wb-loading {
  position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center;
  justify-content: center; gap: 12px; background: Canvas; color: var(--wb-muted);
  font-size: 13px; z-index: 2; transition: opacity .18s ease;
}
.rgone-wb-spinner {
  width: 24px; height: 24px; border-radius: 50%;
  border: 2.5px solid color-mix(in srgb, CanvasText 16%, transparent);
  border-top-color: var(--wb-action);
  animation: rgone-wb-spin .75s linear infinite;
}
@keyframes rgone-wb-spin { to { transform: rotate(360deg); } }
.rgone-wb-form {
  display: grid; gap: 16px; width: min(460px, 100%); margin: 32px auto; padding: 20px;
  border: 1px solid var(--wb-border); border-radius: 14px; background: Canvas;
}
.rgone-wb-form label { display: grid; gap: 6px; font-size: 13px; font-weight: 600; }
.rgone-wb-panel input,
.rgone-wb-panel textarea {
  display: block; width: 100%; min-width: 0; padding: 9px 11px;
  border: 1px solid var(--wb-border); border-radius: 10px;
  background: Canvas; color: CanvasText; font-weight: 400;
}
.rgone-wb-help, .rgone-wb-status { color: var(--wb-muted); font-size: 13px; }
.rgone-wb-help { margin: 0; }
.rgone-wb-status { margin: 0; padding: 10px 16px; border-top: 1px solid var(--wb-border); flex-shrink: 0; }
.rgone-wb-copy {
  display: grid; gap: 8px; padding: 12px 16px; border-top: 1px solid var(--wb-border);
  background: var(--wb-surface); flex-shrink: 0;
}
.rgone-wb-copy-actions { display: flex; justify-content: flex-end; gap: 8px; }
.rgone-wb-tiles-btn {
  display: inline-flex; align-items: center; gap: 5px;
  appearance: none; border: 0; border-radius: 999px; padding: 5px 10px;
  color: inherit; background: transparent; cursor: pointer; font: inherit; font-size: 13px;
}
.rgone-wb-tiles-btn:hover { background: color-mix(in srgb, currentColor 9%, transparent); }
`

// Persistent fixed overlay root & iframe cache: iframes never move in the DOM (avoiding Chromium reload).
let overlayRoot = null
const frameCache = new Map()

function ensureOverlayRoot() {
  if (typeof document === 'undefined' || !document.body) return null
  if (!overlayRoot || !overlayRoot.isConnected) {
    overlayRoot = document.createElement('div')
    overlayRoot.setAttribute('data-rgone-wb-keepalive', 'true')
    overlayRoot.style.position = 'fixed'
    overlayRoot.style.inset = '0'
    overlayRoot.style.pointerEvents = 'none'
    overlayRoot.style.zIndex = '20'
    overlayRoot.style.overflow = 'hidden'
    document.body.appendChild(overlayRoot)
  }
  return overlayRoot
}

function getOrCreateFrame(origin, dark, mode = '') {
  const root = ensureOverlayRoot()
  if (!root) return null
  const url = workbenchUrl(origin, dark, mode)
  if (!url) return null
  const key = `${origin}|${mode || 'full'}|${dark ? 'dark' : 'light'}`
  let entry = frameCache.get(key)
  if (!entry) {
    const wrapper = document.createElement('div')
    wrapper.className = 'rgone-wb-overlay-frame'
    wrapper.setAttribute('data-rgone-wb-frame-key', key)
    wrapper.style.position = 'fixed'
    wrapper.style.top = '0px'
    wrapper.style.left = '0px'
    wrapper.style.width = '0px'
    wrapper.style.height = '0px'
    wrapper.style.visibility = 'hidden'
    wrapper.style.pointerEvents = 'none'
    wrapper.style.overflow = 'hidden'

    const el = document.createElement('iframe')
    el.src = url.href
    el.title = mode === 'tiles' ? 'RgOne 业务磁贴' : title
    el.sandbox = 'allow-same-origin allow-scripts allow-forms allow-popups allow-popups-to-escape-sandbox allow-downloads'
    el.allow = 'clipboard-write; clipboard-read'
    el.className = 'rgone-wb-frame'
    el.style.display = 'block'
    el.style.width = '100%'
    el.style.height = '100%'
    el.style.border = '0'

    wrapper.appendChild(el)
    root.appendChild(wrapper)

    entry = {
      key,
      wrapper,
      el,
      loaded: false,
      errored: false,
      wasVisible: false,
      activeOwner: null,
      listeners: new Set(),
    }
    el.addEventListener('load', () => {
      entry.loaded = true
      entry.errored = false
      for (const listener of entry.listeners) listener()
    })
    el.addEventListener('error', () => {
      entry.errored = true
      for (const listener of entry.listeners) listener()
    })
    frameCache.set(key, entry)
  } else if (entry.wrapper.parentNode !== root) {
    root.appendChild(entry.wrapper)
  }
  return entry
}

function isDarkTheme() {
  if (typeof document === 'undefined') return false
  return document.documentElement.hasAttribute('data-ds-dark-theme') ||
    document.body?.hasAttribute('data-ds-dark-theme') || false
}

function savedOrigin() {
  try {
    return workbenchUrl(window.localStorage.getItem(storageKey) ?? '')?.origin ?? ''
  } catch {
    return ''
  }
}

function persistOrigin(origin) {
  if (!origin) return
  try {
    window.localStorage.setItem(storageKey, origin)
  } catch {
    // Ignore storage restrictions
  }
}

function WorkbenchSidebarIcon({ size = 18 } = {}) {
  return h('svg', {
    width: size,
    height: size,
    viewBox: '0 0 18 18',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.5,
    strokeLinecap: 'round',
    strokeLinejoin: 'round',
    'aria-hidden': 'true',
  },
  h('rect', { x: 2.25, y: 2.25, width: 5.5, height: 5.5, rx: 1.25 }),
  h('rect', { x: 10.25, y: 2.25, width: 5.5, height: 5.5, rx: 1.25 }),
  h('rect', { x: 2.25, y: 10.25, width: 5.5, height: 5.5, rx: 1.25 }),
  h('rect', { x: 10.25, y: 10.25, width: 5.5, height: 5.5, rx: 1.25 }))
}

function TilesTriggerButton({ onOpenTiles }) {
  return h('span', null,
    h('style', null, styles),
    h('button', {
      type: 'button',
      className: 'rgone-wb-tiles-btn',
      title: '打开业务磁贴',
      onClick: onOpenTiles,
    },
    WorkbenchSidebarIcon({ size: 14 }),
    h('span', null, '磁贴')))
}

function WorkbenchPanel({ appendPrompt, refreshMcpServer, resolvePortal, defaultOrigin, mode = '', shareBridge = null }) {
  const mountRef = useRef(null)
  const frameWindowRef = useRef(null)
  const [origin, setOrigin] = useState(() => savedOrigin() || defaultOrigin || '')
  const [editing, setEditing] = useState(false)
  const [address, setAddress] = useState(origin)
  const [notice, setNotice] = useState('')
  const [prompt, setPrompt] = useState('')
  const [dark, setDark] = useState(isDarkTheme)
  const [frameState, setFrameState] = useState({ loaded: false, errored: false })
  const [frameVisible, setFrameVisible] = useState(false)
  const [reloadTick, setReloadTick] = useState(0)
  const [resolveFailed, setResolveFailed] = useState(false)
  const [resolveTick, setResolveTick] = useState(0)
  const isTiles = mode === 'tiles'

  useEffect(() => {
    if (typeof MutationObserver === 'undefined') return
    const syncTheme = () => setDark(isDarkTheme())
    const observer = new MutationObserver(syncTheme)
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-ds-dark-theme'] })
    if (document.body) {
      observer.observe(document.body, { attributes: true, attributeFilter: ['data-ds-dark-theme'] })
    }
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    if (origin || editing) return
    let cancelled = false
    setResolveFailed(false)
    const timer = typeof window !== 'undefined'
      ? window.setTimeout(() => { if (!cancelled) setResolveFailed(true) }, 4000)
      : null
    resolvePortal().then(found => {
      if (cancelled) return
      if (timer && typeof window !== 'undefined') window.clearTimeout(timer)
      if (found) {
        persistOrigin(found)
        setOrigin(found)
        setAddress(found)
        setResolveFailed(false)
      } else {
        setResolveFailed(true)
      }
    }, () => {
      if (!cancelled) {
        if (timer && typeof window !== 'undefined') window.clearTimeout(timer)
        setResolveFailed(true)
      }
    })
    return () => {
      cancelled = true
      if (timer && typeof window !== 'undefined') window.clearTimeout(timer)
    }
  }, [origin, editing, resolvePortal, resolveTick])

  useEffect(() => {
    if (editing || !origin) {
      frameWindowRef.current = null
      setFrameVisible(false)
      return
    }
    const host = mountRef.current
    const entry = getOrCreateFrame(origin, dark, mode)
    if (!host || !entry) return

    const owner = Symbol('workbench-panel')
    entry.activeOwner = owner

    const maxAncestorZIndex = () => {
      let maxZ = 0
      if (typeof window === 'undefined' || typeof window.getComputedStyle !== 'function') {
        return maxZ
      }
      let node = host
      while (node && node !== document) {
        try {
          const raw = window.getComputedStyle(node)?.zIndex
          if (raw && raw !== 'auto') {
            const parsed = Number.parseInt(raw, 10)
            if (Number.isFinite(parsed) && parsed > maxZ) maxZ = parsed
          }
        } catch {
          // Ignore non-element nodes
        }
        node = node.parentElement ?? node.parentNode
      }
      return maxZ
    }

    const syncOverlayRootZIndex = () => {
      if (!overlayRoot) return
      let topZ = 20
      for (const item of frameCache.values()) {
        if (item.activeOwner) {
          const z = Number.parseInt(item.wrapper.style.zIndex || '20', 10)
          if (Number.isFinite(z) && z > topZ) topZ = z
        }
      }
      overlayRoot.style.zIndex = String(topZ)
    }

    const ensureEmbedRoute = () => {
      const targetUrl = workbenchUrl(origin, dark, mode)
      if (!targetUrl) return
      try {
        const win = entry.el.contentWindow
        const currentPath = win?.location?.pathname
        const currentMode = new URLSearchParams(win?.location?.search || '').get('mode')
        const expectedMode = mode || null
        if (
          currentPath &&
          (currentPath !== targetUrl.pathname || currentMode !== expectedMode) &&
          typeof win?.location?.replace === 'function'
        ) {
          win.location.replace(targetUrl.href)
        }
      } catch {
        // Ignore cross-origin restrictions
      }
    }

    const syncRect = () => {
      if (entry.activeOwner !== owner) return
      const rect = host.getBoundingClientRect()
      const hostHidden = typeof window !== 'undefined' && typeof window.getComputedStyle === 'function'
        && window.getComputedStyle(host)?.visibility === 'hidden'
      const visible = !hostHidden && rect.width > 0 && rect.height > 0 && entry.loaded && !entry.errored
      const targetZ = visible ? String(Math.max(20, maxAncestorZIndex() + 1)) : '20'
      entry.wrapper.style.top = `${rect.top}px`
      entry.wrapper.style.left = `${rect.left}px`
      entry.wrapper.style.width = `${rect.width}px`
      entry.wrapper.style.height = `${rect.height}px`
      entry.wrapper.style.zIndex = targetZ
      entry.wrapper.style.visibility = visible ? 'visible' : 'hidden'
      entry.wrapper.style.pointerEvents = visible ? 'auto' : 'none'
      setFrameVisible(visible)
      syncOverlayRootZIndex()
      if (visible && !entry.wasVisible) {
        entry.wasVisible = true
        ensureEmbedRoute()
        const targetOrigin = workbenchUrl(origin, dark, mode)?.origin
        notifyWorkbenchActivated(entry.el.contentWindow, targetOrigin, mode)
      } else if (!visible) {
        entry.wasVisible = false
      }
    }

    const syncState = () => {
      setFrameState({ loaded: entry.loaded, errored: entry.errored })
      frameWindowRef.current = entry.el.contentWindow
      if (!isTiles) {
        const targetOrigin = workbenchUrl(origin, dark, mode)?.origin || origin
        shareBridge?.bindFrame(entry.el.contentWindow, targetOrigin, entry.loaded)
      }
      syncRect()
    }

    entry.listeners.add(syncState)
    syncState()

    let resizeObserver = null
    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver(syncRect)
      resizeObserver.observe(host)
      if (host.parentElement) resizeObserver.observe(host.parentElement)
      if (document.body) resizeObserver.observe(document.body)
    }
    let attrObserver = null
    if (typeof MutationObserver !== 'undefined') {
      attrObserver = new MutationObserver(syncRect)
      let node = host
      while (node && node !== document) {
        try {
          attrObserver.observe(node, { attributes: true, attributeFilter: ['class', 'style'] })
        } catch {
          // Ignore non-element nodes
        }
        node = node.parentElement ?? node.parentNode
      }
    }
    const onHostActivated = () => {
      if (entry.activeOwner !== owner || !entry.loaded || entry.errored) return
      if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return
      if (!entry.wasVisible) return
      ensureEmbedRoute()
      const targetOrigin = workbenchUrl(origin, dark, mode)?.origin
      notifyWorkbenchActivated(entry.el.contentWindow, targetOrigin, mode)
    }
    if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
      window.addEventListener('resize', syncRect)
      window.addEventListener('scroll', syncRect, true)
      window.addEventListener('focus', onHostActivated)
    }
    if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
      document.addEventListener('visibilitychange', onHostActivated)
      document.addEventListener('transitionend', syncRect, true)
      document.addEventListener('animationend', syncRect, true)
    }
    const rafId = typeof window !== 'undefined' && typeof window.requestAnimationFrame === 'function'
      ? window.requestAnimationFrame(syncRect)
      : null
    const settleTimers = typeof window !== 'undefined' && typeof window.setTimeout === 'function'
      ? [50, 150, 350, 600].map(delay => window.setTimeout(syncRect, delay))
      : []

    let timeoutId = null
    if (!entry.loaded && !entry.errored && typeof window !== 'undefined') {
      timeoutId = window.setTimeout(() => {
        if (!entry.loaded) {
          entry.errored = true
          setNotice(isTiles ? '磁贴加载超时，请检查门户地址或网络连接。' : '工作台加载超时，请检查门户地址或网络连接。')
          for (const listener of entry.listeners) listener()
        }
      }, 15000)
    }

    return () => {
      entry.listeners.delete(syncState)
      if (timeoutId && typeof window !== 'undefined') window.clearTimeout(timeoutId)
      for (const timerId of settleTimers) {
        if (typeof window !== 'undefined' && typeof window.clearTimeout === 'function') window.clearTimeout(timerId)
      }
      if (rafId && typeof window !== 'undefined' && typeof window.cancelAnimationFrame === 'function') {
        window.cancelAnimationFrame(rafId)
      }
      resizeObserver?.disconnect()
      attrObserver?.disconnect()
      if (typeof window !== 'undefined' && typeof window.removeEventListener === 'function') {
        window.removeEventListener('resize', syncRect)
        window.removeEventListener('scroll', syncRect, true)
        window.removeEventListener('focus', onHostActivated)
      }
      if (typeof document !== 'undefined' && typeof document.removeEventListener === 'function') {
        document.removeEventListener('visibilitychange', onHostActivated)
        document.removeEventListener('transitionend', syncRect, true)
        document.removeEventListener('animationend', syncRect, true)
      }
      setFrameVisible(false)
      if (entry.activeOwner === owner) {
        entry.activeOwner = null
        entry.wasVisible = false
        entry.wrapper.style.visibility = 'hidden'
        entry.wrapper.style.pointerEvents = 'none'
        entry.wrapper.style.zIndex = '20'
        syncOverlayRootZIndex()
      }
    }
  }, [editing, origin, dark, mode, isTiles, reloadTick])

  useEffect(() => {
    if (editing || !origin) return
    async function onMessage(event) {
      if (!isTiles && receivedWorkbenchReady(event, frameWindowRef.current, origin)) {
        shareBridge?.markReady()
        return
      }
      const mcpChanged = receivedMcpToolsChanged(event, frameWindowRef.current, origin)
      if (mcpChanged) {
        const result = typeof refreshMcpServer === 'function'
          ? await refreshMcpServer(mcpChanged.serverName)
          : { ok: false, reason: 'manager_unavailable' }
        notifyMcpToolsSynced(frameWindowRef.current, origin, result)
        return
      }
      const text = receivedPrompt(event, frameWindowRef.current, origin)
      if (!text) return
      let inserted = false
      try {
        inserted = Boolean(await appendPrompt?.(text))
      } catch {
        inserted = false
      }
      if (inserted) {
        setPrompt('')
        setNotice('')
        return
      }
      setPrompt(text)
      try {
        await window.navigator.clipboard.writeText(text)
        setNotice('当前会话无法直接写入草稿，已自动复制提示词，可切回对话粘贴。')
      } catch {
        setNotice('当前会话暂时无法接收提示词，请复制后粘贴。')
      }
    }
    window.addEventListener('message', onMessage)
    return () => window.removeEventListener('message', onMessage)
  }, [editing, origin, appendPrompt, refreshMcpServer])

  function updateAddress(event) {
    event.preventDefault()
    const url = workbenchUrl(address.trim())
    if (!url) {
      setNotice('请输入有效的 HTTP 或 HTTPS 门户地址。')
      return
    }
    setOrigin(url.origin)
    setAddress(url.origin)
    setEditing(false)
    setNotice('')
    setFrameState({ loaded: false, errored: false })
    try {
      window.localStorage.setItem(storageKey, url.origin)
    } catch {
      setNotice('浏览器未保留设置，本次仍可使用。')
    }
  }

  function retryFrame() {
    if (!origin) return
    if (!isTiles) shareBridge?.resetReady()
    const key = `${origin}|${mode || 'full'}|${dark ? 'dark' : 'light'}`
    const cached = frameCache.get(key)
    if (cached) {
      cached.wrapper.remove()
      frameCache.delete(key)
    }
    setNotice('')
    setFrameState({ loaded: false, errored: false })
    setReloadTick(tick => tick + 1)
  }

  async function copyPrompt() {
    try {
      await window.navigator.clipboard.writeText(prompt)
      setNotice('提示词已复制。')
    } catch {
      setNotice('无法自动复制，请选中提示词手动复制。')
    }
  }

  const showHeader = editing || frameState.errored

  return h('div', {
    className: 'rgone-wb-panel',
    'data-theme': dark ? 'dark' : 'light',
  },
  h('style', null, styles),
  showHeader && h('div', { className: 'rgone-wb-header' },
    h('strong', null, isTiles ? '业务磁贴' : title),
    h('div', { className: 'rgone-wb-actions' },
      frameState.errored && origin && !editing && h('button', {
        className: 'rgone-wb-button rgone-wb-primary', type: 'button', onClick: retryFrame,
      }, '重试'),
      origin && !editing && h('button', {
        className: 'rgone-wb-button', type: 'button',
        onClick() { setAddress(origin); setEditing(true); setPrompt(''); setNotice('') },
      }, '手动设置地址'))),
  h('div', { className: 'rgone-wb-body' },
    !origin && !editing && !resolveFailed && h('div', { className: 'rgone-wb-loading', role: 'status' },
      h('div', { className: 'rgone-wb-spinner', 'aria-hidden': 'true' }),
      h('span', null, isTiles ? '正在连接业务磁贴…' : '正在连接 RgOne 工作台…')),
    !origin && !editing && resolveFailed && h('div', { className: 'rgone-wb-loading', role: 'status' },
      h('span', null, isTiles ? '业务磁贴暂未连接成功，请重试。' : 'RgOne 工作台暂未连接成功，请重试。'),
      h('div', { className: 'rgone-wb-actions' },
        h('button', {
          className: 'rgone-wb-button rgone-wb-primary', type: 'button',
          onClick() { setResolveTick(tick => tick + 1) },
        }, '重试'),
        h('button', {
          className: 'rgone-wb-button', type: 'button',
          onClick() { setAddress(origin); setEditing(true); setNotice('') },
        }, '手动设置地址'))),
    editing && h('form', { className: 'rgone-wb-form', onSubmit: updateAddress },
      h('p', { className: 'rgone-wb-help' }, '输入你平时访问 RgOne 的门户地址。此地址会保存在当前客户端。'),
      h('label', null, '门户地址',
        h('input', {
          type: 'url', required: true, value: address, placeholder: 'https://rgone.example',
          onChange: event => setAddress(event.target.value),
        })),
      h('div', { className: 'rgone-wb-actions' },
        origin && h('button', {
          className: 'rgone-wb-button', type: 'button',
          onClick() { setAddress(origin); setEditing(false); setNotice('') },
        }, '取消'),
        h('button', { className: 'rgone-wb-button rgone-wb-primary', type: 'submit' }, '打开工作台'))),
    !editing && origin && h('div', { ref: mountRef, className: 'rgone-wb-frame-host' },
      !frameVisible && !frameState.errored && h('div', { className: 'rgone-wb-loading', role: 'status' },
        h('div', { className: 'rgone-wb-spinner', 'aria-hidden': 'true' }),
        h('span', null, isTiles ? '正在加载业务磁贴…' : '正在加载工作台…')))),
  notice && h('p', { className: 'rgone-wb-status', role: 'status' }, notice),
  prompt && h('div', { className: 'rgone-wb-copy' },
    h('textarea', { readOnly: true, value: prompt, rows: 3, 'aria-label': '提示词' }),
    h('div', { className: 'rgone-wb-copy-actions' },
      h('button', {
        className: 'rgone-wb-button', type: 'button',
        onClick() { setPrompt(''); setNotice('') },
      }, '收起'),
      h('button', { className: 'rgone-wb-button rgone-wb-primary', type: 'button', onClick: copyPrompt }, '复制提示词'))))
}

function insertPromptToSession(ctx, prompt, sessionId) {
  try {
    const sessions = ctx.get?.('sessions')
    const targetId = sessionId ?? sessions?.activeId ?? sessions?.active?.id ?? sessions?.current?.id ?? sessions?.activeSessionId
    const binding = typeof sessions?.binding === 'function' && targetId ? sessions.binding(targetId) : undefined
    const input = binding?.ctx?.get?.('conversation')?.input
    if (input && typeof input.requestDraftInitialization === 'function') {
      return input.requestDraftInitialization(binding, {
        prompt,
        whenDraftExists: 'append',
      }) === 'applied'
    }
  } catch {
    return false
  }
  return false
}

async function insertPromptToWorkspace(ctx, prompt) {
  try {
    const uiWorkspace = ctx.get?.('uiWorkspace')
    if (uiWorkspace && typeof uiWorkspace.startSession === 'function') {
      const result = await uiWorkspace.startSession(undefined, {
        prompt,
        whenDraftExists: 'append',
      })
      if (result !== false && result !== 'blocked' && result !== 'rejected') {
        return true
      }
    }
  } catch {
    // Fall through to active session draft fallback.
  }

  return insertPromptToSession(ctx, prompt)
}

function openTilesView(ctx) {
  const sidebarRight = ctx.get?.('sidebarRight')
  if (sidebarRight) {
    const opener = sidebarRight.openTab ?? sidebarRight.open ?? sidebarRight.show ?? sidebarRight.select
    if (typeof opener === 'function') {
      opener.call(sidebarRight, tilesTabId)
      return true
    }
  }
  const sidebarRightTabs = ctx.get?.('sidebarRightTabs')
  if (sidebarRightTabs) {
    const tabOpener = sidebarRightTabs.openTab ?? sidebarRightTabs.open ?? sidebarRightTabs.show ?? sidebarRightTabs.select
    if (typeof tabOpener === 'function') {
      tabOpener.call(sidebarRightTabs, tilesTabId)
      return true
    }
  }
  const uiWorkspace = ctx.get?.('uiWorkspace')
  const mainOpener = uiWorkspace?.openPanel ?? uiWorkspace?.selectPanel ?? ctx.get?.('sidebar')?.select ?? ctx.get?.('layout')?.openMain
  if (typeof mainOpener === 'function') {
    mainOpener.call(uiWorkspace ?? ctx.get?.('sidebar') ?? ctx.get?.('layout'), pluginId)
    return true
  }
  return false
}

function MainWorkbenchPanel(props) {
  return h(WorkbenchPanel, { ...props, mode: '' })
}

function TilesWorkbenchPanel(props) {
  return h(WorkbenchPanel, { ...props, mode: 'tiles' })
}

exports.inject = ['slots']
exports.apply = function apply(ctx, config) {
  const defaultOrigin = workbenchUrl(config?.portalUrl ?? '')?.origin ?? workbenchUrl(buildDefaultOrigin)?.origin ?? ''
  const resolvePortal = async () => portalFromMarket(ctx.get?.('remote.pluginMarket'))
  const appendWorkspacePrompt = prompt => insertPromptToWorkspace(ctx, prompt)
  const shareBridge = createShareBridge(ctx, pluginId)
  let pendingRestart = null
  const refreshMcpServer = async (serverName = 'rgone-hub') => {
    const mcpManager = ctx.get?.('remote.mcpManager')
    if (!mcpManager || typeof mcpManager.restart !== 'function') {
      return { ok: false, reason: 'manager_unavailable' }
    }
    if (pendingRestart) {
      return pendingRestart
    }
    pendingRestart = Promise.resolve()
      .then(() => mcpManager.restart(serverName))
      .then(() => ({ ok: true, serverName }))
      .catch(err => ({ ok: false, reason: 'restart_failed', message: err?.message || String(err) }))
      .finally(() => { pendingRestart = null })
    return pendingRestart
  }

  ctx.slots.inject(sidebarSlot, () => ctx.slots.register({
    name: sidebarSlot,
    id: pluginId,
    order: 20,
    label: 'One工作台',
  }, WorkbenchSidebarIcon))

  ctx.slots.inject(mainSlot, () => ctx.slots.register({
    name: mainSlot,
    key: pluginId,
    inject: () => ({ resolvePortal, appendPrompt: appendWorkspacePrompt, refreshMcpServer, defaultOrigin, mode: '', shareBridge }),
  }, MainWorkbenchPanel))

  ctx.slots.inject(rightSidebarTabSlot, () => ctx.slots.register({
    name: rightSidebarTabSlot,
    key: tilesTabId,
    inject: sessionId => ({
      resolvePortal,
      appendPrompt: prompt => insertPromptToSession(ctx, prompt, sessionId),
      defaultOrigin,
      mode: 'tiles',
    }),
  }, TilesWorkbenchPanel))

  const registerRightTab = tabs => tabs?.register?.({
    id: tilesTabId,
    kind: tilesTabId,
    title: () => '业务磁贴',
  })
  if (typeof ctx.inject === 'function') {
    ctx.inject(['sidebarRightTabs'], subCtx => {
      if (typeof subCtx.effect === 'function') {
        subCtx.effect(() => registerRightTab(subCtx.sidebarRightTabs))
      } else {
        registerRightTab(subCtx.sidebarRightTabs)
      }
    })
  } else {
    registerRightTab(ctx.get?.('sidebarRightTabs'))
  }

  ctx.slots.inject(inputLeftSlot, () => ctx.slots.register({
    name: inputLeftSlot,
    id: tilesTabId,
    label: '磁贴',
    inject: () => ({
      onOpenTiles: () => openTilesView(ctx),
    }),
  }, TilesTriggerButton))

  ctx.slots.inject(assistantActionsSlot, () => ctx.slots.register({
    name: assistantActionsSlot,
    id: 'rgone-share-result',
    order: 90,
    label: '分享成果',
    inject: () => ({
      onShareDraft: draft => shareBridge.queueDraft(draft),
    }),
  }, ShareActionButton))
}
