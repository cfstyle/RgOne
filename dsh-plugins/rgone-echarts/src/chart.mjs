import { BarChart, LineChart, PieChart, RadarChart, ScatterChart } from 'echarts/charts'
import {
  DataZoomComponent, DatasetComponent, GridComponent, LegendComponent, RadarComponent,
  TitleComponent, ToolboxComponent, TooltipComponent,
} from 'echarts/components'
import { init, use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'

use([
  BarChart, LineChart, PieChart, RadarChart, ScatterChart, DataZoomComponent, DatasetComponent,
  GridComponent, LegendComponent, RadarComponent, TitleComponent, ToolboxComponent, TooltipComponent,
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

function component(value, style) {
  return Array.isArray(value) ? value.map(item => style(item ?? {})) : style(value ?? {})
}

function displayOption(option, colors) {
  const styleText = value => ({
    ...value,
    textStyle: { ...value.textStyle, color: colors.foreground },
  })
  const axis = value => ({
    ...value,
    nameTextStyle: { ...value.nameTextStyle, color: colors.foreground },
    axisLabel: { ...value.axisLabel, color: colors.foreground },
    axisLine: { ...value.axisLine, lineStyle: { ...value.axisLine?.lineStyle, color: colors.grid } },
    splitLine: { ...value.splitLine, lineStyle: { ...value.splitLine?.lineStyle, color: colors.grid } },
  })
  const rendered = {
    ...styleText(option),
    backgroundColor: colors.background,
    tooltip: component(option.tooltip, item => ({
      ...styleText(item),
      // Canvas rich text keeps MCP output out of an HTML tooltip.
      renderMode: 'richText',
      confine: true,
      backgroundColor: colors.background,
      borderColor: colors.grid,
      ...(typeof item.formatter === 'string' ? { formatter: item.formatter.replace(/<br\s*\/?>/gi, '\n') } : {}),
    })),
  }
  for (const key of ['xAxis', 'yAxis', 'radiusAxis', 'angleAxis', 'radar']) {
    if (option[key]) rendered[key] = component(option[key], axis)
  }
  if (option.title) {
    rendered.title = component(option.title, item => ({
      ...styleText(item),
      subtextStyle: { ...item.subtextStyle, color: colors.foreground },
    }))
  }
  if (option.legend) rendered.legend = component(option.legend, styleText)
  return rendered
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
