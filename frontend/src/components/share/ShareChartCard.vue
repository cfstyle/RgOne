<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'
import { Download, Maximize2, Minimize2 } from 'lucide-vue-next'
import type { ShareChartItem } from '@/api/shares'
import { sanitizeShareChartOption } from '@/utils/sanitizeChartOption'

const props = withDefaults(
  defineProps<{
    chart: ShareChartItem
    compact?: boolean
  }>(),
  { compact: false }
)

const hostRef = ref<HTMLElement | null>(null)
const fullscreen = ref(false)
const isNarrow = ref(false)
const renderError = ref('')
let instance: echarts.ECharts | null = null
let resizeObserver: ResizeObserver | null = null

const statLabels: Record<string, string> = {
  rows: '数据行数',
  points: '数据点',
  sample_size: '样本量',
  bins_count: '分箱数',
  mean: '均值',
  median: '中位数',
  stdev: '标准差',
  min: '最小值',
  max: '最大值',
  total: '合计',
}

const summaryEntries = computed(() => {
  const s = props.chart.summary
  if (!s || typeof s !== 'object') return []
  const nested = typeof s.stats === 'object' && s.stats !== null ? (s.stats as Record<string, unknown>) : {}
  const merged = { ...s, ...nested }
  delete merged.stats
  return Object.entries(merged).flatMap(([key, val]) => {
    if (typeof val === 'string' || typeof val === 'number' || typeof val === 'boolean') {
      return [[statLabels[key] || key, String(val)] as const]
    }
    return []
  })
})

const safeOption = computed(() => sanitizeShareChartOption(props.chart.option))

const hasEmbeddedTitle = computed(() => {
  const rawTitle = safeOption.value?.title
  const first = Array.isArray(rawTitle) ? rawTitle[0] : rawTitle
  return Boolean(
    first
    && typeof first === 'object'
    && typeof (first as Record<string, unknown>).text === 'string'
    && String((first as Record<string, unknown>).text).trim()
  )
})

function isPlainRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function adaptOptionForViewport(baseOption: Record<string, unknown>, narrow: boolean): Record<string, unknown> {
  if (!narrow) return baseOption
  const cloned = JSON.parse(JSON.stringify(baseOption)) as Record<string, unknown>

  const patchTitle = (t: unknown) => {
    if (!isPlainRecord(t)) return t
    const textStyle = isPlainRecord(t.textStyle) ? { ...t.textStyle } : {}
    textStyle.fontSize = Math.min(Number(textStyle.fontSize || 14), 14)
    textStyle.overflow = 'truncate'
    const next: Record<string, unknown> = { ...t, textStyle }
    if (typeof t.subtext === 'string' && t.subtext.trim()) {
      const subtextStyle = isPlainRecord(t.subtextStyle) ? { ...t.subtextStyle } : {}
      subtextStyle.fontSize = Math.min(Number(subtextStyle.fontSize || 11), 11)
      subtextStyle.overflow = 'truncate'
      next.subtextStyle = subtextStyle
    }
    return next
  }
  if (Array.isArray(cloned.title)) cloned.title = cloned.title.map(patchTitle)
  else if (isPlainRecord(cloned.title)) cloned.title = patchTitle(cloned.title)

  if (cloned.grid !== undefined || cloned.xAxis !== undefined || cloned.yAxis !== undefined) {
    const patchGrid = (g: unknown) => {
      const base = isPlainRecord(g) ? { ...g } : {}
      return { ...base, left: 8, right: 12, containLabel: true }
    }
    cloned.grid = Array.isArray(cloned.grid) ? cloned.grid.map(patchGrid) : patchGrid(cloned.grid)
  }

  if (Array.isArray(cloned.series)) {
    cloned.series = cloned.series.map(item => {
      if (!isPlainRecord(item)) return item
      const next: Record<string, unknown> = { ...item }
      if (isPlainRecord(next.label)) {
        next.label = {
          ...next.label,
          fontSize: Math.min(Number(next.label.fontSize || 11), 10),
        }
      }
      const sType = String(next.type || '')
      if (['bar', 'line', 'pie', 'scatter', 'funnel'].includes(sType)) {
        next.labelLayout = isPlainRecord(next.labelLayout)
          ? { hideOverlap: true, ...next.labelLayout }
          : { hideOverlap: true }
      }
      return next
    })
  }

  return cloned
}

function applyChartOption() {
  if (!instance) return
  const effectiveNarrow = isNarrow.value && !fullscreen.value
  const optionToSet = adaptOptionForViewport(safeOption.value, effectiveNarrow)
  instance.setOption({
    backgroundColor: '#ffffff',
    ...optionToSet,
  }, true)
}

function initChart() {
  if (!hostRef.value) return
  renderError.value = ''
  instance?.dispose()
  instance = null
  isNarrow.value = (hostRef.value.clientWidth || 0) > 0 && hostRef.value.clientWidth < 460
  try {
    instance = echarts.init(hostRef.value)
    applyChartOption()
  } catch (err: unknown) {
    renderError.value = err instanceof Error ? err.message : '图表渲染失败'
  }
}

