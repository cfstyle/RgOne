const { createElement: h, useEffect, useRef, useState } = require('react')
const { portalFromMarket, receivedPrompt, workbenchUrl } = require('./protocol.cjs')

const slot = 'conversation.input.left'
const storageKey = 'rgone-workbench.portal'
const title = 'RgOne 个人工作台'
const styles = `
.rgone-wb-trigger,
.rgone-wb-dialog button,
.rgone-wb-dialog input,
.rgone-wb-dialog textarea { font: inherit; box-sizing: border-box; }
.rgone-wb-trigger {
  appearance: none; border: 0; border-radius: 999px; padding: 5px 11px;
  color: inherit; background: transparent; cursor: pointer; font-size: 13px;
}
.rgone-wb-trigger:hover { background: color-mix(in srgb, currentColor 9%, transparent); }
.rgone-wb-dialog[open] {
  --wb-border: color-mix(in srgb, CanvasText 16%, Canvas);
  --wb-muted: color-mix(in srgb, CanvasText 68%, Canvas);
  --wb-action: light-dark(#233d7b, #cedbff);
  --wb-action-text: light-dark(#fff, #172746);
  position: fixed; inset: 0; margin: auto; box-sizing: border-box;
  width: min(1080px, calc(100vw - 32px)); height: fit-content;
  max-width: none; max-height: calc(100dvh - 32px); padding: 0; overflow: auto;
  color-scheme: light; color: CanvasText; background: Canvas;
  border: 1px solid var(--wb-border); border-radius: 20px;
  box-shadow: 0 20px 64px rgba(0, 0, 0, .24); line-height: 1.45;
}
.rgone-wb-dialog[data-theme="dark"] { color-scheme: dark; }
.rgone-wb-dialog[data-setup="true"] { width: min(480px, calc(100vw - 32px)); }
.rgone-wb-dialog::backdrop { background: rgba(12, 18, 29, .4); }
.rgone-wb-header {
  display: flex; align-items: center; justify-content: space-between;
  flex-wrap: wrap; gap: 10px; padding: 14px 20px; border-bottom: 1px solid var(--wb-border);
}
.rgone-wb-header strong { font-size: 16px; font-weight: 650; }
.rgone-wb-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
.rgone-wb-dialog .rgone-wb-button {
  appearance: none; border: 1px solid var(--wb-border); border-radius: 10px;
  padding: 7px 12px; color: inherit; background: Canvas; cursor: pointer; font-size: 13px;
}
.rgone-wb-dialog .rgone-wb-button:hover { filter: brightness(.94); }
.rgone-wb-dialog .rgone-wb-primary {
  color: var(--wb-action-text); border-color: transparent; background: var(--wb-action);
}
.rgone-wb-form { display: grid; gap: 16px; padding: 20px; }
.rgone-wb-form label { display: grid; gap: 6px; font-size: 13px; font-weight: 600; }
.rgone-wb-dialog input,
.rgone-wb-dialog textarea {
  display: block; width: 100%; min-width: 0; padding: 9px 11px;
  border: 1px solid var(--wb-border); border-radius: 10px;
  background: Canvas; color: CanvasText; font-weight: 400;
}
.rgone-wb-help, .rgone-wb-status { color: var(--wb-muted); font-size: 13px; }
.rgone-wb-help { margin: 0; }
.rgone-wb-status { margin: 0; padding: 0 20px 14px; }
.rgone-wb-connecting { padding: 20px; }
.rgone-wb-frame { display: block; width: 100%; height: min(72dvh, 760px); border: 0; }
.rgone-wb-copy { display: grid; gap: 8px; padding: 0 20px 14px; }
`

function savedOrigin() {
  try {
    return workbenchUrl(window.localStorage.getItem(storageKey) ?? '')?.origin ?? ''
  } catch {
    return ''
  }
}

