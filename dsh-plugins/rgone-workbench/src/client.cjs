const { createElement: h, useEffect, useRef, useState } = require('react')
const { portalFromMarket, receivedPrompt, workbenchUrl } = require('./protocol.cjs')

const sidebarSlot = 'sidebar.panellist'
const mainSlot = 'main'
const pluginId = 'rgone-workbench'
const storageKey = 'rgone-workbench.portal'
const title = 'RgOne 个人工作台'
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
  display: flex; flex-direction: column; flex: 1 1 0; min-height: 0; overflow: auto;
}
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
.rgone-wb-connecting { border-top: 0; padding: 24px 16px; }
.rgone-wb-frame { display: block; flex: 1 1 0; width: 100%; height: 100%; min-height: 0; border: 0; }
.rgone-wb-copy {
  display: grid; gap: 8px; padding: 12px 16px; border-top: 1px solid var(--wb-border);
  background: var(--wb-surface); flex-shrink: 0;
}
.rgone-wb-copy-actions { display: flex; justify-content: flex-end; gap: 8px; }
`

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

function WorkbenchSidebarIcon() {
  return h('svg', {
    width: 18,
    height: 18,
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

function WorkbenchPanel({ appendPrompt, resolvePortal }) {
  const frame = useRef(null)
  const [origin, setOrigin] = useState(savedOrigin)
  const [editing, setEditing] = useState(false)
  const [address, setAddress] = useState(origin)
  const [notice, setNotice] = useState('')
  const [prompt, setPrompt] = useState('')
  const [dark, setDark] = useState(isDarkTheme)
  const embeddedUrl = origin && workbenchUrl(origin, dark)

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
    const timer = window.setTimeout(() => setEditing(true), 4000)
    resolvePortal().then(found => {
      if (cancelled) return
      if (found) {
        setOrigin(found)
        setAddress(found)
      } else {
        setEditing(true)
      }
    }, () => {
      if (!cancelled) setEditing(true)
    })
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [origin, editing, resolvePortal])

  useEffect(() => {
    if (editing || !origin) return
    async function onMessage(event) {
      const text = receivedPrompt(event, frame.current?.contentWindow, origin)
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
  }, [editing, origin, appendPrompt])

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
    try {
      window.localStorage.setItem(storageKey, url.origin)
    } catch {
      setNotice('浏览器未保留设置，本次仍可使用。')
    }
  }

  async function copyPrompt() {
    try {
      await window.navigator.clipboard.writeText(prompt)
      setNotice('提示词已复制。')
    } catch {
      setNotice('无法自动复制，请选中提示词手动复制。')
    }
  }

  return h('div', {
    className: 'rgone-wb-panel',
    'data-theme': dark ? 'dark' : 'light',
  },
  h('style', null, styles),
  h('div', { className: 'rgone-wb-header' },
    h('strong', null, title),
    h('div', { className: 'rgone-wb-actions' },
      origin && !editing && h('button', {
        className: 'rgone-wb-button', type: 'button',
        onClick() { setAddress(origin); setEditing(true); setPrompt(''); setNotice('') },
      }, '更改地址'))),
  h('div', { className: 'rgone-wb-body' },
    !origin && !editing && h('p', { className: 'rgone-wb-status rgone-wb-connecting', role: 'status' },
      '正在连接 RgOne 工作台…'),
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
    !editing && embeddedUrl && h('iframe', {
      ref: frame, src: embeddedUrl.href, title,
      sandbox: 'allow-same-origin allow-scripts allow-forms allow-popups allow-popups-to-escape-sandbox',
      className: 'rgone-wb-frame',
    })),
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

  try {
    const sessions = ctx.get?.('sessions')
    const activeId = sessions?.activeId ?? sessions?.active?.id ?? sessions?.current?.id ?? sessions?.activeSessionId
    const binding = typeof sessions?.binding === 'function' && activeId ? sessions.binding(activeId) : undefined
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

exports.inject = ['slots']
exports.apply = function apply(ctx) {
  const resolvePortal = async () => portalFromMarket(ctx.get?.('remote.pluginMarket'))
  const appendPrompt = prompt => insertPromptToWorkspace(ctx, prompt)

  ctx.slots.inject(sidebarSlot, () => ctx.slots.register({
    name: sidebarSlot,
    id: pluginId,
    order: 20,
    label: '工作台',
  }, WorkbenchSidebarIcon))

  ctx.slots.inject(mainSlot, () => ctx.slots.register({
    name: mainSlot,
    key: pluginId,
    inject: () => ({ resolvePortal, appendPrompt }),
  }, WorkbenchPanel))
}
