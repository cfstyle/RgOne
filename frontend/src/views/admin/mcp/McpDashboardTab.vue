<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  Layers,
  PlayCircle,
  Plus,
  RefreshCw,
  Users,
  Wrench,
} from 'lucide-vue-next'
import MdButton from '@/components/m3/MdButton.vue'
import MdCard from '@/components/m3/MdCard.vue'
import { init as initChart } from '@/components/workbench/usageCharts'
import EmployeeAnalyticsDrawer from '@/views/admin/EmployeeAnalyticsDrawer.vue'
import ToolAnalyticsDrawer from '@/views/admin/ToolAnalyticsDrawer.vue'
import { api, type McpDepartmentRankingItem, type McpDepartmentRankingResponse } from '@/api'
import {
  getDashboardSummary,
  getMcpAnalytics,
  getMcpErrorMessage,
  getServices,
  isMcpEngineUnavailable,
} from '@/api/mcp'
import { useThemeStore } from '@/stores/theme'
import { formatBeijingTime } from '@/utils/datetime'
import type {
  DashboardSummary,
  McpAnalyticsRange,
  McpAnalyticsResponse,
  McpService,
} from '@/types/mcp'

export type McpAdminTabKey =
  | 'dashboard'
  | 'servers'
  | 'tools'
  | 'debug'
  | 'permissions'
  | 'audit'
  | 'system'

const emit = defineEmits<{
  (e: 'navigate', payload: { tab: McpAdminTabKey; action?: string; serviceId?: string; status?: string }): void
  (e: 'engine-error', message: string): void
}>()

const themeStore = useThemeStore()

const rangeOptions: Array<{ value: McpAnalyticsRange; label: string }> = [
  { value: 'today', label: '今日' },
  { value: '7d', label: '近 7 天' },
  { value: '30d', label: '近 30 天' },
]

const range = ref<McpAnalyticsRange>('7d')
const loading = ref(true)
const analytics = ref<McpAnalyticsResponse | null>(null)
const summary = ref<DashboardSummary | null>(null)
const services = ref<McpService[]>([])
const nameMap = ref<Record<string, string>>({})

const drawerVisible = ref(false)
const drawerEmpNo = ref('')

const toolDrawerVisible = ref(false)
const toolDrawerServiceId = ref('')
const toolDrawerToolName = ref('')
const rankTab = ref<'tools' | 'users' | 'departments'>('tools')

const deptRanking = ref<McpDepartmentRankingResponse | null>(null)
const deptLoading = ref(false)
const deptError = ref('')
const expandedDepts = ref<Set<string>>(new Set())

const maxDeptCalls = computed(() =>
  Math.max(...(deptRanking.value?.departments || []).map((d) => d.total_calls), 1)
)

function toggleDeptExpand(department: string) {
  const next = new Set(expandedDepts.value)
  if (next.has(department)) {
    next.delete(department)
  } else {
    next.add(department)
  }
  expandedDepts.value = next
}

function isDeptExpanded(department: string): boolean {
  return expandedDepts.value.has(department)
}

function deptBarWidth(calls: number): string {
  if (calls <= 0) return '0%'
  return `${Math.max(Math.round((calls / maxDeptCalls.value) * 100), 4)}%`
}

function adoptionTone(rate: number | null): string {
  if (rate === null) return 'muted'
  if (rate >= 60) return 'adopt-high'
  if (rate >= 25) return 'adopt-mid'
  return 'adopt-low'
}

function isOtherDept(dept: McpDepartmentRankingItem): boolean {
  return dept.total_employees === 0 && dept.department === '其他 / 系统账号'
}

function openToolDrawer(serviceId: string, toolName: string) {
  if (!serviceId || !toolName) return
  toolDrawerServiceId.value = serviceId
  toolDrawerToolName.value = toolName
  toolDrawerVisible.value = true
}

function handleSwitchToEmployee(empNo: string) {
  toolDrawerVisible.value = false
  openEmployeeDrawer(empNo)
}

const trendChartEl = ref<HTMLElement | null>(null)
let chartInstance: ReturnType<typeof initChart> | null = null
let resizeObserver: ResizeObserver | null = null
let abortController: AbortController | null = null

const numFmt = new Intl.NumberFormat('zh-CN')

function readCssVar(name: string, fallback: string): string {
  if (typeof document === 'undefined') return fallback
  const val = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  return val || fallback
}

function displayName(empNo: string): string {
  return nameMap.value[empNo] || empNo
}

const serviceNameMap = computed(() => {
  const m = new Map<string, string>()
  for (const s of services.value) {
    m.set(s.id, s.name || s.id)
  }
  return m
})

