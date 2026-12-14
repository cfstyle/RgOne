const { createElement: h } = require('react')
const { sendShareDraft } = require('./protocol.cjs')
const { collectTurnFromProps } = require('./shareCollector.cjs')

const actionStyles = `
.rgone-share-action-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  appearance: none;
  border: 0;
  border-radius: 8px;
  padding: 4px 8px;
  background: transparent;
  color: inherit;
  font: inherit;
  font-size: 12px;
  cursor: pointer;
}
.rgone-share-action-btn:hover {
  background: color-mix(in srgb, currentColor 9%, transparent);
}
`

function ShareIcon({ size = 14 } = {}) {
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
  h('circle', { cx: 13.5, cy: 4.5, r: 2 }),
  h('circle', { cx: 4.5, cy: 9, r: 2 }),
  h('circle', { cx: 13.5, cy: 13.5, r: 2 }),
  h('line', { x1: 6.3, y1: 8.1, x2: 11.7, y2: 5.4 }),
  h('line', { x1: 6.3, y1: 9.9, x2: 11.7, y2: 12.6 }))
}

function ShareActionButton(props) {
  const handleClick = () => {
    const draft = collectTurnFromProps(props)
    props.onShareDraft?.(draft)
  }

  return h('span', null,
    h('style', null, actionStyles),
    h('button', {
      type: 'button',
      className: 'rgone-share-action-btn',
      title: '分享成果',
      'aria-label': '分享成果',
      onClick: handleClick,
    },
    ShareIcon({ size: 14 }),
    h('span', null, '分享成果')))
}

function openMainWorkbench(ctx, pluginId = 'rgone-workbench') {
  const uiWorkspace = ctx.get?.('uiWorkspace')
  const mainOpener = uiWorkspace?.openPanel ?? uiWorkspace?.selectPanel ?? ctx.get?.('sidebar')?.select ?? ctx.get?.('layout')?.openMain
  if (typeof mainOpener === 'function') {
    mainOpener.call(uiWorkspace ?? ctx.get?.('sidebar') ?? ctx.get?.('layout'), pluginId)
    return true
  }
  return false
}

function createShareBridge(ctx, pluginId = 'rgone-workbench') {
  let pendingDraft = null
  let frameWin = null
  let targetOrigin = ''
  let frameReady = false
  let fallbackTimer = null

  function clearFallback() {
    if (fallbackTimer && typeof clearTimeout === 'function') {
      clearTimeout(fallbackTimer)
      fallbackTimer = null
    }
  }

  function flushIfReady() {
    if (!pendingDraft || !frameWin || !targetOrigin || !frameReady) return false
    const ok = sendShareDraft(frameWin, targetOrigin, pendingDraft)
    if (ok) {
      pendingDraft = null
      clearFallback()
    }
    return ok
  }

  return {
    queueDraft(draft) {
      pendingDraft = draft
      openMainWorkbench(ctx, pluginId)
      flushIfReady()
    },
    bindFrame(nextFrameWin, nextOrigin, isLoaded = false) {
      frameWin = nextFrameWin || null
      targetOrigin = nextOrigin || ''
      if (isLoaded && pendingDraft && !frameReady && typeof setTimeout === 'function') {
        clearFallback()
        fallbackTimer = setTimeout(() => {
          frameReady = true
          flushIfReady()
        }, 250)
      }
      flushIfReady()
    },
    markReady() {
      frameReady = true
      clearFallback()
      return flushIfReady()
    },
    resetReady() {
      frameReady = false
      clearFallback()
    },
    getPending() {
      return pendingDraft
    },
  }
}

module.exports = {
  ShareActionButton,
  openMainWorkbench,
  createShareBridge,
}