function WorkbenchControl({ appendPrompt, resolvePortal }) {
  const dialog = useRef(null)
  const frame = useRef(null)
  const [open, setOpen] = useState(false)
  const [origin, setOrigin] = useState(savedOrigin)
  const [editing, setEditing] = useState(false)
  const [address, setAddress] = useState(origin)
  const [notice, setNotice] = useState('')
  const [prompt, setPrompt] = useState('')
  const dark = document.documentElement.hasAttribute('data-ds-dark-theme') ||
    document.body.hasAttribute('data-ds-dark-theme')
  const embeddedUrl = origin && workbenchUrl(origin, dark)

  useEffect(() => {
    if (!open || origin || editing) return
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
  }, [open, origin, editing, resolvePortal])

  useEffect(() => {
    if (!open || editing || !origin) return
    function onMessage(event) {
      const text = receivedPrompt(event, frame.current?.contentWindow, origin)
      if (!text) return
      if (appendPrompt?.(text)) {
        setPrompt('')
        dialog.current?.close()
      } else {
        setPrompt(text)
        setNotice('当前会话暂时无法接收提示词，可复制后粘贴。')
      }
    }
    window.addEventListener('message', onMessage)
    return () => window.removeEventListener('message', onMessage)
  }, [open, editing, origin, appendPrompt])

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

  function close() {
    setOpen(false)
    setEditing(false)
    setAddress(origin)
    setNotice('')
    setPrompt('')
  }

  return h('div', null,
    h('style', null, styles),
    h('button', {
      className: 'rgone-wb-trigger', type: 'button', title, 'aria-haspopup': 'dialog',
      onClick() {
        dialog.current?.showModal()
        setOpen(true)
      },
    }, '工作台'),
    h('dialog', {
      ref: dialog, className: 'rgone-wb-dialog', onClose: close, 'aria-label': title,
      'data-setup': !origin || editing, 'data-theme': dark ? 'dark' : 'light',
    },
      h('div', { className: 'rgone-wb-header' },
        h('strong', null, title),
        h('div', { className: 'rgone-wb-actions' },
          origin && !editing && h('button', {
            className: 'rgone-wb-button', type: 'button',
            onClick() { setEditing(true); setPrompt(''); setNotice('') },
          }, '更改地址'),
          h('button', {
            className: 'rgone-wb-button', type: 'button', onClick: () => dialog.current?.close(),
          }, '关闭'))),
      open && !origin && !editing && h('p', { className: 'rgone-wb-status rgone-wb-connecting', role: 'status' },
        '正在连接 RgOne 工作台…'),
      open && editing && h('form', { className: 'rgone-wb-form', onSubmit: updateAddress },
        h('p', { className: 'rgone-wb-help' }, '输入你平时访问 RgOne 的门户地址。此地址会保存在当前客户端。'),
        h('label', null, '门户地址',
          h('input', {
            type: 'url', required: true, value: address, placeholder: 'https://rgone.example',
            onChange: event => setAddress(event.target.value),
          })),
        h('div', { className: 'rgone-wb-actions' },
          h('button', { className: 'rgone-wb-button rgone-wb-primary', type: 'submit' }, '打开工作台'))),
      open && !editing && embeddedUrl && h('iframe', {
        ref: frame, src: embeddedUrl.href, title,
        sandbox: 'allow-same-origin allow-scripts allow-forms allow-popups allow-popups-to-escape-sandbox',
        className: 'rgone-wb-frame',
      }),
      notice && h('p', { className: 'rgone-wb-status', role: 'status' }, notice),
      prompt && h('div', { className: 'rgone-wb-copy' },
        h('textarea', { readOnly: true, value: prompt, 'aria-label': '提示词' }),
        h('button', { className: 'rgone-wb-button', type: 'button', onClick: copyPrompt }, '复制提示词'))))
}

exports.inject = ['slots', 'sessions', 'remote.pluginMarket']
exports.apply = function apply(ctx) {
  const resolvePortal = async () => portalFromMarket(ctx.get('remote.pluginMarket'))
  ctx.slots.inject(slot, () => ctx.slots.register({
    name: slot, id: 'rgone-workbench', label: title,
    inject: sessionId => ({
      resolvePortal,
      appendPrompt(prompt) {
        try {
          const binding = ctx.sessions.binding(sessionId)
          const input = binding?.ctx.get('conversation')?.input
          return input?.requestDraftInitialization(binding, {
            prompt, whenDraftExists: 'append',
          }) === 'applied'
        } catch {
          return false
        }
      },
    }),
  }, WorkbenchControl))
}