function serviceLabel(serviceId: string): string {
  return serviceNameMap.value.get(serviceId) || serviceId
}

function riskTone(level?: string): string {
  const lv = (level || '').toUpperCase()
  if (lv === 'L3') return 'risk-l3'
  if (lv === 'L2') return 'risk-l2'
  if (lv === 'L1') return 'risk-l1'
  return 'risk-l0'
}

const totalAnomalyCount = computed(() => analytics.value?.summary.failed_calls ?? 0)

const errorTotal = computed(() =>
  Math.max((analytics.value?.error_breakdown || []).reduce((sum, item) => sum + item.count, 0), 1)
)

function renderTrendChart() {
  if (!trendChartEl.value) return
  if (!chartInstance) {
    chartInstance = initChart(trendChartEl.value)
  }

  const points = analytics.value?.daily_trend || []
  const dates = points.map((p) => p.date.slice(5))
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
        axisPointer: { type: 'shadow', shadowStyle: { color: isDark ? 'rgba(255,255,255,0.04)' : 'rgba(15,23,42,0.04)' } },
        backgroundColor: surfaceColor,
        borderColor,
        borderWidth: 1,
        textStyle: { color: readCssVar('--md-sys-color-on-surface', isDark ? '#E6E9EE' : '#1F2329'), fontSize: 12 },
        formatter(params: unknown) {
          const list = Array.isArray(params) ? params : []
          const idx = (list[0] as { dataIndex?: number } | undefined)?.dataIndex ?? 0
          const pt = points[idx]
          if (!pt) return ''
          const rate = pt.total_calls > 0 ? ((pt.success_calls / pt.total_calls) * 100).toFixed(1) : '0.0'
          return [
            `<div style="font-weight:600;margin-bottom:6px;">${pt.date}</div>`,
            `<div style="display:flex;justify-content:space-between;gap:16px;"><span>正常调用</span><b>${numFmt.format(pt.success_calls)}</b></div>`,
            `<div style="display:flex;justify-content:space-between;gap:16px;"><span>异常合计</span><b style="color:${errorColor}">${numFmt.format(pt.failed_calls)}</b></div>`,
            `<div style="display:flex;justify-content:space-between;gap:16px;"><span>其中被拒</span><b>${numFmt.format(pt.rejected_calls)}</b></div>`,
            `<div style="display:flex;justify-content:space-between;gap:16px;margin-top:4px;padding-top:4px;border-top:1px solid ${borderColor}"><span>成功率</span><b>${rate}%</b></div>`,
          ].join('')
        },
      },
      xAxis: {
        type: 'category',
        data: dates,
        axisLine: { lineStyle: { color: borderColor } },
        axisTick: { show: false },
        axisLabel: { color: textColor, fontSize: 11, hideOverlap: true },
      },
      yAxis: {
        type: 'value',
        minInterval: 1,
        splitLine: { lineStyle: { color: gridColor, type: 'dashed' } },
        axisLabel: { color: textColor, fontSize: 11 },
      },
      series: [
        {
          name: '正常调用',
          type: 'bar',
          stack: 'calls',
          barMaxWidth: 26,
          itemStyle: {
            color: primaryColor,
            opacity: isDark ? 0.85 : 0.88,
            borderRadius: [0, 0, 0, 0],
          },
          data: points.map((p) => p.success_calls),
        },
        {
          name: '异常/被拒',
          type: 'bar',
          stack: 'calls',
          barMaxWidth: 26,
          itemStyle: {
            color: errorColor,
            opacity: 0.9,
            borderRadius: [3, 3, 0, 0],
          },
          data: points.map((p) => p.failed_calls),
        },
      ],
    },
    true
  )
}

function openEmployeeDrawer(empNo: string) {
  if (!empNo) return
  drawerEmpNo.value = empNo
  drawerVisible.value = true
}

function goAuditByStatus(status: string) {
  emit('navigate', { tab: 'audit', status })
}

function setRange(next: McpAnalyticsRange) {
  if (range.value === next) return
  range.value = next
  void loadData()
}

