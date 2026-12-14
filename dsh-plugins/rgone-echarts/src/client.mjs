import { createElement as h, useEffect, useMemo, useRef, useState } from 'react'
import { attachChart } from './chart.mjs'
import { parseJsonFenceChart, parseMarkdownChart, parseToolArtifact, toolText } from './protocol.mjs'

const toolSlot = 'tool.call.toolview'
const fenceSlot = 'conversation.chat.markdown.fence'
const service = 'echarts-viz'
const tools = ['build_echarts_chart', 'build_histogram']
const toolNames = tools.flatMap(name => {
  const mounted = [`${service}_${name}`, `${service}__${name}`]
  return [name, `mcp__${service}__${name}`, ...mounted.flatMap(wire => [
    wire,
    `rgone-hub__${wire}`,
    `mcp__rgone-hub__${wire}`,
    `ai-capability-hub__${wire}`,
    `mcp__ai-capability-hub__${wire}`,
  ])]
})

const style = `
.rgone-chart-card{width:100%;min-width:0;box-sizing:border-box;padding:12px;border:1px solid var(--dsw-alias-border-l1,GrayText);border-radius:var(--dsw-radius-lg,12px);background:var(--dsw-alias-bg-base,Canvas);color:var(--dsw-alias-label-primary,CanvasText);font:inherit}
.rgone-chart-toolbar,.rgone-chart-heading,.rgone-chart-actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.rgone-chart-toolbar{justify-content:space-between}
.rgone-chart-heading{min-width:0;overflow-wrap:anywhere}
.rgone-chart-badge{padding:2px 8px;border-radius:999px;background:var(--dsw-alias-markdown-code-block,ButtonFace);white-space:nowrap}
.rgone-chart-actions button{min-height:44px;border:1px solid var(--dsw-alias-border-l1,GrayText);border-radius:8px;padding:0 10px;background:var(--dsw-alias-markdown-code-block,ButtonFace);color:inherit;font:inherit;cursor:pointer}
.rgone-chart-actions button:focus-visible,.rgone-chart-card summary:focus-visible{outline:2px solid var(--dsw-alias-link,Highlight);outline-offset:2px}
.rgone-chart-canvas{width:100%;min-width:0;min-height:360px;height:clamp(360px,44vh,480px);margin-top:8px}
.rgone-chart-canvas--tall{min-height:460px;height:clamp(460px,56vh,620px)}
.rgone-chart-wrap{display:block;width:100%;min-width:0}
.rgone-chart-backdrop{position:fixed;inset:0;z-index:9998;background:rgba(0,0,0,.55)}
.rgone-chart-card--fullscreen{position:fixed;inset:24px;z-index:9999;width:auto;display:flex;flex-direction:column;overflow:auto;box-shadow:0 20px 60px rgba(0,0,0,.35)}
.rgone-chart-card--fullscreen .rgone-chart-canvas,.rgone-chart-card--fullscreen .rgone-chart-canvas--tall{flex:1 1 auto;min-height:360px;height:calc(100vh - 140px)}
.rgone-chart-error{margin-top:8px;padding:10px 12px;border-radius:8px;border:1px solid var(--dsw-alias-border-l1,GrayText);background:var(--dsw-alias-markdown-code-block,ButtonFace)}
.rgone-chart-card pre,.rgone-chart-fallback{white-space:pre-wrap;overflow-wrap:anywhere;max-height:460px;overflow:auto}
.rgone-chart-card details{margin-top:8px}
.rgone-chart-card summary{cursor:pointer;min-height:26px}
.rgone-chart-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:8px;word-break:break-word}
.rgone-chart-stats dt{color:var(--dsw-alias-label-secondary,GrayText)}
.rgone-chart-stats dd{margin:0;font-variant-numeric:tabular-nums}
.rgone-chart-card [role=status]:empty{display:none}
`
const statLabels = {
  rows: '数据行数', points: '数据点', sample_size: '样本量', bins_count: '分箱数',
  mean: '均值', median: '中位数', stdev: '标准差', min: '最小值', max: '最大值',
  total: '合计', p25: 'P25', p75: 'P75', p95: 'P95',
}

function Summary({ summary }) {
  const { stats, ...fields } = summary ?? {}
  const entries = Object.entries({ ...fields, ...stats }).flatMap(([key, value]) => {
    if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
      return [[key, String(value)]]
    }
    if (Array.isArray(value) && value.every(item => typeof item === 'string')) return [[key, value.join('、')]]
    return []
  })
  if (!entries.length) return null
  return h('details', null, h('summary', null, '统计摘要'), h('dl', { className: 'rgone-chart-stats' },
    entries.map(([key, value]) => h('div', { key },
      h('dt', null, Object.hasOwn(statLabels, key) ? statLabels[key] : key), h('dd', null, value)))))
}

const tallSeriesTypes = new Set(['graph', 'tree', 'sankey', 'treemap', 'sunburst'])

function isTallChart(option) {
  return Array.isArray(option?.series) && option.series.some(item => tallSeriesTypes.has(item?.type))
}

