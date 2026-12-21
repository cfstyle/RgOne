<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { AlertTriangle, RefreshCw } from 'lucide-vue-next'
import MdButton from '@/components/m3/MdButton.vue'
import MdDrawer from '@/components/m3/MdDrawer.vue'
import { init as initChart } from '@/components/workbench/usageCharts'
import { api } from '@/api'
import { getMcpErrorMessage, getToolMcpSummary } from '@/api/mcp'
import { useThemeStore } from '@/stores/theme'
import { formatBeijingTime } from '@/utils/datetime'
import type { McpToolAnalyticsSummaryResponse, McpUserAnalyticsRange } from '@/types/mcp'

const props = defineProps<{
  visible: boolean
  serviceId: string
  toolName: string
  serviceName?: string
}>()

const emit = defineEmits<{
  (e: 'update:visible', value: boolean): void
  (e: 'open-employee', empNo: string): void
}>()

const themeStore = useThemeStore()

const rangeOptions: Array<{ value: McpUserAnalyticsRange; label: string }> = [
  { value: '7d', label: '近 7 天' },
  { value: '30d', label: '近 30 天' },
  { value: '90d', label: '近 90 天' },
]

const range = ref<McpUserAnalyticsRange>('30d')
const loading = ref(false)
const errorMsg = ref('')
const data = ref<McpToolAnalyticsSummaryResponse | null>(null)
const nameMap = ref<Record<string, string>>({})

const chartEl = ref<HTMLElement | null>(null)
let chartInstance: ReturnType<typeof initChart> | null = null
let resizeObserver: ResizeObserver | null = null
let abortController: AbortController | null = null

const numFmt = new Intl.NumberFormat('zh-CN')

function readCssVar(name: string, fallback: string): string {
  if (typeof document === 'undefined') return fallback
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback
}

function displayName(empNo: string): string {
  return nameMap.value[empNo] || empNo
}