async function loadData() {
  if (abortController) abortController.abort()
  abortController = new AbortController()
  const { signal } = abortController

  loading.value = true
  deptLoading.value = true
  deptError.value = ''
  try {
    const [anaRes, sumRes, svcRes, mapRes, deptRes] = await Promise.all([
      getMcpAnalytics(range.value, 20, signal),
      getDashboardSummary(signal).catch(() => null),
      getServices(undefined, signal).catch(() => []),
      api.getAdminEmployeeNameMap(signal).catch(() => ({})),
      api
        .getAdminMcpDepartmentRanking(range.value, signal)
        .then((res) => ({ ok: true as const, data: res.data }))
        .catch((err: unknown) => {
          if (err instanceof DOMException && err.name === 'AbortError') throw err
          return { ok: false as const, error: getMcpErrorMessage(err, '获取部门用量排行失败') }
        }),
    ])
    analytics.value = anaRes
    if (sumRes) summary.value = sumRes
    services.value = svcRes
    nameMap.value = mapRes || {}
    if (deptRes.ok) {
      deptRanking.value = deptRes.data
      deptError.value = ''
    } else {
      deptRanking.value = null
      deptError.value = deptRes.error
    }
    await nextTick()
    renderTrendChart()
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === 'AbortError') return
    const msg = getMcpErrorMessage(err, '获取 MCP 全景指标失败')
    if (isMcpEngineUnavailable(err)) {
      emit('engine-error', msg)
    }
  } finally {
    loading.value = false
    deptLoading.value = false
  }
}

watch(
  () => themeStore.isDark,
  () => {
    void nextTick(() => renderTrendChart())
  }
)

onMounted(() => {
  if (trendChartEl.value && typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(() => {
      chartInstance?.resize()
    })
    resizeObserver.observe(trendChartEl.value)
  }
  void loadData()
})

onBeforeUnmount(() => {
  if (abortController) abortController.abort()
  resizeObserver?.disconnect()
  resizeObserver = null
  chartInstance?.dispose()
  chartInstance = null
})
</script>

