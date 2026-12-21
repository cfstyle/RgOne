<script setup lang="ts">
import { computed, nextTick, onScopeDispose, ref, watch } from 'vue'
import { Activity, CheckCircle2, RefreshCw } from 'lucide-vue-next'
import type { EChartsType } from 'echarts/core'
import { init as initChart } from './usageCharts'
import { getPortalMyUsage } from '@/api/mcp'
import { MdButton, MdCard } from '@/components/m3'
import { useAuthStore } from '@/stores/auth'
import { useThemeStore } from '@/stores/theme'
import type { UserMcpUsageSummary } from '@/types/mcp'

defineProps<{ embed?: boolean }>()

const auth = useAuthStore()
const themeStore = useThemeStore()
const loading = ref(false)
const unavailable = ref(false)
const usage = ref<UserMcpUsageSummary | null>(null)
const trendChartEl = ref<HTMLElement | null>(null)

let session = new AbortController()
let chartInstance: EChartsType | null = null
let resizeObserver: ResizeObserver | null = null

const hasAnyTrendCalls = computed(() =>
  (usage.value?.daily_trends ?? []).some((item) => item.calls > 0)
)

function readCssVar(name: string, fallback: string): string {
  if (typeof document === 'undefined') return fallback
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback
}

function shortDay(dateStr: string): string {
  const parts = dateStr.split('-')
  return parts.length >= 3 ? `${parts[1]}/${parts[2]}` : dateStr
}

function disposeChart() {
  resizeObserver?.disconnect()
  resizeObserver = null
  chartInstance?.dispose()
  chartInstance = null
}

function renderTrendChart() {
  const el = trendChartEl.value
  const list = usage.value?.daily_trends ?? []
  if (!el || !list.length) return
  if (!chartInstance) {
    chartInstance = initChart(el)
    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver(() => chartInstance?.resize())
      resizeObserver.observe(el)
    }
  }

  const isDark = themeStore.isDark
  const primaryColor = readCssVar('--md-sys-color-primary', isDark ? '#93B4FF' : '#3B5998')
  const textColor = readCssVar('--md-sys-color-on-surface-variant', isDark ? '#A8B0BD' : '#5F6368')
  const surfaceColor = readCssVar('--md-sys-color-surface', isDark ? '#1E2024' : '#FFFFFF')
  const borderColor = readCssVar('--md-sys-color-outline-variant', isDark ? '#343840' : '#E2E5EB')
  const gridColor = isDark ? 'rgba(255,255,255,0.08)' : 'rgba(15,23,42,0.07)'
  const maxVal = Math.max(...list.map((d) => d.calls), 0)

  chartInstance.setOption(
    {
      animationDuration: 260,
      grid: { left: 32, right: 10, top: 12, bottom: 24 },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        backgroundColor: surfaceColor,
        borderColor,
        borderWidth: 1,
        textStyle: { color: readCssVar('--md-sys-color-on-surface', isDark ? '#E6E9EE' : '#1F2329'), fontSize: 12 },
        formatter(params: unknown) {
          const first = Array.isArray(params) ? (params[0] as { dataIndex?: number } | undefined) : undefined
          const pt = list[first?.dataIndex ?? 0]
          if (!pt) return ''
          return `<div style="font-weight:600;margin-bottom:4px;">${pt.date}</div><div>调用 <b>${pt.calls}</b> 次（成功 <b>${pt.success_calls}</b> 次）</div>`
        },
      },
      xAxis: {
        type: 'category',
        data: list.map((d) => shortDay(d.date)),
        axisLine: { lineStyle: { color: borderColor } },
        axisTick: { show: false },
        axisLabel: { color: textColor, fontSize: 12, hideOverlap: true },
      },
      yAxis: {
        type: 'value',
        minInterval: 1,
        max: maxVal === 0 ? 4 : undefined,
        splitLine: { lineStyle: { color: gridColor, type: 'dashed' } },
        axisLabel: { color: textColor, fontSize: 12 },
      },
      series: [
        {
          type: 'bar',
          barMaxWidth: 20,
          itemStyle: {
            color: primaryColor,
            opacity: isDark ? 0.85 : 0.88,
            borderRadius: [4, 4, 0, 0],
          },
          data: list.map((d) => d.calls),
        },
      ],
    },
    true
  )
}

async function load(signal = session.signal) {
  loading.value = true
  unavailable.value = false
  try {
    const data = await getPortalMyUsage(signal, true)
    if (!signal.aborted) {
      usage.value = data
      await nextTick()
      renderTrendChart()
    }
  } catch {
    if (!signal.aborted) unavailable.value = true
  } finally {
    if (!signal.aborted) loading.value = false
  }
}

watch(
  () => auth.empToken,
  (token) => {
    session.abort()
    session = new AbortController()
    if (token) void load(session.signal)
    else {
      usage.value = null
      disposeChart()
    }
  },
  { immediate: true }
)

watch(
  () => themeStore.isDark,
  () => {
    if (usage.value) void nextTick(() => renderTrendChart())
  }
)

onScopeDispose(() => {
  session.abort()
  disposeChart()
})

defineExpose({
  refresh: () => (auth.empToken ? load(session.signal) : Promise.resolve()),
})
</script>

