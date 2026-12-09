<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api, type WeeklyUsagePoint } from '@/api'
import MdButton from '@/components/m3/MdButton.vue'
import MdCard from '@/components/m3/MdCard.vue'
import { init } from '@/components/workbench/usageCharts'

const props = defineProps<{ revision: number }>()

const weekOptions = [8, 12, 24] as const
const weeks = ref<number>(12)
const lineMetric = ref<'active_users' | 'request_count'>('active_users')
const points = ref<WeeklyUsagePoint[]>([])
const loading = ref(false)
const error = ref(false)

const chartHost = ref<HTMLElement | null>(null)
let chartInstance: ReturnType<typeof init> | null = null
let resizeObserver: ResizeObserver | null = null

const currentWeekPoint = computed(() => points.value.find((p) => p.is_current_week))

function formatTokens(val: number): string {
  if (val >= 100_000_000) return `${(val / 100_000_000).toFixed(2)} 亿`
  if (val >= 10_000) return `${(val / 10_000).toFixed(2)} 万`
  return val.toLocaleString('zh-CN')
}

function renderChart() {
  if (!chartHost.value) return
  if (!chartInstance) {
    chartInstance = init(chartHost.value)
  }
  const styles = getComputedStyle(document.documentElement)
  const textPrimary = styles.getPropertyValue('--md-sys-color-on-surface').trim() || '#1f1f1f'
  const textMuted = styles.getPropertyValue('--md-sys-color-on-surface-variant').trim() || '#6b7280'
  const gridLine = styles.getPropertyValue('--md-sys-color-outline-variant').trim() || '#e5e7eb'
  const barColor = styles.getPropertyValue('--md-chart-series-1').trim() || '#2563eb'
  const lineColor = styles.getPropertyValue('--md-chart-series-2').trim() || '#0d9488'
  const surfaceBg = styles.getPropertyValue('--md-sys-color-surface-container-lowest').trim() || '#ffffff'

  const xLabels = points.value.map((p) => (p.is_current_week ? `${p.label}\n(本周)` : p.label))
  const tokenSeries = points.value.map((p) => ({
    value: p.total_tokens,
    itemStyle: p.is_current_week ? { opacity: 0.65, borderRadius: [4, 4, 0, 0] } : { borderRadius: [4, 4, 0, 0] },
  }))
  const secondarySeries = points.value.map((p) =>
    lineMetric.value === 'active_users' ? p.active_users : p.request_count
  )
  const secondaryLabel = lineMetric.value === 'active_users' ? '活跃人数' : '调用次数'

  chartInstance.setOption({
    tooltip: {
      trigger: 'axis',
      backgroundColor: surfaceBg,
      borderColor: gridLine,
      textStyle: { color: textPrimary, fontSize: 12 },
      formatter(params: unknown) {
        const list = Array.isArray(params) ? params : []
        const idx = list[0]?.dataIndex ?? 0
        const p = points.value[idx]
        if (!p) return ''
        const wowText = p.is_current_week
          ? '本周进行中（未满整周）'
          : p.wow_pct === null
            ? '—'
            : `${p.wow_pct >= 0 ? '+' : ''}${p.wow_pct}%`
        return [
          `<strong>${p.week_key}</strong> (${p.week_start} ~ ${p.week_end})${p.is_current_week ? ' · 本周进行中' : ''}`,
          `总 Token：<strong>${formatTokens(p.total_tokens)}</strong> (${p.total_tokens.toLocaleString()})`,
          `环比上周：<strong>${wowText}</strong>`,
          `调用次数：<strong>${p.request_count.toLocaleString()} 次</strong>`,
          `活跃人数：<strong>${p.active_users} 人</strong>`,
        ].join('<br/>')
      },
    },
    legend: {
      top: 0,
      left: 'center',
      textStyle: { color: textMuted, fontSize: 12 },
      data: ['总 Token', secondaryLabel],
    },
    grid: { left: 54, right: 52, top: 48, bottom: 42 },
    xAxis: {
      type: 'category',
      data: xLabels,
      axisLabel: { color: textMuted, fontSize: 11 },
      axisLine: { lineStyle: { color: gridLine } },
    },
    yAxis: [
      {
        type: 'value',
        name: 'Token',
        nameTextStyle: { color: textMuted, fontSize: 11 },
        axisLabel: {
          color: textMuted,
          fontSize: 11,
          formatter: (val: number) => (val >= 10000 ? `${(val / 10000).toFixed(0)}w` : String(val)),
        },
        splitLine: { lineStyle: { color: gridLine, type: 'dashed' } },
      },
      {
        type: 'value',
        name: secondaryLabel,
        nameTextStyle: { color: textMuted, fontSize: 11 },
        axisLabel: { color: textMuted, fontSize: 11 },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: '总 Token',
        type: 'bar',
        barMaxWidth: 28,
        itemStyle: { color: barColor },
        data: tokenSeries,
      },
      {
        name: secondaryLabel,
        type: 'line',
        yAxisIndex: 1,
        smooth: true,
        symbolSize: 6,
        itemStyle: { color: lineColor },
        lineStyle: { width: 2, color: lineColor },
        data: secondarySeries,
      },
    ],
  }, true)
}

