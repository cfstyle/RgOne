<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { AlertTriangle, ExternalLink, RefreshCw, ShieldCheck } from 'lucide-vue-next'
import MdButton from '@/components/m3/MdButton.vue'
import MdDrawer from '@/components/m3/MdDrawer.vue'
import { init as initChart } from '@/components/workbench/usageCharts'
import { api } from '@/api'
import { getMcpErrorMessage, getUserMcpSummary } from '@/api/mcp'
import { useAuthStore } from '@/stores/auth'
import { useThemeStore } from '@/stores/theme'
import { formatBeijingTime } from '@/utils/datetime'
import type { McpUserAnalyticsRange, McpUserAnalyticsSummaryResponse } from '@/types/mcp'

type EmployeeAnalyticsData = Awaited<ReturnType<typeof api.getAdminEmployeeAnalytics>>['data']

const props = defineProps<{
  visible: boolean
  empNo: string
}>()

const emit = defineEmits<{
  (e: 'update:visible', value: boolean): void
}>()

const router = useRouter()
const authStore = useAuthStore()
const themeStore = useThemeStore()

const rangeOptions: Array<{ value: McpUserAnalyticsRange; label: string }> = [
  { value: '7d', label: '近 7 天' },
  { value: '30d', label: '近 30 天' },
  { value: '90d', label: '近 90 天' },
]

const range = ref<McpUserAnalyticsRange>('30d')
const loadingToken = ref(false)
const loadingMcp = ref(false)
const tokenError = ref('')
const mcpError = ref('')
const tokenData = ref<EmployeeAnalyticsData | null>(null)
const mcpData = ref<McpUserAnalyticsSummaryResponse | null>(null)

const chartEl = ref<HTMLElement | null>(null)
let chartInstance: ReturnType<typeof initChart> | null = null
let resizeObserver: ResizeObserver | null = null
let abortController: AbortController | null = null

const numFmt = new Intl.NumberFormat('zh-CN')

function readCssVar(name: string, fallback: string): string {
  if (typeof document === 'undefined') return fallback
  const val = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  return val || fallback
}

function formatTokens(n: number): string {
  if (n >= 100_000_000) return `${(n / 100_000_000).toFixed(2)} 亿`
  if (n >= 10_000) return `${(n / 10_000).toFixed(1)} 万`
  return numFmt.format(n)
}

function roleLabel(role?: string | null): string {
  if (role === 'super_admin') return '超级管理员'
  if (role === 'operator') return '运维审批员'
  if (role === 'auditor') return '只读审计员'
  return role || ''
}

function riskTone(level?: string): string {
  const lv = (level || '').toUpperCase()
  if (lv === 'L3') return 'risk-l3'
  if (lv === 'L2') return 'risk-l2'
  if (lv === 'L1') return 'risk-l1'
  return 'risk-l0'
}

const drawerTitle = computed(() => {
  const emp = tokenData.value?.employee
  if (emp) return `${emp.name} (${emp.emp_no}) · 全景画像`
  return props.empNo ? `${props.empNo} · 全景画像` : '单员工全景画像'
})

const mergedTrend = computed(() => {
  const tokenMap = new Map<string, number>()
  const mcpMap = new Map<string, { success: number; failed: number }>()
  const dateSet = new Set<string>()

  for (const pt of tokenData.value?.daily_trend || []) {
    dateSet.add(pt.date)
    tokenMap.set(pt.date, pt.total_tokens)
  }
  for (const pt of mcpData.value?.daily_trend || []) {
    dateSet.add(pt.date)
    mcpMap.set(pt.date, { success: pt.success_calls, failed: pt.failed_calls })
  }

  return Array.from(dateSet)
    .sort()
    .map((date) => ({
      date,
      label: date.slice(5),
      tokens: tokenMap.get(date) ?? 0,
      mcpSuccess: mcpMap.get(date)?.success ?? 0,
      mcpFailed: mcpMap.get(date)?.failed ?? 0,
    }))
})

const quotaLabel = computed(() => {
  const tok = tokenData.value?.token
  if (!tok || !tok.has_token) return '未申领 Key'
  if (tok.unlimited_quota) return '不限额度'
  return `额度 ${numFmt.format(tok.token_quota || 0)}`
})

