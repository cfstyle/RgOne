import {
  BarChart, FunnelChart, GaugeChart, GraphChart, HeatmapChart,
  LineChart, PieChart, RadarChart, SankeyChart, ScatterChart,
  SunburstChart, TreeChart, TreemapChart,
} from 'echarts/charts'
import {
  DataZoomComponent, DatasetComponent, GridComponent, LegendComponent, RadarComponent,
  TitleComponent, ToolboxComponent, TooltipComponent, VisualMapComponent,
} from 'echarts/components'
import { init, use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { displayOption } from './protocol.mjs'

use([
  BarChart, FunnelChart, GaugeChart, GraphChart, HeatmapChart,
  LineChart, PieChart, RadarChart, SankeyChart, ScatterChart,
  SunburstChart, TreeChart, TreemapChart,
  DataZoomComponent, DatasetComponent, GridComponent, LegendComponent, RadarComponent,
  TitleComponent, ToolboxComponent, TooltipComponent, VisualMapComponent,
  CanvasRenderer,
])

function palette(host, media) {
  const root = document.documentElement
  const dark = root.hasAttribute('data-ds-theme-source')
    ? document.body.hasAttribute('data-ds-dark-theme')
    : document.body.hasAttribute('data-ds-dark-theme') || media.matches
  const tokens = getComputedStyle(host)
  const read = (name, fallback) => tokens.getPropertyValue(name).trim() || fallback
  return {
    foreground: read('--dsw-alias-label-primary', dark ? '#f0f1f4' : '#24262b'),
    grid: read('--dsw-alias-border-l1', dark ? '#565963' : '#d7d9e0'),
    background: read('--dsw-alias-bg-base', dark ? '#1c1e23' : '#ffffff'),
  }
}

export function attachChart(host, option, onError) {
  let chart
  let disposed = false
  let rafId = 0
  const media = window.matchMedia('(prefers-color-scheme: dark)')
  const repaint = () => {
    if (disposed) return
    if (!host.clientWidth || !host.clientHeight) return
    try {
      chart ??= init(host, undefined, { renderer: 'canvas' })
      chart.setOption(displayOption(option, palette(host, media)), true)
      chart.resize()
    } catch (err) {
      chart?.dispose()
      chart = undefined
      onError?.(err instanceof Error ? err.message : 'ECharts 渲染失败')
    }
  }
  const resize = () => {
    if (disposed) return
    if (!host.clientWidth || !host.clientHeight) return
    if (chart) chart.resize()
    else repaint()
  }
  const sizeObserver = typeof ResizeObserver === 'function' ? new ResizeObserver(resize) : undefined
  sizeObserver?.observe(host)
  if (!sizeObserver) window.addEventListener('resize', resize)
  const themeObserver = new MutationObserver(repaint)
  themeObserver.observe(document.body, { attributes: true, attributeFilter: ['data-ds-dark-theme'] })
  themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['data-ds-theme-source'] })
  media.addEventListener('change', repaint)
  repaint()
  if (!chart && typeof requestAnimationFrame === 'function') {
    rafId = requestAnimationFrame(() => repaint())
  }

  return {
    png() {
      return chart?.getDataURL({ type: 'png', pixelRatio: 2, backgroundColor: palette(host, media).background })
    },
    reset() {
      repaint()
    },
    resize() {
      resize()
    },
    dispose() {
      disposed = true
      if (rafId && typeof cancelAnimationFrame === 'function') cancelAnimationFrame(rafId)
      sizeObserver?.disconnect()
      themeObserver.disconnect()
      if (!sizeObserver) window.removeEventListener('resize', resize)
      media.removeEventListener('change', repaint)
      chart?.dispose()
      chart = undefined
    },
  }
}