function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return '0 B'
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${bytes} B`
}

function riskTone(level?: string): string {
  const lv = (level || '').toUpperCase()
  if (lv === 'L3') return 'risk-l3'
  if (lv === 'L2') return 'risk-l2'
  if (lv === 'L1') return 'risk-l1'
  return 'risk-l0'
}

const errorTotal = computed(() =>
  Math.max((data.value?.error_breakdown || []).reduce((sum, item) => sum + item.count, 0), 1)
)

const drawerTitle = computed(() =>
  props.toolName ? `${props.toolName} · 工具全景` : '单工具全景画像'
)

function ensureObserver() {
  if (!chartEl.value || typeof ResizeObserver === 'undefined') return
  resizeObserver?.disconnect()
  resizeObserver = new ResizeObserver(() => chartInstance?.resize())
  resizeObserver.observe(chartEl.value)
}

function disposeChart() {
  resizeObserver?.disconnect()
  resizeObserver = null
  chartInstance?.dispose()
  chartInstance = null
}

function renderChart() {
  if (!chartEl.value || !data.value?.daily_trend.length) return
  if (!chartInstance) chartInstance = initChart(chartEl.value)
  ensureObserver()

  const pts = data.value.daily_trend
  const isDark = themeStore.isDark
  const primaryColor = readCssVar('--md-sys-color-primary', isDark ? '#93B4FF' : '#3B5998')
  const errorColor = isDark ? '#E57373' : '#D9534F'
  const textColor = readCssVar('--md-sys-color-on-surface-variant', isDark ? '#A8B0BD' : '#5F6368')
  const surfaceColor = readCssVar('--md-sys-color-surface', isDark ? '#1E2024' : '#FFFFFF')
  const borderColor = readCssVar('--md-sys-color-outline-variant', isDark ? '#343840' : '#E2E5EB')
  const gridColor = isDark ? 'rgba(255,255,255,0.08)' : 'rgba(15,23,42,0.07)'

  chartInstance.setOption(
    {
      animationDuration: 300,
      grid: { left: 42, right: 16, top: 28, bottom: 26 },
      legend: {
        top: 0,
        right: 4,
        itemWidth: 10,
        itemHeight: 10,
        textStyle: { color: textColor, fontSize: 12 },
        data: ['正常调用', '异常/被拒'],
      },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        backgroundColor: surfaceColor,
        borderColor,
        borderWidth: 1,
        textStyle: { color: readCssVar('--md-sys-color-on-surface', isDark ? '#E6E9EE' : '#1F2329'), fontSize: 12 },
        formatter(params: unknown) {
          const list = Array.isArray(params) ? params : []
          const idx = (list[0] as { dataIndex?: number } | undefined)?.dataIndex ?? 0
          const pt = pts[idx]
          if (!pt) return ''
          return [
            `<div style="font-weight:600;margin-bottom:6px;">${pt.date}</div>`,
            `<div style="display:flex;justify-content:space-between;gap:16px;"><span>正常调用</span><b>${numFmt.format(pt.success_calls)}</b></div>`,
            `<div style="display:flex;justify-content:space-between;gap:16px;"><span>异常/被拒</span><b style="color:${errorColor}">${numFmt.format(pt.failed_calls)}</b></div>`,
          ].join('')
        },
      },
      xAxis: {
        type: 'category',
        data: pts.map((p) => p.date.slice(5)),
        axisLine: { lineStyle: { color: borderColor } },
        axisTick: { show: false },
        axisLabel: { color: textColor, fontSize: 12, hideOverlap: true },
      },
      yAxis: {
        type: 'value',
        minInterval: 1,
        splitLine: { lineStyle: { color: gridColor, type: 'dashed' } },
        axisLabel: { color: textColor, fontSize: 12 },
      },
      series: [
        {
          name: '正常调用',
          type: 'bar',
          stack: 'calls',
          barMaxWidth: 22,
          itemStyle: { color: primaryColor, opacity: 0.86 },
          data: pts.map((p) => p.success_calls),
        },
        {
          name: '异常/被拒',
          type: 'bar',
          stack: 'calls',
          barMaxWidth: 22,
          itemStyle: { color: errorColor, borderRadius: [3, 3, 0, 0] },
          data: pts.map((p) => p.failed_calls),
        },
      ],
    },
    true
  )
}

async function fetchData() {
  if (!props.visible || !props.serviceId || !props.toolName) return
  if (abortController) abortController.abort()
  abortController = new AbortController()
  const { signal } = abortController

  loading.value = true
  errorMsg.value = ''
  try {
    const [sumRes, mapRes] = await Promise.all([
      getToolMcpSummary(props.serviceId, props.toolName, range.value, signal),
      api.getAdminEmployeeNameMap(signal).catch(() => ({})),
    ])
    data.value = sumRes
    nameMap.value = mapRes || {}
    await nextTick()
    renderChart()
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === 'AbortError') return
    data.value = null
    errorMsg.value = getMcpErrorMessage(err, '获取单工具全景统计失败')
  } finally {
    loading.value = false
  }
}

watch(
  () => [props.visible, props.serviceId, props.toolName, range.value],
  ([vis]) => {
    if (vis) {
      void fetchData()
    } else {
      abortController?.abort()
      disposeChart()
    }
  }
)

watch(
  () => themeStore.isDark,
  () => {
    if (props.visible) void nextTick(() => renderChart())
  }
)

onBeforeUnmount(() => {
  abortController?.abort()
  disposeChart()
})
</script>

<template>
  <MdDrawer
    :model-value="visible"
    :title="drawerTitle"
    width="min(1120px, 86vw)"
    @update:model-value="emit('update:visible', $event)"
  >
    <div class="t360-root">
      <section class="t360-head">
        <div class="t360-head-info">
          <div class="t360-title-row">
            <h3 class="mono">{{ toolName }}</h3>
            <span v-if="data?.summary.risk_level" class="risk-badge" :class="riskTone(data.summary.risk_level)">
              {{ data.summary.risk_level }}
            </span>
          </div>
          <p class="t360-sub">
            所属服务：{{ serviceName || serviceId }}
            <span v-if="data?.summary.last_called_at"> · 最近调用：{{ formatBeijingTime(data.summary.last_called_at) }}</span>
          </p>
        </div>

        <div class="t360-head-actions">
          <div class="range-group" role="group" aria-label="统计周期">
            <button
              v-for="opt in rangeOptions"
              :key="opt.value"
              type="button"
              :class="['range-btn', { active: range === opt.value }]"
              @click="range = opt.value"
            >
              {{ opt.label }}
            </button>
          </div>
          <MdButton variant="tonal" :disabled="loading" @click="fetchData">
            <RefreshCw :size="14" :class="{ spinning: loading }" />
            <span>刷新</span>
          </MdButton>
        </div>
      </section>

      <div v-if="errorMsg" class="t360-notice err">
        <AlertTriangle :size="15" />
        <span>{{ errorMsg }}</span>
      </div>

      <section class="t360-kpi-grid">
        <div class="t360-kpi">
          <span class="kpi-label">总调用次数</span>
          <strong class="kpi-val">{{ loading ? '—' : numFmt.format(data?.summary.total_calls ?? 0) }}</strong>
          <small>成功 {{ numFmt.format(data?.summary.success_calls ?? 0) }}</small>
        </div>
        <div class="t360-kpi">
          <span class="kpi-label">活跃人数</span>
          <strong class="kpi-val">{{ loading ? '—' : numFmt.format(data?.summary.unique_users ?? 0) }}</strong>
          <small>期间独立工号</small>
        </div>
        <div class="t360-kpi">
          <span class="kpi-label">调用成功率</span>
          <strong class="kpi-val">{{ loading ? '—' : `${data?.summary.success_rate ?? 0}%` }}</strong>
          <small>失败 {{ data?.summary.failed_calls ?? 0 }} · 被拒 {{ data?.summary.rejected_calls ?? 0 }}</small>
        </div>
        <div class="t360-kpi">
          <span class="kpi-label">耗时 / 最大响应</span>
          <strong class="kpi-val">{{ loading ? '—' : `${data?.summary.avg_latency_ms ?? 0} ms` }}</strong>
          <small>最大响应 {{ formatBytes(data?.summary.max_response_bytes ?? 0) }}</small>
        </div>
      </section>

      <section class="t360-card">
        <h4>每日调用与异常趋势</h4>
        <div v-if="!data?.daily_trend.length" class="t360-empty-compact">暂无趋势数据</div>
        <div v-else ref="chartEl" class="t360-echart" />
      </section>

      <section class="t360-split">
        <div class="t360-card">
          <h4>Top 10 使用人员</h4>
          <div v-if="!data?.top_users.length" class="t360-empty-compact">期间暂无调用员工</div>
          <ul v-else class="user-list">
            <li v-for="u in data.top_users" :key="u.user_id" class="user-row">
              <button
                type="button"
                class="user-link"
                @click="emit('open-employee', u.user_id)"
              >
                <strong>{{ displayName(u.user_id) }}</strong>
                <span class="mono muted"> ({{ u.user_id }})</span>
              </button>
              <div class="user-meta mono">
                <span>{{ numFmt.format(u.total_calls) }} 次</span>
                <span v-if="u.failed_calls > 0" class="err-inline">异常 {{ u.failed_calls }}</span>
              </div>
            </li>
          </ul>
        </div>

        <div class="t360-card">
          <h4>异常状态分布</h4>
          <div v-if="!data?.error_breakdown.length" class="t360-empty-compact">期间无异常状态</div>
          <div v-else class="error-list">
            <div v-for="item in data.error_breakdown" :key="item.status" class="error-row" :title="item.status">
              <div class="error-top">
                <span class="mono truncate">{{ item.status }}</span>
                <span class="mono count">{{ numFmt.format(item.count) }}</span>
              </div>
              <div class="error-track">
                <div class="error-fill" :style="{ width: `${Math.max(Math.round((item.count / errorTotal) * 100), 4)}%` }" />
              </div>
            </div>
          </div>
        </div>
      </section>

      <section class="t360-card">
        <h4>最近 20 条调用明细</h4>
        <div v-if="!data?.recent_logs.length" class="t360-empty-compact">暂无调用明细</div>
        <div v-else class="table-wrap">
          <table class="detail-table">
            <thead>
              <tr>
                <th>时间</th>
                <th>员工</th>
                <th>IP</th>
                <th>状态</th>
                <th class="num">耗时</th>
                <th class="num">响应大小</th>
                <th>提问摘要</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="log in data.recent_logs" :key="log.id">
                <td class="mono nowrap">{{ formatBeijingTime(log.timestamp) }}</td>
                <td class="nowrap">
                  <button type="button" class="user-link" @click="emit('open-employee', log.user_id)">
                    {{ displayName(log.user_id) }}
                  </button>
                </td>
                <td class="mono nowrap">{{ log.client_ip || '-' }}</td>
                <td class="status-cell">
                  <span
                    class="status-soft"
                    :class="log.result_status.toLowerCase() === 'success' ? 'ok' : 'err'"
                    :title="log.result_status"
                  >
                    {{ log.result_status }}
                  </span>
                </td>
                <td class="mono nowrap num">{{ log.duration_ms }} ms</td>
                <td class="mono nowrap num">{{ formatBytes(log.response_bytes) }}</td>
                <td class="q-cell" :title="log.user_question">{{ log.user_question || '-' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>
  </MdDrawer>
</template>

<style scoped>
.t360-root {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding-bottom: 16px;
}

.t360-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  padding: 14px 16px;
  border-radius: 12px;
  background: var(--md-sys-color-surface-container-low);
  border: 1px solid var(--md-sys-color-outline-variant);
}

.t360-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.t360-title-row h3 {
  margin: 0;
  font-size: 18px;
  color: var(--md-sys-color-on-surface);
}

.t360-sub {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.t360-head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.range-group {
  display: inline-flex;
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: 8px;
  overflow: hidden;
  background: var(--md-sys-color-surface);
}

.range-btn {
  padding: 6px 10px;
  font-size: 12px;
  border: 0;
  background: transparent;
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
}

.range-btn.active {
  background: var(--md-sys-color-primary);
  color: var(--md-sys-color-on-primary);
  font-weight: 600;
}

.t360-notice.err {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 10px;
  font-size: 13px;
  background: color-mix(in srgb, #d9534f 12%, transparent);
  color: #b42318;
}

.t360-kpi-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}

.t360-kpi {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface);
}

.kpi-label { font-size: 12px; color: var(--md-sys-color-on-surface-variant); white-space: nowrap; }
.kpi-val { font-size: 20px; font-weight: 700; font-variant-numeric: tabular-nums; white-space: nowrap; color: var(--md-sys-color-on-surface); }
.t360-kpi small { font-size: 12px; color: var(--md-sys-color-on-surface-variant); white-space: nowrap; }

.t360-card {
  padding: 14px 16px;
  border-radius: 12px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface);
}

.t360-card h4 { margin: 0 0 10px; font-size: 14px; color: var(--md-sys-color-on-surface); }
.t360-echart { width: 100%; height: 230px; }

.t360-split {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  align-items: start;
}

.user-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.user-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}

.user-link {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--md-sys-color-primary);
  font: inherit;
  cursor: pointer;
}

.user-link:hover { text-decoration: underline; }
.user-meta { display: inline-flex; gap: 8px; font-size: 12px; white-space: nowrap; }
.err-inline { color: #d9534f; font-weight: 600; }

.error-list { display: flex; flex-direction: column; gap: 8px; }
.error-row { display: flex; flex-direction: column; gap: 4px; }
.error-top { display: flex; justify-content: space-between; gap: 8px; font-size: 12px; }
.truncate { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.count { font-weight: 600; font-variant-numeric: tabular-nums; flex-shrink: 0; }
.error-track { height: 3px; border-radius: 999px; background: var(--md-sys-color-surface-container-high); overflow: hidden; }
.error-fill { height: 100%; background: #d9534f; border-radius: 999px; opacity: 0.78; }

.table-wrap { overflow-x: auto; }
.detail-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.detail-table th, .detail-table td { padding: 8px 10px; border-bottom: 1px solid var(--md-sys-color-outline-variant); text-align: left; }
.detail-table th { font-size: 12px; font-weight: 600; white-space: nowrap; color: var(--md-sys-color-on-surface-variant); }
.num { text-align: right; font-variant-numeric: tabular-nums; }
.nowrap { white-space: nowrap; }
.status-cell { max-width: 240px; }
.status-soft { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; font-size: 12px; word-break: break-word; }
.status-soft.ok { color: #059669; font-weight: 600; }
.status-soft.err { color: #b42318; font-weight: 500; }
.q-cell { min-width: 160px; max-width: 260px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

.risk-badge { display: inline-block; padding: 2px 7px; border-radius: 6px; font-size: 12px; font-weight: 700; }
.risk-l0 { background: var(--md-sys-color-surface-container-high); color: var(--md-sys-color-on-surface-variant); }
.risk-l1 { background: color-mix(in srgb, #0284c7 12%, transparent); color: #0284c7; }
.risk-l2 { background: color-mix(in srgb, #d97706 14%, transparent); color: #b45309; }
.risk-l3 { background: color-mix(in srgb, #d9534f 14%, transparent); color: #b42318; }

.t360-empty-compact { min-height: 140px; display: flex; align-items: center; justify-content: center; font-size: 13px; color: var(--md-sys-color-on-surface-variant); }
.muted { color: var(--md-sys-color-on-surface-variant); }
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
.spinning { animation: t360-spin 1s linear infinite; }
@keyframes t360-spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }

@media (max-width: 720px) {
  .t360-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .t360-split { grid-template-columns: 1fr; }
}
</style>