function ensureChartObserver() {
  if (!chartEl.value || typeof ResizeObserver === 'undefined') return
  if (resizeObserver) resizeObserver.disconnect()
  resizeObserver = new ResizeObserver(() => {
    chartInstance?.resize()
  })
  resizeObserver.observe(chartEl.value)
}

function disposeChart() {
  resizeObserver?.disconnect()
  resizeObserver = null
  chartInstance?.dispose()
  chartInstance = null
}

function renderDualChart() {
  if (!chartEl.value || !mergedTrend.value.length) return
  if (!chartInstance) {
    chartInstance = initChart(chartEl.value)
  }
  ensureChartObserver()

  const pts = mergedTrend.value
  const isDark = themeStore.isDark
  const primaryColor = readCssVar('--md-sys-color-primary', isDark ? '#93B4FF' : '#3B5998')
  const mcpOkColor = isDark ? 'rgba(148, 163, 184, 0.55)' : 'rgba(100, 116, 139, 0.42)'
  const mcpFailColor = isDark ? '#E57373' : '#D9534F'
  const textColor = readCssVar('--md-sys-color-on-surface-variant', isDark ? '#A8B0BD' : '#5F6368')
  const surfaceColor = readCssVar('--md-sys-color-surface', isDark ? '#1E2024' : '#FFFFFF')
  const borderColor = readCssVar('--md-sys-color-outline-variant', isDark ? '#343840' : '#E2E5EB')
  const gridColor = isDark ? 'rgba(255,255,255,0.08)' : 'rgba(15,23,42,0.07)'

  chartInstance.setOption(
    {
      animationDuration: 300,
      grid: { left: 56, right: 44, top: 32, bottom: 26 },
      legend: {
        top: 0,
        right: 4,
        itemWidth: 10,
        itemHeight: 10,
        textStyle: { color: textColor, fontSize: 12 },
        data: ['Token 用量', 'MCP 正常', 'MCP 异常'],
      },
      tooltip: {
        trigger: 'axis',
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
            `<div style="display:flex;justify-content:space-between;gap:16px;"><span>Token 用量</span><b>${numFmt.format(pt.tokens)}</b></div>`,
            `<div style="display:flex;justify-content:space-between;gap:16px;"><span>MCP 正常</span><b>${numFmt.format(pt.mcpSuccess)}</b></div>`,
            `<div style="display:flex;justify-content:space-between;gap:16px;"><span>MCP 异常</span><b style="color:${mcpFailColor}">${numFmt.format(pt.mcpFailed)}</b></div>`,
          ].join('')
        },
      },
      xAxis: {
        type: 'category',
        data: pts.map((p) => p.label),
        axisLine: { lineStyle: { color: borderColor } },
        axisTick: { show: false },
        axisLabel: { color: textColor, fontSize: 11, hideOverlap: true },
      },
      yAxis: [
        {
          type: 'value',
          name: 'Token',
          nameTextStyle: { color: textColor, fontSize: 11, align: 'right' },
          splitLine: { lineStyle: { color: gridColor, type: 'dashed' } },
          axisLabel: {
            color: textColor,
            fontSize: 11,
            formatter: (v: number) => formatTokens(v),
          },
        },
        {
          type: 'value',
          name: 'MCP',
          minInterval: 1,
          nameTextStyle: { color: textColor, fontSize: 11, align: 'left' },
          splitLine: { show: false },
          axisLabel: { color: textColor, fontSize: 11 },
        },
      ],
      series: [
        {
          name: 'MCP 正常',
          type: 'bar',
          yAxisIndex: 1,
          stack: 'mcp',
          barMaxWidth: 16,
          itemStyle: { color: mcpOkColor },
          data: pts.map((p) => p.mcpSuccess),
        },
        {
          name: 'MCP 异常',
          type: 'bar',
          yAxisIndex: 1,
          stack: 'mcp',
          barMaxWidth: 16,
          itemStyle: { color: mcpFailColor, borderRadius: [3, 3, 0, 0] },
          data: pts.map((p) => p.mcpFailed),
        },
        {
          name: 'Token 用量',
          type: 'line',
          yAxisIndex: 0,
          smooth: true,
          showSymbol: pts.length <= 14,
          symbolSize: 5,
          lineStyle: { width: 2, color: primaryColor },
          itemStyle: { color: primaryColor },
          areaStyle: {
            color: isDark ? 'rgba(147, 180, 255, 0.14)' : 'rgba(59, 89, 152, 0.10)',
          },
          data: pts.map((p) => p.tokens),
        },
      ],
    },
    true
  )
}