<template>
  <div class="mcp-dashboard">
    <div class="tab-toolbar">
      <div>
        <h2 class="tab-title">MCP 工具全景看板</h2>
        <p class="tab-subtitle">按北京时间聚合工具调用热度、活跃人员与异常状态分布，支持下钻单员工全景画像</p>
      </div>
      <div class="toolbar-btns">
        <div class="range-group" role="group" aria-label="统计周期">
          <button
            v-for="opt in rangeOptions"
            :key="opt.value"
            type="button"
            :class="['range-btn', { active: range === opt.value }]"
            @click="setRange(opt.value)"
          >
            {{ opt.label }}
          </button>
        </div>
        <MdButton variant="tonal" :disabled="loading" @click="loadData">
          <RefreshCw :size="15" :class="{ 'is-spinning': loading }" />
          <span>刷新指标</span>
        </MdButton>
        <MdButton variant="filled" @click="emit('navigate', { tab: 'servers', action: 'register' })">
          <Plus :size="15" />
          <span>注册 MCP 服务</span>
        </MdButton>
      </div>
    </div>

    <!-- 6 个 KPI 卡片（对齐 AdminDashboardView 竖向两段式规范） -->
    <div class="kpi-grid-6">
      <div class="kpi-elevated-card studio-elevated-card">
        <div class="kpi-card-top">
          <div class="kpi-icon-base"><Activity :size="19" /></div>
          <span class="status-pill neutral">{{ range === 'today' ? '今日' : range === '7d' ? '近 7 天' : '近 30 天' }}</span>
        </div>
        <div class="kpi-card-bottom">
          <span class="kpi-label">总调用次数</span>
          <div class="kpi-number-row">
            <span class="kpi-number tabular-nums">{{ loading ? '—' : numFmt.format(analytics?.summary.total_calls ?? 0) }}</span>
            <span class="kpi-unit">次</span>
          </div>
        </div>
      </div>

      <div class="kpi-elevated-card studio-elevated-card">
        <div class="kpi-card-top">
          <div class="kpi-icon-base"><Users :size="19" /></div>
          <span class="status-pill neutral">独立工号</span>
        </div>
        <div class="kpi-card-bottom">
          <span class="kpi-label">活跃人数</span>
          <div class="kpi-number-row">
            <span class="kpi-number tabular-nums">{{ loading ? '—' : numFmt.format(analytics?.summary.active_users ?? 0) }}</span>
            <span class="kpi-unit">人</span>
          </div>
        </div>
      </div>

      <div class="kpi-elevated-card studio-elevated-card">
        <div class="kpi-card-top">
          <div class="kpi-icon-base"><Wrench :size="19" /></div>
          <span class="status-pill neutral">共 {{ summary?.tools_total ?? 0 }} 个</span>
        </div>
        <div class="kpi-card-bottom">
          <span class="kpi-label">活跃工具数</span>
          <div class="kpi-number-row">
            <span class="kpi-number tabular-nums">{{ loading ? '—' : numFmt.format(analytics?.summary.active_tools ?? 0) }}</span>
            <span class="kpi-unit">个</span>
          </div>
        </div>
      </div>

      <div class="kpi-elevated-card studio-elevated-card">
        <div class="kpi-card-top">
          <div class="kpi-icon-base"><CheckCircle2 :size="19" /></div>
          <span class="status-pill success">正常 {{ loading ? '—' : numFmt.format(analytics?.summary.success_calls ?? 0) }}</span>
        </div>
        <div class="kpi-card-bottom">
          <span class="kpi-label">调用成功率</span>
          <div class="kpi-number-row">
            <span class="kpi-number tabular-nums">{{ loading ? '—' : `${analytics?.summary.success_rate ?? 0}` }}</span>
            <span class="kpi-unit">%</span>
          </div>
        </div>
      </div>

      <div class="kpi-elevated-card studio-elevated-card">
        <div class="kpi-card-top">
          <div class="kpi-icon-base"><AlertTriangle :size="19" /></div>
          <span class="status-pill" :class="(analytics?.summary.rejected_calls ?? 0) > 0 ? 'danger' : 'neutral'">
            被拒 {{ loading ? '—' : numFmt.format(analytics?.summary.rejected_calls ?? 0) }}
          </span>
        </div>
        <div class="kpi-card-bottom">
          <span class="kpi-label">失败 / 异常次数</span>
          <div class="kpi-number-row">
            <span class="kpi-number tabular-nums" :class="{ 'val-error': totalAnomalyCount > 0 }">
              {{ loading ? '—' : numFmt.format(totalAnomalyCount) }}
            </span>
            <span class="kpi-unit">次</span>
          </div>
        </div>
      </div>

      <div class="kpi-elevated-card studio-elevated-card">
        <div class="kpi-card-top">
          <div class="kpi-icon-base"><Clock :size="19" /></div>
          <span class="status-pill neutral">平均延迟</span>
        </div>
        <div class="kpi-card-bottom">
          <span class="kpi-label">平均响应耗时</span>
          <div class="kpi-number-row">
            <span class="kpi-number tabular-nums">{{ loading ? '—' : `${analytics?.summary.avg_latency_ms ?? 0}` }}</span>
            <span class="kpi-unit">ms</span>
          </div>
        </div>
      </div>
    </div>

    <!-- ECharts 6 趋势图 + 异常状态进度条列表 -->
    <div class="dashboard-split">
      <MdCard variant="elevated">
        <div class="panel-header">
          <div>
            <h3>每日调用与异常趋势</h3>
            <p class="panel-sub">悬停柱体查看正常、异常、被拒与成功率明细</p>
          </div>
        </div>
        <div ref="trendChartEl" class="echart-box" />
      </MdCard>

      <MdCard variant="elevated" class="side-panel">
        <div class="panel-header">
          <div>
            <h3>异常状态分布</h3>
            <p class="panel-sub">点击任一行直达「调用审计」并自动筛选</p>
          </div>
        </div>
        <div v-if="!analytics?.error_breakdown?.length" class="empty-inline">
          当前周期无异常状态记录
        </div>
        <div v-else class="error-list">
          <button
            v-for="item in analytics.error_breakdown"
            :key="item.status"
            type="button"
            class="error-row"
            :title="item.status"
            @click="goAuditByStatus(item.status)"
          >
            <div class="error-row-top">
              <span class="error-label mono">{{ item.status }}</span>
              <span class="error-count mono">{{ numFmt.format(item.count) }}</span>
            </div>
            <div class="error-track">
              <div
                class="error-fill"
                :style="{ width: `${Math.max(Math.round((item.count / errorTotal) * 100), 4)}%` }"
              />
            </div>
          </button>
        </div>

        <div class="quick-divider" />
        <div class="quick-actions-grid">
          <button type="button" class="quick-btn" @click="emit('navigate', { tab: 'debug' })">
            <PlayCircle :size="15" /><span>在线调试</span>
          </button>
          <button type="button" class="quick-btn" @click="emit('navigate', { tab: 'tools' })">
            <Layers :size="15" /><span>风险策略</span>
          </button>
        </div>
      </MdCard>
    </div>

    <!-- 合并排行榜卡片：热门工具 / 活跃人员 / 部门用量 Tab 切换 -->
    <MdCard variant="elevated">
      <div class="panel-header rank-panel-header">
        <div class="rank-tabs" role="tablist" aria-label="排行榜切换">
          <button
            type="button"
            role="tab"
            :aria-selected="rankTab === 'tools'"
            :class="['rank-tab-btn', { active: rankTab === 'tools' }]"
            @click="rankTab = 'tools'"
          >
            热门工具排行
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="rankTab === 'users'"
            :class="['rank-tab-btn', { active: rankTab === 'users' }]"
            @click="rankTab = 'users'"
          >
            活跃人员排行
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="rankTab === 'departments'"
            :class="['rank-tab-btn', { active: rankTab === 'departments' }]"
            @click="rankTab = 'departments'"
          >
            部门用量排行
          </button>
        </div>
        <p class="panel-sub">
          {{
            rankTab === 'tools'
              ? '点击工具名或「工具全景」下钻调用与人员分布'
              : rankTab === 'users'
                ? '点击整行或「全景」按钮查看员工 Token + MCP 联动画像'
                : '点击任意部门行展开活跃员工明细，点击员工姓名直达 360° 全景画像'
          }}
        </p>
      </div>

      <div v-if="rankTab === 'tools'" class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>服务</th>
              <th>工具名</th>
              <th>风险等级</th>
              <th class="num">调用次数</th>
              <th class="num">活跃人数</th>
              <th class="num">成功率</th>
              <th class="num">平均耗时</th>
              <th>主要使用人</th>
              <th style="text-align: right">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!loading && !(analytics?.top_tools?.length)">
              <td colspan="9" class="empty-cell">当前周期暂无工具调用记录</td>
            </tr>
            <tr v-for="t in analytics?.top_tools || []" :key="`${t.service_id}:${t.tool_name}`">
              <td class="nowrap">{{ serviceLabel(t.service_id) }}</td>
              <td class="mono strong nowrap">
                <button
                  type="button"
                  class="tool-name-link"
                  @click="openToolDrawer(t.service_id, t.tool_name)"
                >
                  {{ t.tool_name }}
                </button>
              </td>
              <td class="nowrap">
                <span v-if="t.risk_level" class="risk-badge" :class="riskTone(t.risk_level)">{{ t.risk_level }}</span>
                <span v-else class="muted">-</span>
              </td>
              <td class="num mono strong">{{ numFmt.format(t.total_calls) }}</td>
              <td class="num mono">{{ numFmt.format(t.unique_users) }}</td>
              <td class="num mono">{{ t.success_rate }}%</td>
              <td class="num mono">{{ t.avg_latency_ms }} ms</td>
              <td>
                <div class="user-chips">
                  <button
                    v-for="u in t.top_users"
                    :key="u.user_id"
                    type="button"
                    class="user-chip"
                    :title="`查看 ${displayName(u.user_id)} (${u.user_id}) 全景画像`"
                    @click="openEmployeeDrawer(u.user_id)"
                  >
                    {{ displayName(u.user_id) }} <span>{{ u.calls }}</span>
                  </button>
                </div>
              </td>
              <td style="text-align: right">
                <button
                  type="button"
                  class="u360-btn"
                  @click="openToolDrawer(t.service_id, t.tool_name)"
                >
                  <BarChart3 :size="13" />
                  <span>工具全景</span>
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-else-if="rankTab === 'users'" class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>员工（工号）</th>
              <th class="num">调用次数</th>
              <th class="num">使用工具数</th>
              <th class="num">异常/被拒</th>
              <th>最近活跃时间</th>
              <th style="text-align: right">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!loading && !(analytics?.top_users?.length)">
              <td colspan="6" class="empty-cell">当前周期暂无活跃人员数据</td>
            </tr>
            <tr
              v-for="u in analytics?.top_users || []"
              :key="u.user_id"
              class="clickable-row"
              @click="openEmployeeDrawer(u.user_id)"
            >
              <td class="nowrap">
                <strong>{{ displayName(u.user_id) }}</strong>
                <span class="mono muted"> ({{ u.user_id }})</span>
              </td>
              <td class="num mono strong">{{ numFmt.format(u.total_calls) }}</td>
              <td class="num mono">{{ numFmt.format(u.distinct_tools) }}</td>
              <td class="num mono">
                <span :class="{ 'err-num': u.failed_calls > 0 }">{{ u.failed_calls }}</span>
                <span class="muted"> / {{ u.rejected_calls }}</span>
              </td>
              <td class="mono nowrap">{{ u.last_called_at ? formatBeijingTime(u.last_called_at) : '-' }}</td>
              <td style="text-align: right">
                <button
                  type="button"
                  class="u360-btn"
                  @click.stop="openEmployeeDrawer(u.user_id)"
                >
                  <BarChart3 :size="13" />
                  <span>全景</span>
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-else class="table-scroll">
        <div v-if="deptError && !deptLoading" class="dept-error-banner">
          <AlertTriangle :size="15" />
          <span>{{ deptError }}</span>
          <button type="button" class="dept-retry-btn" @click="loadData">重试</button>
        </div>
        <table v-else class="data-table dept-data-table">
          <thead>
            <tr>
              <th style="width: 58px">排名</th>
              <th>部门名称</th>
              <th style="min-width: 190px">总调用次数</th>
              <th class="num">活跃 / 总人数</th>
              <th class="num">部门渗透率</th>
              <th class="num">人均调用</th>
              <th class="num">成功率</th>
              <th class="num">异常/被拒</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!deptLoading && !(deptRanking?.departments?.length)">
              <td colspan="8" class="empty-cell">当前周期暂无部门用量统计数据</td>
            </tr>
            <template v-for="(dept, idx) in deptRanking?.departments || []" :key="dept.department">
              <tr
                class="clickable-row dept-row"
                :class="{ expanded: isDeptExpanded(dept.department) }"
                :aria-expanded="isDeptExpanded(dept.department)"
                @click="toggleDeptExpand(dept.department)"
              >
                <td class="mono muted nowrap">
                  <span class="dept-rank-num" :class="{ top3: idx < 3 && dept.total_calls > 0 }">{{ idx + 1 }}</span>
                </td>
                <td class="nowrap">
                  <div class="dept-name-cell">
                    <component
                      :is="isDeptExpanded(dept.department) ? ChevronDown : ChevronRight"
                      :size="15"
                      class="dept-chevron"
                    />
                    <strong>{{ dept.department }}</strong>
                    <span v-if="isOtherDept(dept)" class="dept-tag-other">未匹配白名单</span>
                  </div>
                </td>
                <td>
                  <div class="dept-calls-cell">
                    <span class="mono strong tabular-nums dept-calls-val">{{ numFmt.format(dept.total_calls) }}</span>
                    <div class="dept-calls-track">
                      <div class="dept-calls-fill" :style="{ width: deptBarWidth(dept.total_calls) }" />
                    </div>
                  </div>
                </td>
                <td class="num mono">
                  <strong>{{ numFmt.format(dept.active_users) }}</strong>
                  <span class="muted"> / {{ dept.total_employees > 0 ? numFmt.format(dept.total_employees) : '-' }} 人</span>
                </td>
                <td class="num mono">
                  <span v-if="dept.adoption_rate !== null" class="adoption-pill" :class="adoptionTone(dept.adoption_rate)">
                    {{ dept.adoption_rate.toFixed(1) }}%
                  </span>
                  <span v-else class="muted">-</span>
                </td>
                <td class="num mono">
                  {{ dept.active_users > 0 ? `${dept.avg_calls_per_user.toFixed(1)} 次` : '-' }}
                </td>
                <td class="num mono">
                  {{ dept.total_calls > 0 ? `${dept.success_rate.toFixed(1)}%` : '-' }}
                </td>
                <td class="num mono">
                  <span :class="{ 'err-num': dept.failed_calls > 0 }">{{ numFmt.format(dept.failed_calls) }}</span>
                  <span class="muted"> / {{ numFmt.format(dept.rejected_calls) }}</span>
                </td>
              </tr>
              <tr v-if="isDeptExpanded(dept.department)" class="dept-expand-row">
                <td colspan="8" class="dept-expand-cell">
                  <div v-if="!dept.users.length" class="dept-expand-empty">
                    当前周期该部门暂无活跃调用员工
                  </div>
                  <div v-else class="dept-users-panel">
                    <span class="dept-users-label">活跃员工（{{ dept.users.length }} 人，按调用降序）：</span>
                    <div class="dept-user-chips">
                      <button
                        v-for="u in dept.users"
                        :key="u.emp_no"
                        type="button"
                        class="dept-user-chip"
                        :title="`查看 ${u.name} (${u.emp_no}) 360° 全景画像`"
                        @click.stop="openEmployeeDrawer(u.emp_no)"
                      >
                        <strong class="dept-user-name">{{ u.name }}</strong>
                        <span class="mono dept-user-calls">{{ numFmt.format(u.total_calls) }}次</span>
                        <span v-if="u.failed_calls > 0" class="mono dept-user-err">异常{{ u.failed_calls }}</span>
                      </button>
                    </div>
                  </div>
                </td>
              </tr>
            </template>
          </tbody>
        </table>
      </div>
    </MdCard>

    <EmployeeAnalyticsDrawer
      v-model:visible="drawerVisible"
      :emp-no="drawerEmpNo"
    />

    <ToolAnalyticsDrawer
      v-model:visible="toolDrawerVisible"
      :service-id="toolDrawerServiceId"
      :tool-name="toolDrawerToolName"
      :service-name="serviceLabel(toolDrawerServiceId)"
      @open-employee="handleSwitchToEmployee"
    />
  </div>