watch([weeks, () => props.revision], async ([w], _, onCleanup) => {
  const controller = new AbortController()
  let active = true
  onCleanup(() => {
    active = false
    controller.abort()
  })

  loading.value = true
  error.value = false
  try {
    const res = await api.getAdminWeeklyUsageTrend(w, controller.signal)
    if (!active) return
    points.value = Array.isArray(res?.data) ? res.data : []
    renderChart()
  } catch {
    if (active) error.value = true
  } finally {
    if (active) loading.value = false
  }
}, { immediate: true })

watch(lineMetric, () => {
  if (points.value.length) renderChart()
})

onMounted(() => {
  if (chartHost.value && typeof ResizeObserver === 'function') {
    resizeObserver = new ResizeObserver(() => chartInstance?.resize())
    resizeObserver.observe(chartHost.value)
  }
})

onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  chartInstance?.dispose()
  chartInstance = null
})
</script>

<template>
  <MdCard variant="elevated" class="weekly-trend-card">
    <div class="trend-header">
      <div>
        <div class="trend-title-row">
          <h3>每周 Token 用量趋势（自然周，对照联合银行周报）</h3>
          <span v-if="currentWeekPoint" class="in-progress-badge">
            {{ currentWeekPoint.week_key }} 本周进行中
          </span>
        </div>
        <p>按北京时间周一 00:00 至周日 23:59 聚合 · 空周自动补零</p>
      </div>

      <div class="trend-controls">
        <div class="btn-group" role="group" aria-label="折线指标">
          <MdButton
            :variant="lineMetric === 'active_users' ? 'tonal' : 'text'"
            @click="lineMetric = 'active_users'"
          >
            活跃人数
          </MdButton>
          <MdButton
            :variant="lineMetric === 'request_count' ? 'tonal' : 'text'"
            @click="lineMetric = 'request_count'"
          >
            调用次数
          </MdButton>
        </div>

        <div class="btn-group" role="group" aria-label="周数范围">
          <MdButton
            v-for="opt in weekOptions"
            :key="opt"
            :variant="weeks === opt ? 'tonal' : 'text'"
            @click="weeks = opt"
          >
            近 {{ opt }} 周
          </MdButton>
        </div>
      </div>
    </div>

    <div v-if="error" class="trend-state">暂时无法加载每周用量趋势</div>
    <div v-else-if="loading && !points.length" class="trend-state">正在统计自然周 Token 用量…</div>
    <div ref="chartHost" class="trend-chart-host" />
  </MdCard>
</template>

<style scoped>
.weekly-trend-card {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.trend-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}

.trend-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.trend-header h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.trend-header p {
  margin: 4px 0 0;
  font-size: 12.5px;
  color: var(--md-sys-color-on-surface-variant);
}

.in-progress-badge {
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 11px;
  font-weight: 600;
  background: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
}

.trend-controls {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.btn-group {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.trend-chart-host {
  width: 100%;
  height: 280px;
}

.trend-state {
  padding: 36px 0;
  text-align: center;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}
</style>