async function fetchAll() {
  const empNo = (props.empNo || '').trim()
  if (!props.visible || !empNo) return

  if (abortController) abortController.abort()
  abortController = new AbortController()
  const { signal } = abortController

  loadingToken.value = true
  loadingMcp.value = true
  tokenError.value = ''
  mcpError.value = ''

  const tokenTask = api
    .getAdminEmployeeAnalytics(empNo, range.value, signal)
    .then((res) => {
      tokenData.value = res.data
    })
    .catch((err: unknown) => {
      if (err instanceof DOMException && err.name === 'AbortError') return
      tokenData.value = null
      tokenError.value = err instanceof Error ? err.message : '加载 Token 统计失败'
    })
    .finally(() => {
      loadingToken.value = false
    })

  const mcpTask = getUserMcpSummary(empNo, range.value, signal)
    .then((res) => {
      mcpData.value = res
    })
    .catch((err: unknown) => {
      if (err instanceof DOMException && err.name === 'AbortError') return
      mcpData.value = null
      mcpError.value = getMcpErrorMessage(err, 'MCP 服务暂不可用，已降级仅展示 Token 画像')
    })
    .finally(() => {
      loadingMcp.value = false
    })

  await Promise.all([tokenTask, mcpTask])
  await nextTick()
  renderDualChart()
}

function goAuditLogs() {
  const empNo = (props.empNo || '').trim()
  if (!empNo) return
  emit('update:visible', false)
  void router.push({ path: '/admin/audit-logs', query: { actor_id: empNo } })
}

watch(
  () => [props.visible, props.empNo, range.value],
  ([vis]) => {
    if (vis) {
      void fetchAll()
    } else {
      if (abortController) abortController.abort()
      disposeChart()
    }
  }
)

watch(
  () => themeStore.isDark,
  () => {
    if (props.visible) {
      void nextTick(() => renderDualChart())
    }
  }
)