</template>

<style scoped>
.mcp-dashboard {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.tab-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 12px;
}

.tab-title {
  margin: 0;
  font-size: 20px;
  font-weight: 700;
  color: var(--md-sys-color-on-surface);
}

.tab-subtitle {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.toolbar-btns {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.range-group {
  display: inline-flex;
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: 10px;
  overflow: hidden;
  background: var(--md-sys-color-surface);
}

.range-btn {
  padding: 7px 12px;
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

.kpi-grid-6 {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 14px;
  align-items: stretch;
}

.kpi-elevated-card {
  padding: 20px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 18px;
  min-width: 0;
}

.kpi-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.kpi-icon-base {
  width: 40px;
  height: 40px;
  border-radius: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  background-color: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface);
}

.kpi-card-bottom {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.kpi-label {
  font-size: 13px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  color: var(--md-sys-color-on-surface-variant);
}

.kpi-number-row {
  display: flex;
  align-items: baseline;
  gap: 5px;
  min-width: 0;
}

.kpi-number {
  font-size: 25px;
  font-weight: 700;
  line-height: 1.1;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
  color: var(--md-sys-color-on-surface);
  font-family: "Plus Jakarta Sans", sans-serif;
}

.kpi-number.val-error {
  color: #d9534f;
}

.kpi-unit {
  font-size: 13px;
  white-space: nowrap;
  color: var(--md-sys-color-outline);
}

.dashboard-split {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(0, 1fr);
  gap: 14px;
  align-items: stretch;
}

.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 8px;
  padding: 14px 16px 6px;
}

.panel-header h3 {
  margin: 0;
  font-size: 15px;
  color: var(--md-sys-color-on-surface);
}

.panel-sub {
  margin: 2px 0 0;
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.echart-box {
  width: 100%;
  height: 250px;
  padding: 4px 12px 10px;
}

.side-panel {
  display: flex;
  flex-direction: column;
}

.empty-inline {
  padding: 28px 16px;
  text-align: center;
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.error-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 8px 16px 12px;
  max-height: 196px;
  overflow-y: auto;
}

.error-row {
  display: flex;
  flex-direction: column;
  gap: 5px;
  width: 100%;
  padding: 6px 8px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.error-row:hover {
  background: var(--md-sys-color-surface-container-low);
}

.error-row-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.error-label {
  font-size: 12px;
  color: var(--md-sys-color-on-surface);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
}

.error-count {
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: var(--md-sys-color-on-surface-variant);
  flex-shrink: 0;
}

.error-track {
  width: 100%;
  height: 3px;
  border-radius: 999px;
  background: var(--md-sys-color-surface-container-high);
  overflow: hidden;
}

.error-fill {
  height: 100%;
  border-radius: 999px;
  background: #d9534f;
  opacity: 0.78;
}

.quick-divider {
  margin: auto 16px 10px;
  border-top: 1px solid var(--md-sys-color-outline-variant);
}

.quick-actions-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  padding: 0 16px 14px;
}

.quick-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 8px 10px;
  border-radius: 10px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface-container-low);
  color: var(--md-sys-color-on-surface);
  font-size: 12px;
  cursor: pointer;
}

.quick-btn:hover {
  border-color: var(--md-sys-color-primary);
  color: var(--md-sys-color-primary);
}

.table-scroll {
  overflow-x: auto;
  padding: 0 12px 12px;
}

.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.data-table th,
.data-table td {
  padding: 9px 10px;
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
  text-align: left;
}

.data-table th {
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
  color: var(--md-sys-color-on-surface-variant);
}

.data-table .num {
  text-align: right;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.nowrap {
  white-space: nowrap;
}

.clickable-row {
  cursor: pointer;
}

.clickable-row:hover {
  background: var(--md-sys-color-surface-container-low);
}

.user-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.user-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: 999px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface);
  color: var(--md-sys-color-on-surface);
  font-size: 12px;
  cursor: pointer;
  white-space: nowrap;
}