function ChartCard({ artifact }) {
  const [viewJson, setViewJson] = useState(false)
  const [fullscreen, setFullscreen] = useState(false)
  const [renderError, setRenderError] = useState('')
  const [notice, setNotice] = useState('')
  const host = useRef(null)
  const runtime = useRef(null)
  const json = useMemo(() => JSON.stringify(artifact.option, null, 2), [artifact])
  useEffect(() => {
    if (viewJson || renderError || !host.current) return undefined
    const control = attachChart(host.current, artifact.option, (errMsg) => {
      setRenderError(errMsg || '图表初始化失败')
      setNotice('图表渲染异常，已展示原始 JSON 配置供排查。')
    })
    runtime.current = control
    return () => {
      runtime.current = null
      control.dispose()
    }
  }, [artifact, viewJson, renderError])

  useEffect(() => {
    if (!fullscreen) return undefined
    const onKeyDown = (event) => {
      if (event.key === 'Escape') setFullscreen(false)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [fullscreen])

  useEffect(() => {
    if (viewJson || renderError) return undefined
    runtime.current?.resize()
    const raf = typeof requestAnimationFrame === 'function'
      ? requestAnimationFrame(() => runtime.current?.resize())
      : 0
    const timer = setTimeout(() => runtime.current?.resize(), 120)
    return () => {
      if (raf && typeof cancelAnimationFrame === 'function') cancelAnimationFrame(raf)
      clearTimeout(timer)
    }
  }, [fullscreen, viewJson, renderError])

  function exportPng() {
    try {
      const url = runtime.current?.png()
      if (!url) throw new Error('Chart is not ready')
      const link = document.createElement('a')
      link.download = `${artifact.title.replace(/[<>:"/\\|?*]/g, '_').slice(0, 96) || 'echarts'}.png`
      link.href = url
      link.click()
    } catch {
      setNotice('当前图表尚不能导出 PNG。')
    }
  }

  async function copyJson() {
    try {
      await navigator.clipboard.writeText(json)
      setNotice('已复制配置。')
    } catch {
      setViewJson(true)
      setNotice('剪贴板不可用，可从下方选择并复制配置。')
    }
  }

  const canvasClass = isTallChart(artifact.option)
    ? 'rgone-chart-canvas rgone-chart-canvas--tall'
    : 'rgone-chart-canvas'

  const rawTitle = artifact.option?.title
  const firstTitle = Array.isArray(rawTitle) ? rawTitle[0] : rawTitle
  const hasEmbeddedTitle = Boolean(
    firstTitle
    && typeof firstTitle === 'object'
    && typeof firstTitle.text === 'string'
    && firstTitle.text.trim(),
  )
  const showHeadingTitle = !hasEmbeddedTitle || viewJson || Boolean(renderError)

  const action = (text, onClick, props = {}) => h('button', { type: 'button', onClick, ...props }, text)
  const card = h('section', {
    className: fullscreen ? 'rgone-chart-card rgone-chart-card--fullscreen' : 'rgone-chart-card',
    'aria-label': artifact.title,
  },
    h('style', null, style),
    h('div', { className: 'rgone-chart-toolbar' },
      h('div', { className: 'rgone-chart-heading' },
        showHeadingTitle && h('strong', null, artifact.title),
        artifact.label && h('span', { className: 'rgone-chart-badge' }, artifact.label)),
      h('div', { className: 'rgone-chart-actions' },
        !viewJson && !renderError && action('重置视图', () => runtime.current?.reset()),
        !viewJson && !renderError && action(fullscreen ? '退出全屏' : '全屏', () => setFullscreen(!fullscreen), { 'aria-pressed': fullscreen }),
        !viewJson && !renderError && action('导出 PNG', exportPng),
        action(viewJson ? '返回图表' : '查看 JSON', () => {
          setRenderError('')
          setViewJson(!viewJson)
        }, { 'aria-pressed': viewJson }),
        action('复制配置', copyJson))),
    h('p', { role: 'status' }, notice),
    renderError
      ? h('div', { className: 'rgone-chart-error', role: 'alert' },
          h('p', null, `图表渲染失败：${renderError}`),
          h('details', { open: true },
            h('summary', null, '查看原始 JSON 配置'),
            h('pre', null, h('code', null, json))))
      : viewJson
        ? h('pre', null, h('code', null, json))
        : h('div', { className: canvasClass, ref: host, role: 'img', 'aria-label': artifact.title }),
    h(Summary, { summary: artifact.summary }))
  return h('div', {
    className: fullscreen ? 'rgone-chart-backdrop' : 'rgone-chart-wrap',
    onClick: fullscreen ? (e) => { if (e.target === e.currentTarget) setFullscreen(false) } : undefined,
  }, card)
}

function ToolChart({ phase, block }) {
  const artifact = useMemo(() => parseToolArtifact(block), [block])
  if (artifact) return h(ChartCard, { artifact })
  if (phase && phase !== 'result') return h('p', { role: 'status' }, '等待图表工具结果…')
  return h('pre', { style: { whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' } }, toolText(block) || '暂无有效图表数据。')
}

function MarkdownChart({ code, streaming, children }) {
  const artifact = useMemo(() => parseMarkdownChart(code, streaming), [code, streaming])
  // DSH provides a plain code block, including during streaming.
  return artifact ? h(ChartCard, { artifact }) : children ?? h('pre', null, code)
}

function JsonMarkdownChart({ code, streaming, children }) {
  const artifact = useMemo(() => parseJsonFenceChart(code, streaming), [code, streaming])
  return artifact ? h(ChartCard, { artifact }) : children ?? h('pre', null, code)
}

export const inject = ['slots']

export function apply(ctx) {
  ctx.slots.inject(toolSlot, function* () {
    for (const key of toolNames) yield ctx.slots.register({ name: toolSlot, key }, ToolChart)
  })
  ctx.slots.inject(fenceSlot, function* () {
    yield ctx.slots.register({
      name: fenceSlot, key: 'echarts', id: '@rgone/echarts-renderer/fence',
    }, MarkdownChart)
    yield ctx.slots.register({
      name: fenceSlot, key: 'json', id: '@rgone/echarts-renderer/fence-json',
    }, JsonMarkdownChart)
  })
}