onBeforeUnmount(() => {
  if (abortController) abortController.abort()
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
    <div class="u360-root">
      <!-- 头部画像：左身份分层 / 右操作区单行化 -->
      <section class="u360-profile">
        <div class="u360-profile-main">
          <div class="u360-name-row">
            <h3>{{ tokenData?.employee.name || empNo }}</h3>
            <span class="mono u360-empno">{{ empNo }}</span>
            <span v-if="tokenData?.employee" class="u360-pill" :class="tokenData.employee.is_active ? 'ok' : 'err'">
              {{ tokenData.employee.is_active ? '在职' : '已停用' }}
            </span>
            <span v-if="tokenData?.employee.admin_role" class="u360-pill role">
              {{ roleLabel(tokenData.employee.admin_role) }}
            </span>
          </div>
          <p class="u360-sub">
            <span>{{ tokenData?.employee.department || '未知部门' }}</span>
            <template v-if="tokenData?.employee.job_title"> · {{ tokenData.employee.job_title }}</template>
            <span> · API Key：{{ tokenData?.token.has_token ? (tokenData.token.status === 'active' ? '启用' : tokenData.token.status) : '未申领' }}（{{ quotaLabel }}）</span>
          </p>
        </div>

        <div class="u360-header-actions">
          <div class="u360-range-group" role="group" aria-label="统计周期">
            <button
              v-for="opt in rangeOptions"
              :key="opt.value"
              type="button"
              :class="['u360-range-btn', { active: range === opt.value }]"
              @click="range = opt.value"
            >
              {{ opt.label }}
            </button>
          </div>
          <MdButton variant="tonal" :disabled="loadingToken || loadingMcp" @click="fetchAll">
            <RefreshCw :size="14" :class="{ spinning: loadingToken || loadingMcp }" />
            <span>刷新</span>
          </MdButton>
          <MdButton v-if="authStore.canViewAuditLogs" variant="outlined" @click="goAuditLogs">
            <ShieldCheck :size="14" />
            <span>安全审计日志</span>
            <ExternalLink :size="12" />
          </MdButton>
        </div>
      </section>

      <div v-if="tokenError" class="u360-notice err">
        <AlertTriangle :size="15" />
        <span>{{ tokenError }}</span>
      </div>

      <!-- 4 个核心指标卡 -->
      <section class="u360-kpi-grid">
        <div class="u360-kpi">
          <span class="kpi-label">期间 Token 总量</span>
          <strong class="kpi-val">{{ loadingToken ? '—' : formatTokens(tokenData?.summary.total_tokens ?? 0) }}</strong>
          <small>{{ numFmt.format(tokenData?.summary.request_count ?? 0) }} 次请求</small>
        </div>
        <div class="u360-kpi">
          <span class="kpi-label">MCP 调用次数</span>
          <strong class="kpi-val">{{ loadingMcp ? '—' : (mcpError ? 'N/A' : numFmt.format(mcpData?.summary.total_calls ?? 0)) }}</strong>
          <small>{{ mcpError ? 'MCP 暂不可用' : `${mcpData?.summary.distinct_tools ?? 0} 个工具` }}</small>
        </div>
        <div class="u360-kpi">
          <span class="kpi-label">MCP 异常 / 被拒</span>
          <strong class="kpi-val" :class="{ danger: (mcpData?.summary.failed_calls ?? 0) > 0 }">
            {{ loadingMcp ? '—' : (mcpError ? 'N/A' : numFmt.format(mcpData?.summary.failed_calls ?? 0)) }}
          </strong>
          <small>{{ mcpError ? '降级跳过' : `被拒 ${numFmt.format(mcpData?.summary.rejected_calls ?? 0)} 次` }}</small>
        </div>
        <div class="u360-kpi">
          <span class="kpi-label">高危工具 (L2/L3)</span>
          <strong class="kpi-val" :class="{ warn: (mcpData?.summary.high_risk_calls ?? 0) > 0 }">
            {{ loadingMcp ? '—' : (mcpError ? 'N/A' : numFmt.format(mcpData?.summary.high_risk_calls ?? 0)) }}
          </strong>
          <small>{{ mcpError ? '降级跳过' : `平均耗时 ${mcpData?.summary.avg_latency_ms ?? 0} ms` }}</small>
        </div>
      </section>

      <div v-if="mcpError" class="u360-notice warn">
        <AlertTriangle :size="15" />
        <span>{{ mcpError }}</span>
      </div>

      <!-- ECharts 6 双 Y 轴日趋势图 -->
      <section class="u360-card">
        <h4>Token 与 MCP 日趋势对比</h4>
        <div v-if="!mergedTrend.length" class="u360-empty">暂无趋势数据</div>
        <div v-else ref="chartEl" class="u360-echart" />
      </section>

      <!-- 两栏明细：align-items: start 避免空态被拉高 -->
      <section class="u360-split">
        <div class="u360-card">
          <h4>模型 Token 消耗占比</h4>
          <div v-if="!tokenData?.model_breakdown.length" class="u360-empty-compact">
            期间暂无 Token 调用记录
          </div>
          <ul v-else class="rank-list">
            <li v-for="m in tokenData.model_breakdown" :key="m.model_name">
              <div class="rank-row-top">
                <span class="mono truncate" :title="m.model_name">{{ m.model_name }}</span>
                <span class="mono strong">{{ formatTokens(m.total_tokens) }} ({{ m.share_pct }}%)</span>
              </div>
              <div class="share-track">
                <div class="share-fill" :style="{ width: `${Math.min(m.share_pct, 100)}%` }" />
              </div>
              <small>{{ numFmt.format(m.request_count) }} 次请求</small>
            </li>
          </ul>
        </div>

        <div class="u360-card">
          <h4>最常用 MCP 工具 Top 10</h4>
          <div v-if="mcpError" class="u360-empty-compact">MCP 数据暂不可用</div>
          <div v-else-if="!mcpData?.top_tools.length" class="u360-empty-compact">期间暂无 MCP 调用</div>
          <ul v-else class="rank-list">
            <li v-for="t in mcpData.top_tools" :key="`${t.service_id}:${t.tool_name}`">
              <div class="rank-row-top">
                <span class="truncate" :title="`${t.service_id} / ${t.tool_name}`">
                  <strong>{{ t.tool_name }}</strong>
                  <small class="svc-sub"> · {{ t.service_id }}</small>
                </span>
                <span v-if="t.risk_level" class="risk-badge" :class="riskTone(t.risk_level)">
                  {{ t.risk_level }}
                </span>
              </div>
              <small class="tool-meta">
                调用 {{ numFmt.format(t.total_calls) }} 次
                <template v-if="t.failed_calls > 0">
                  · <span class="err-inline">异常 {{ t.failed_calls }}</span>
                </template>
                · 耗时 {{ t.avg_latency_ms }} ms
              </small>
            </li>
          </ul>
        </div>
      </section>

      <!-- 近期异常 / 被拒记录 + 最近活跃 IP -->
      <section class="u360-card">
        <div class="card-head">
          <h4>近期 MCP 异常 / 被拒记录</h4>
          <div v-if="mcpData?.summary.recent_ips?.length" class="ip-chips">
            <span class="ip-label">近期 IP：</span>
            <span v-for="ip in mcpData.summary.recent_ips" :key="ip" class="ip-chip mono">{{ ip }}</span>
          </div>
        </div>
        <div v-if="mcpError" class="u360-empty-compact">MCP 服务暂不可用</div>
        <div v-else-if="!mcpData?.recent_anomalies.length" class="u360-empty-compact">期间无异常或被拒记录</div>
        <div v-else class="anomaly-table-wrap">
          <table class="anomaly-table">
            <thead>
              <tr>
                <th>时间</th>
                <th>工具</th>
                <th>状态</th>
                <th>提问摘要</th>
                <th class="num">耗时</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="a in mcpData.recent_anomalies" :key="a.id">
                <td class="mono nowrap">{{ formatBeijingTime(a.timestamp) }}</td>
                <td class="nowrap">
                  <span>{{ a.tool_name }}</span>
                  <span v-if="a.risk_level" class="risk-badge sm" :class="riskTone(a.risk_level)">{{ a.risk_level }}</span>
                </td>
                <td class="status-cell">
                  <span class="status-err" :title="a.result_status">{{ a.result_status }}</span>
                </td>
                <td class="q-cell" :title="a.user_question">{{ a.user_question || '-' }}</td>
                <td class="mono nowrap num">{{ a.duration_ms }} ms</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>
  </MdDrawer>
</template>

<style scoped>
.u360-root {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding-bottom: 16px;
}

.u360-profile {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px 16px;
  padding: 14px 16px;
  border-radius: 12px;
  background: var(--md-sys-color-surface-container-low);
  border: 1px solid var(--md-sys-color-outline-variant);
}

.u360-profile-main {
  min-width: 0;
  flex: 1 1 320px;
}

.u360-name-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.u360-name-row h3 {
  margin: 0;
  font-size: 18px;
  color: var(--md-sys-color-on-surface);
}

.u360-empno {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.u360-sub {
  margin: 5px 0 0;
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.u360-pill {
  font-size: 11px;
  font-weight: 600;
  padding: 1px 8px;
  border-radius: 999px;
  white-space: nowrap;
}

.u360-pill.ok {
  background: color-mix(in srgb, #10b981 12%, transparent);
  color: #059669;
}

.u360-pill.err {
  background: color-mix(in srgb, #d9534f 12%, transparent);
  color: #b42318;
}

.u360-pill.role {
  background: color-mix(in srgb, var(--md-sys-color-primary) 12%, transparent);
  color: var(--md-sys-color-primary);
}

.u360-header-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.u360-range-group {
  display: inline-flex;
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: 8px;
  overflow: hidden;
  background: var(--md-sys-color-surface);
}

.u360-range-btn {
  padding: 6px 10px;
  font-size: 12px;
  border: 0;
  background: transparent;
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
  white-space: nowrap;
}

.u360-range-btn.active {
  background: var(--md-sys-color-primary);
  color: var(--md-sys-color-on-primary);
  font-weight: 600;
}

.u360-notice {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 10px;
  font-size: 12px;
}

.u360-notice.warn {
  background: color-mix(in srgb, #d97706 12%, transparent);
  color: #b45309;
}

.u360-notice.err {
  background: color-mix(in srgb, #d9534f 12%, transparent);
  color: #b42318;
}

.u360-kpi-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}

.u360-kpi {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface);
}

.kpi-label {
  font-size: 11px;
  white-space: nowrap;
  color: var(--md-sys-color-on-surface-variant);
}

.kpi-val {
  font-size: 20px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  color: var(--md-sys-color-on-surface);
}

.kpi-val.danger { color: #d9534f; }
.kpi-val.warn { color: #b45309; }

.u360-kpi small {
  font-size: 11px;
  white-space: nowrap;
  color: var(--md-sys-color-on-surface-variant);
}

.u360-card {
  padding: 14px 16px;
  border-radius: 12px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface);
}

.u360-card h4 {
  margin: 0 0 10px;
  font-size: 14px;
  color: var(--md-sys-color-on-surface);
}

.card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}

.card-head h4 {
  margin: 0;
}

.u360-echart {
  width: 100%;
  height: 240px;
}

.u360-split {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  align-items: start;
}

.rank-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.rank-row-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  font-size: 12px;
}

.truncate {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.strong {
  font-weight: 600;
  white-space: nowrap;
}

.share-track {
  height: 4px;
  border-radius: 999px;
  background: var(--md-sys-color-surface-container-high);
  margin: 4px 0 2px;
  overflow: hidden;
}

.share-fill {
  height: 100%;
  background: var(--md-sys-color-primary);
  border-radius: 999px;
}

.svc-sub,
.tool-meta {
  font-size: 11px;
  color: var(--md-sys-color-on-surface-variant);
}

.err-inline {
  color: #d9534f;
  font-weight: 600;
}

.risk-badge {
  display: inline-block;
  padding: 1px 6px;
  border-radius: 6px;
  font-size: 10px;
  font-weight: 700;
  white-space: nowrap;
}

.risk-badge.sm {
  margin-left: 4px;
}

.risk-l0 { background: var(--md-sys-color-surface-container-high); color: var(--md-sys-color-on-surface-variant); }
.risk-l1 { background: color-mix(in srgb, #0284c7 12%, transparent); color: #0284c7; }
.risk-l2 { background: color-mix(in srgb, #d97706 14%, transparent); color: #b45309; }
.risk-l3 { background: color-mix(in srgb, #d9534f 14%, transparent); color: #b42318; }

.ip-chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
}

.ip-label {
  font-size: 11px;
  color: var(--md-sys-color-on-surface-variant);
}

.ip-chip {
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 6px;
  background: var(--md-sys-color-surface-container-high);
}

.anomaly-table-wrap {
  overflow-x: auto;
}

.anomaly-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.anomaly-table th,
.anomaly-table td {
  padding: 8px 10px;
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
  text-align: left;
  vertical-align: top;
}

.anomaly-table th {
  font-weight: 600;
  white-space: nowrap;
  color: var(--md-sys-color-on-surface-variant);
}

.anomaly-table .num {
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.status-cell {
  max-width: 240px;
}

.status-err {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  color: #b42318;
  font-weight: 500;
  word-break: break-word;
}

.q-cell {
  min-width: 160px;
  max-width: 280px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.nowrap {
  white-space: nowrap;
}

.u360-empty {
  padding: 28px 8px;
  text-align: center;
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.u360-empty-compact {
  min-height: 160px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}

.spinning {
  animation: u360-spin 1s linear infinite;
}

@keyframes u360-spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

@media (max-width: 720px) {
  .u360-kpi-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .u360-split {
    grid-template-columns: 1fr;
  }
}
</style>