.user-chip:hover {
  border-color: var(--md-sys-color-primary);
  color: var(--md-sys-color-primary);
}

.rank-panel-header {
  align-items: center;
}

.rank-tabs {
  display: inline-flex;
  gap: 4px;
  padding: 3px;
  border-radius: 10px;
  background: var(--md-sys-color-surface-container-high);
}

.rank-tab-btn {
  padding: 6px 14px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--md-sys-color-on-surface-variant);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
}

.rank-tab-btn.active {
  background: var(--md-sys-color-surface);
  color: var(--md-sys-color-on-surface);
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.08);
}

.tool-name-link {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--md-sys-color-primary);
  font: inherit;
  cursor: pointer;
}

.tool-name-link:hover {
  text-decoration: underline;
}

.user-chip span {
  opacity: 0.7;
}

.u360-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border-radius: 8px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background: transparent;
  color: var(--md-sys-color-primary);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
}

.risk-badge {
  display: inline-block;
  padding: 1px 6px;
  border-radius: 6px;
  font-size: 12px;
  font-weight: 700;
}

.risk-l0 { background: var(--md-sys-color-surface-container-high); color: var(--md-sys-color-on-surface-variant); }
.risk-l1 { background: color-mix(in srgb, #0284c7 12%, transparent); color: #0284c7; }
.risk-l2 { background: color-mix(in srgb, #d97706 14%, transparent); color: #b45309; }
.risk-l3 { background: color-mix(in srgb, #d9534f 14%, transparent); color: #b42318; }

.err-num { color: #d9534f; font-weight: 600; }
.strong { font-weight: 600; }
.muted { color: var(--md-sys-color-on-surface-variant); }
.empty-cell { text-align: center !important; padding: 28px !important; color: var(--md-sys-color-on-surface-variant); }
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }

.dept-error-banner {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 8px 4px;
  padding: 12px 14px;
  border-radius: 10px;
  background: color-mix(in srgb, #d9534f 10%, transparent);
  color: #b42318;
  font-size: 13px;
}

.dept-retry-btn {
  margin-left: auto;
  padding: 4px 10px;
  border-radius: 7px;
  border: 1px solid currentColor;
  background: transparent;
  color: inherit;
  font-size: 12px;
  cursor: pointer;
}

.dept-row.expanded {
  background: var(--md-sys-color-surface-container-low);
}

.dept-rank-num {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 22px;
  height: 22px;
  border-radius: 6px;
  font-size: 12px;
  font-weight: 600;
}

.dept-rank-num.top3 {
  background: color-mix(in srgb, var(--md-sys-color-primary) 14%, transparent);
  color: var(--md-sys-color-primary);
}

.dept-name-cell {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.dept-chevron {
  color: var(--md-sys-color-on-surface-variant);
  flex-shrink: 0;
}

.dept-tag-other {
  padding: 1px 6px;
  border-radius: 6px;
  font-size: 11px;
  font-weight: 500;
  background: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface-variant);
}

.dept-calls-cell {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 150px;
}

.dept-calls-val {
  min-width: 48px;
  text-align: right;
}

.dept-calls-track {
  flex: 1;
  min-width: 72px;
  height: 6px;
  border-radius: 999px;
  background: var(--md-sys-color-surface-container-high);
  overflow: hidden;
}

.dept-calls-fill {
  height: 100%;
  border-radius: 999px;
  background: color-mix(in srgb, var(--md-sys-color-primary) 72%, transparent);
  transition: width 0.25s ease;
}

.adoption-pill {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
}

.adoption-pill.adopt-high {
  background: color-mix(in srgb, #16a34a 14%, transparent);
  color: #15803d;
}

.adoption-pill.adopt-mid {
  background: color-mix(in srgb, var(--md-sys-color-primary) 13%, transparent);
  color: var(--md-sys-color-primary);
}

.adoption-pill.adopt-low {
  background: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface-variant);
}

.dept-expand-row td {
  background: var(--md-sys-color-surface-container-low);
  padding: 12px 16px 14px 44px;
}

.dept-expand-empty {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.dept-users-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.dept-users-label {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.dept-user-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.dept-user-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface);
  color: var(--md-sys-color-on-surface);
  font-size: 12px;
  cursor: pointer;
  transition: border-color 0.15s ease, color 0.15s ease;
}

.dept-user-chip:hover {
  border-color: var(--md-sys-color-primary);
  color: var(--md-sys-color-primary);
}

.dept-user-name {
  font-weight: 600;
}

.dept-user-calls {
  color: var(--md-sys-color-on-surface-variant);
}

.dept-user-err {
  padding: 0 5px;
  border-radius: 999px;
  background: color-mix(in srgb, #d9534f 12%, transparent);
  color: #b42318;
  font-size: 11px;
  font-weight: 600;
}

.is-spinning {
  animation: mcp-dash-spin 1s linear infinite;
}

@keyframes mcp-dash-spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

@media (max-width: 1200px) {
  .kpi-grid-6 {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 900px) {
  .dashboard-split {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 600px) {
  .kpi-grid-6 {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