<template>
  <section :class="['mcp-usage', { 'mcp-usage--compact': embed }]" aria-label="个人 MCP 用量">
    <header class="mcp-usage__header">
      <h2 class="wb-section-heading">个人 MCP 用量</h2>
      <MdButton variant="text" :disabled="loading" @click="load()">
        <template #icon><RefreshCw :size="14" :class="{ 'is-spinning': loading }" /></template>
        刷新
      </MdButton>
    </header>

    <MdCard v-if="unavailable" variant="filled">
      <div class="mcp-usage__degraded" role="status">
        <span>MCP 用量统计暂不可用（能力引擎未连接或服务不可达）</span>
        <MdButton variant="outlined" :disabled="loading" @click="load()">重试</MdButton>
      </div>
    </MdCard>

    <MdCard v-else-if="loading && !usage" variant="filled">
      <p class="mcp-usage__hint" role="status">正在加载个人 MCP 用量…</p>
    </MdCard>

    <template v-else-if="usage">
      <div class="mcp-usage__metrics">
        <div class="wb-kpi-card">
          <span class="wb-kpi-card__label">今日调用</span>
          <strong class="wb-kpi-card__value tabular-nums">{{ usage.today_calls.toLocaleString() }}</strong>
          <span class="wb-kpi-card__sub tabular-nums">累计 {{ usage.total_calls.toLocaleString() }} 次调用</span>
        </div>
        <div class="wb-kpi-card">
          <span class="wb-kpi-card__label">本月调用</span>
          <strong class="wb-kpi-card__value tabular-nums">{{ usage.month_calls.toLocaleString() }}</strong>
          <span class="wb-kpi-card__sub tabular-nums">累计 {{ usage.total_calls.toLocaleString() }} 次调用</span>
        </div>
        <div class="wb-kpi-card">
          <span class="wb-kpi-card__label">成功率</span>
          <strong class="wb-kpi-card__value tabular-nums">
            <CheckCircle2 :size="18" class="mcp-usage__ok-icon" />
            <span>{{ usage.total_calls > 0 ? `${usage.success_rate}%` : '—' }}</span>
          </strong>
          <span class="wb-kpi-card__sub">
            {{ usage.top_services.length ? `已调用 ${usage.top_services.length} 项服务` : '暂无调用记录' }}
          </span>
        </div>
      </div>

      <div class="mcp-usage__panels">
        <MdCard variant="elevated">
          <h3 class="mcp-usage__sub">常用服务 Top 5</h3>
          <p v-if="!usage.top_services.length" class="mcp-usage__hint">暂无个人 MCP 调用记录</p>
          <ul v-else class="mcp-usage__top-list">
            <li v-for="svc in usage.top_services" :key="svc.service_id" class="mcp-usage__top-item">
              <div class="mcp-usage__top-name">
                <Activity :size="14" />
                <span>{{ svc.service_name }}</span>
              </div>
              <div class="mcp-usage__top-meta tabular-nums">
                <span>{{ svc.calls }} 次</span>
                <span class="mcp-usage__rate">{{ svc.success_rate }}%</span>
              </div>
            </li>
          </ul>
        </MdCard>

        <MdCard variant="elevated">
          <div class="mcp-usage__chart-head">
            <h3 class="mcp-usage__sub" style="margin: 0">近 7 天活跃趋势</h3>
            <span v-if="!hasAnyTrendCalls" class="mcp-usage__zero-hint">近 7 天暂无调用</span>
          </div>
          <div ref="trendChartEl" class="mcp-usage__echart" />
        </MdCard>
      </div>
    </template>
  </section>
</template>

<style scoped>
.mcp-usage {
  display: grid;
  gap: 14px;
  min-width: 0;
}

.mcp-usage--compact {
  gap: 10px;
  --md-card-padding: 12px;
}

.mcp-usage__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.wb-section-heading {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.mcp-usage__degraded {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  color: var(--md-sys-color-on-surface-variant);
  font-size: 13px;
}

.mcp-usage__hint {
  margin: 0;
  color: var(--md-sys-color-on-surface-variant);
  font-size: 13px;
}

.mcp-usage__metrics {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(150px, 100%), 1fr));
  gap: 10px;
}

.wb-kpi-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 14px 16px;
  border-radius: 14px;
  background-color: var(--md-sys-color-surface-container-lowest);
  border: 1px solid var(--md-sys-color-outline-variant);
}

.wb-kpi-card__label {
  font-size: 12px;
  font-weight: 500;
  color: var(--md-sys-color-on-surface-variant);
}

.wb-kpi-card__value {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 24px;
  font-weight: 700;
  line-height: 1.15;
  color: var(--md-sys-color-on-surface);
}

.wb-kpi-card__sub {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.mcp-usage__ok-icon {
  color: var(--sys-status-success-text);
}

.mcp-usage__panels {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

@media (max-width: 720px) {
  .mcp-usage__panels {
    grid-template-columns: 1fr;
  }
}

.mcp-usage__sub {
  margin: 0 0 10px;
  font-size: 13px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface-variant);
}

.mcp-usage__chart-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 6px;
}

.mcp-usage__zero-hint {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.mcp-usage__echart {
  width: 100%;
  height: 132px;
}

.mcp-usage__top-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 8px;
}

.mcp-usage__top-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 13px;
}

.mcp-usage__top-name {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  color: var(--md-sys-color-on-surface);
}

.mcp-usage__top-name span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mcp-usage__top-meta {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
  color: var(--md-sys-color-on-surface-variant);
  font-size: 12px;
}

.mcp-usage__rate {
  color: var(--sys-status-success-text);
}

.is-spinning {
  animation: mcp-usage-spin 0.9s linear infinite;
}

@keyframes mcp-usage-spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