function handleResize() {
  if (!hostRef.value) return
  const width = hostRef.value.clientWidth || 0
  const nextNarrow = width > 0 && width < 460
  if (nextNarrow !== isNarrow.value) {
    isNarrow.value = nextNarrow
    if (instance) applyChartOption()
  }
  instance?.resize()
}

function saveSinglePng() {
  if (!instance) return
  const url = instance.getDataURL({ type: 'png', pixelRatio: 2, backgroundColor: '#ffffff' })
  const link = document.createElement('a')
  link.download = `${(props.chart.title || 'chart').replace(/[<>:"/\\|?*]/g, '_').slice(0, 64)}.png`
  link.href = url
  link.click()
}

async function toggleFullscreen() {
  fullscreen.value = !fullscreen.value
  await nextTick()
  applyChartOption()
  setTimeout(handleResize, 60)
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape' && fullscreen.value) {
    fullscreen.value = false
    void nextTick().then(() => {
      applyChartOption()
      setTimeout(handleResize, 60)
    })
  }
}

watch(() => props.chart.option, () => {
  void nextTick().then(initChart)
}, { deep: true })

onMounted(() => {
  initChart()
  if (typeof ResizeObserver !== 'undefined' && hostRef.value) {
    resizeObserver = new ResizeObserver(handleResize)
    resizeObserver.observe(hostRef.value)
  }
  window.addEventListener('keydown', onKeydown)
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  resizeObserver?.disconnect()
  instance?.dispose()
  instance = null
})
</script>

<template>
  <div
    :class="fullscreen ? 'share-chart-backdrop' : 'share-chart-wrap'"
    @click.self="fullscreen && toggleFullscreen()"
  >
    <section :class="['share-chart-card', { 'is-fullscreen': fullscreen, 'is-compact': compact }]">
      <div
        :class="['chart-card-head', { 'is-actions-only': hasEmbeddedTitle }]"
        :data-export-hide="hasEmbeddedTitle ? '' : undefined"
      >
        <strong v-if="!hasEmbeddedTitle" class="chart-card-title">{{ chart.title || '交互式图表' }}</strong>
        <div class="chart-card-actions" data-export-hide>
          <button type="button" class="chart-btn" title="保存单图 PNG" @click="saveSinglePng">
            <Download :size="13" />
            <span>存图</span>
          </button>
          <button type="button" class="chart-btn" :title="fullscreen ? '退出全屏' : '全屏查看'" @click="toggleFullscreen">
            <Minimize2 v-if="fullscreen" :size="13" />
            <Maximize2 v-else :size="13" />
            <span>{{ fullscreen ? '退出' : '全屏' }}</span>
          </button>
        </div>
      </div>
      <div v-if="renderError" class="chart-err">{{ renderError }}</div>
      <div
        v-else
        ref="hostRef"
        data-share-chart="true"
        :aria-label="chart.title"
        :class="['chart-canvas', { 'is-compact': compact, 'is-fullscreen': fullscreen }]"
      />
      <div v-if="summaryEntries.length" class="chart-summary">
        <span v-for="[label, val] in summaryEntries" :key="label" class="summary-chip">
          <span class="summary-k">{{ label }}</span>
          <strong class="summary-v tabular-nums">{{ val }}</strong>
        </span>
      </div>
    </section>
  </div>
</template>

<style scoped>
.share-chart-wrap {
  width: 100%;
  min-width: 0;
}

.share-chart-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1200;
  background: rgba(15, 23, 42, 0.56);
  padding: 24px;
  display: flex;
}

.share-chart-card {
  width: 100%;
  min-width: 0;
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: 14px;
  background: #ffffff;
  color: #1e293b;
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.share-chart-card.is-fullscreen {
  height: 100%;
  box-shadow: 0 24px 64px rgba(0, 0, 0, 0.28);
}

.chart-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.chart-card-head.is-actions-only {
  justify-content: flex-end;
}

.chart-card-title {
  font-size: 14px;
  font-weight: 600;
}

.chart-card-actions {
  display: inline-flex;
  gap: 6px;
}

.chart-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid #cbd5e1;
  background: #f8fafc;
  color: #334155;
  font-size: 12px;
  cursor: pointer;
}

.chart-btn:hover {
  background: #e2e8f0;
}

.chart-canvas {
  width: 100%;
  height: 420px;
}

.chart-canvas.is-compact {
  height: 360px;
}

.chart-canvas.is-fullscreen {
  flex: 1 1 auto;
  height: calc(100vh - 140px);
}

.chart-err {
  padding: 12px;
  border-radius: 8px;
  background: #fef2f2;
  color: #b91c1c;
  font-size: 13px;
}

.chart-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.summary-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border-radius: 999px;
  background: #f1f5f9;
  font-size: 12px;
}

.summary-k {
  color: #64748b;
}

.summary-v {
  color: #0f172a;
}

@media (max-width: 640px) {
  .share-chart-card {
    padding: 10px 6px;
  }
}
</style>
