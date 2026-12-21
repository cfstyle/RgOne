<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Clock,
  Layers,
  PlayCircle,
  Plus,
  RefreshCw,
  Server,
  Upload,
  Users,
  Wrench,
} from 'lucide-vue-next'
import MdButton from '@/components/m3/MdButton.vue'
import MdCard from '@/components/m3/MdCard.vue'
import EmployeeAnalyticsDrawer from '@/views/admin/EmployeeAnalyticsDrawer.vue'
import { api } from '@/api'
import {
  getDashboardSummary,
  getMcpAnalytics,
  getMcpErrorMessage,
  getServices,
  isMcpEngineUnavailable,
} from '@/api/mcp'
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

let abortController: AbortController | null = null
const numFmt = new Intl.NumberFormat('zh-CN')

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

const maxDailyCalls = computed(() =>
  Math.max(...(analytics.value?.daily_trend || []).map((d) => d.total_calls), 1)
)

const totalAnomalyCount = computed(() => {
  const s = analytics.value?.summary
  if (!s) return 0
  return s.failed_calls
})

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
  try {
    const [anaRes, sumRes, svcRes, mapRes] = await Promise.all([
      getMcpAnalytics(range.value, 20, signal),
      getDashboardSummary(signal).catch(() => null),
      getServices(undefined, signal).catch(() => []),
      api.getAdminEmployeeNameMap(signal).catch(() => ({})),
    ])
    analytics.value = anaRes
    if (sumRes) summary.value = sumRes
    services.value = svcRes
    nameMap.value = mapRes || {}
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === 'AbortError') return
    const msg = getMcpErrorMessage(err, '获取 MCP 全景指标失败')
    if (isMcpEngineUnavailable(err)) {
      emit('engine-error', msg)
    }
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  void loadData()
})

onBeforeUnmount(() => {
  if (abortController) abortController.abort()
})
</script>

<template>
  <div class="mcp-dashboard">
    <div class="tab-toolbar">
      <div>
        <h2 class="tab-title">MCP 工具全景看板</h2>
        <p class="tab-subtitle">按北京时间聚合工具调用热度、活跃人员、异常状态分布，支持一键下钻单员工 360° 全景画像</p>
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

    <!-- 6 个核心 KPI 卡 -->
    <div class="kpi-grid-6">
      <MdCard variant="elevated">
        <div class="kpi-card-body">
          <div class="kpi-icon tone-primary"><Activity :size="18" /></div>
          <div>
            <div class="kpi-value">{{ loading ? '—' : numFmt.format(analytics?.summary.total_calls ?? 0) }}</div>
            <div class="kpi-label">总调用次数</div>
          </div>
        </div>
      </MdCard>

      <MdCard variant="elevated">
        <div class="kpi-card-body">
          <div class="kpi-icon tone-secondary"><Users :size="18" /></div>
          <div>
            <div class="kpi-value">{{ loading ? '—' : numFmt.format(analytics?.summary.active_users ?? 0) }}</div>
            <div class="kpi-label">活跃人数</div>
          </div>
        </div>
      </MdCard>

      <MdCard variant="elevated">
        <div class="kpi-card-body">
          <div class="kpi-icon tone-primary"><Wrench :size="18" /></div>
          <div>
            <div class="kpi-value">{{ loading ? '—' : numFmt.format(analytics?.summary.active_tools ?? 0) }}</div>
            <div class="kpi-label">被调用工具（注册 {{ summary?.tools_total ?? 0 }}）</div>
          </div>
        </div>
      </MdCard>

      <MdCard variant="elevated">
        <div class="kpi-card-body">
          <div class="kpi-icon tone-success"><CheckCircle2 :size="18" /></div>
          <div>
            <div class="kpi-value">{{ loading ? '—' : `${analytics?.summary.success_rate ?? 0}%` }}</div>
            <div class="kpi-label">成功率</div>
          </div>
        </div>
      </MdCard>

      <MdCard variant="elevated">
        <div class="kpi-card-body">
          <div class="kpi-icon tone-error"><AlertTriangle :size="18" /></div>
          <div>
            <div class="kpi-value">{{ loading ? '—' : numFmt.format(totalAnomalyCount) }}</div>
            <div class="kpi-label">失败/异常（被拒 {{ numFmt.format(analytics?.summary.rejected_calls ?? 0) }}）</div>
          </div>
        </div>
      </MdCard>

      <MdCard variant="elevated">
        <div class="kpi-card-body">
          <div class="kpi-icon tone-secondary"><Clock :size="18" /></div>
          <div>
            <div class="kpi-value">{{ loading ? '—' : `${analytics?.summary.avg_latency_ms ?? 0}` }}</div>
            <div class="kpi-label">平均耗时 (ms)</div>
          </div>
        </div>
      </MdCard>
    </div>

    <!-- 趋势图 + 异常状态分布 / 快捷入口 -->
    <div class="dashboard-split">
      <MdCard variant="elevated">
        <div class="panel-header">
          <div>
            <h3>每日调用与异常趋势</h3>
            <p class="panel-sub">正常调用与失败/被拒调用对比（北京时间）</p>
          </div>
          <div class="legend">
            <span><i class="dot ok"></i>正常</span>
            <span><i class="dot err"></i>异常/被拒</span>
          </div>
        </div>
        <div class="trend-bars-scroll">
          <div class="trend-bars-wrap" :style="{ minWidth: `${Math.max((analytics?.daily_trend.length || 0) * 24, 320)}px` }">
            <div
              v-for="bucket in analytics?.daily_trend || []"
              :key="bucket.date"
              class="trend-bar-item"
              :title="`${bucket.date} · 总 ${bucket.total_calls}（正常 ${bucket.success_calls} / 异常 ${bucket.failed_calls}）`"
            >
              <span class="bar-count">{{ bucket.total_calls }}</span>
              <div class="bar-track">
                <div
                  class="bar-stack"
                  :style="{ height: `${bucket.total_calls ? Math.max(Math.round((bucket.total_calls / maxDailyCalls) * 100), 10) : 3}%` }"
                >
                  <div
                    v-if="bucket.failed_calls > 0"
                    class="bar-seg err"
                    :style="{ flex: bucket.failed_calls }"
                  />
                  <div
                    v-if="bucket.success_calls > 0 || bucket.failed_calls === 0"
                    class="bar-seg ok"
                    :style="{ flex: Math.max(bucket.success_calls, bucket.total_calls === 0 ? 1 : 0) }"
                  />
                </div>
              </div>
              <span class="bar-date">{{ bucket.date.slice(5) }}</span>
            </div>
          </div>
        </div>
      </MdCard>

      <MdCard variant="elevated">
        <div class="panel-header">
          <div>
            <h3>异常状态分布</h3>
            <p class="panel-sub">点击状态标签直达「调用审计」并自动筛选</p>
          </div>
        </div>
        <div v-if="!analytics?.error_breakdown?.length" class="empty-inline">
          当前周期无异常状态记录
        </div>
        <div v-else class="error-chip-list">
          <button
            v-for="item in analytics.error_breakdown"
            :key="item.status"
            type="button"
            class="error-chip"
            @click="goAuditByStatus(item.status)"
          >
            <span class="mono">{{ item.status }}</span>
            <strong class="mono">{{ numFmt.format(item.count) }}</strong>
          </button>
        </div>

        <div class="quick-divider" />
        <div class="quick-actions-grid">
          <button type="button" class="quick-btn" @click="emit('navigate', { tab: 'servers', action: 'register' })">
            <Server :size="15" /><span>注册服务</span>
          </button>
          <button type="button" class="quick-btn" @click="emit('navigate', { tab: 'servers', action: 'upload-plugin' })">
            <Upload :size="15" /><span>上传插件</span>
          </button>
          <button type="button" class="quick-btn" @click="emit('navigate', { tab: 'debug' })">
            <PlayCircle :size="15" /><span>在线调试</span>
          </button>
          <button type="button" class="quick-btn" @click="emit('navigate', { tab: 'tools' })">
            <Layers :size="15" /><span>风险策略</span>
          </button>
        </div>
      </MdCard>
    </div>

    <!-- 热门工具排行表 -->
    <MdCard variant="elevated">
      <div class="panel-header">
        <div>
          <h3>热门工具排行</h3>
          <p class="panel-sub">点击「主要使用人」姓名标签直接打开单员工 360° 全景抽屉</p>
        </div>
      </div>
      <div class="table-scroll">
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
            </tr>
          </thead>
          <tbody>
            <tr v-if="!loading && !(analytics?.top_tools?.length)">
              <td colspan="8" class="empty-cell">当前周期暂无工具调用记录</td>
            </tr>
            <tr v-for="t in analytics?.top_tools || []" :key="`${t.service_id}:${t.tool_name}`">
              <td>{{ serviceLabel(t.service_id) }}</td>
              <td class="mono strong">{{ t.tool_name }}</td>
              <td>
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
            </tr>
          </tbody>
        </table>
      </div>
    </MdCard>

    <!-- 活跃人员排行表 -->
    <MdCard variant="elevated">
      <div class="panel-header">
        <div>
          <h3>活跃人员排行</h3>
          <p class="panel-sub">点击整行或「全景」按钮查看员工 Token + MCP 联动画像</p>
        </div>
      </div>
      <div class="table-scroll">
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
              <td>
                <strong>{{ displayName(u.user_id) }}</strong>
                <span class="mono muted"> ({{ u.user_id }})</span>
              </td>
              <td class="num mono strong">{{ numFmt.format(u.total_calls) }}</td>
              <td class="num mono">{{ numFmt.format(u.distinct_tools) }}</td>
              <td class="num mono">
                <span :class="{ 'err-num': u.failed_calls > 0 }">{{ u.failed_calls }}</span>
                <span class="muted"> / {{ u.rejected_calls }}</span>
              </td>
              <td class="mono">{{ u.last_called_at ? formatBeijingTime(u.last_called_at) : '-' }}</td>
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
    </MdCard>

    <EmployeeAnalyticsDrawer
      v-model:visible="drawerVisible"
      :emp-no="drawerEmpNo"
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
  gap: 12px;
}

.kpi-card-body {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px;
}

.kpi-icon {
  width: 36px;
  height: 36px;
  border-radius: 10px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.tone-primary { background: rgba(59, 130, 246, 0.12); color: #2563eb; }
.tone-secondary { background: rgba(124, 58, 237, 0.12); color: #6d28d9; }
.tone-success { background: rgba(16, 185, 129, 0.14); color: #059669; }
.tone-error { background: rgba(239, 68, 68, 0.14); color: #dc2626; }

.kpi-value {
  font-size: 20px;
  font-weight: 700;
  line-height: 1.2;
  color: var(--md-sys-color-on-surface);
}

.kpi-label {
  font-size: 11px;
  color: var(--md-sys-color-on-surface-variant);
}

.dashboard-split {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(0, 1fr);
  gap: 14px;
}

.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 8px;
  padding: 14px 16px 8px;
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

.legend {
  display: flex;
  gap: 10px;
  font-size: 11px;
  color: var(--md-sys-color-on-surface-variant);
}

.legend i {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 2px;
  margin-right: 4px;
}

.dot.ok { background: var(--md-sys-color-primary); }
.dot.err { background: #ef4444; }

.trend-bars-scroll {
  overflow-x: auto;
  padding: 8px 16px 14px;
}

.trend-bars-wrap {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  height: 160px;
}

.trend-bar-item {
  flex: 1;
  min-width: 18px;
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
}

.bar-count {
  font-size: 10px;
  color: var(--md-sys-color-on-surface-variant);
}

.bar-track {
  flex: 1;
  width: 100%;
  display: flex;
  align-items: flex-end;
  justify-content: center;
}

.bar-stack {
  width: min(22px, 80%);
  display: flex;
  flex-direction: column;
  border-radius: 5px 5px 2px 2px;
  overflow: hidden;
}

.bar-seg.ok { background: var(--md-sys-color-primary); }
.bar-seg.err { background: #ef4444; }

.bar-date {
  font-size: 10px;
  color: var(--md-sys-color-on-surface-variant);
  white-space: nowrap;
}

.empty-inline {
  padding: 16px;
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.error-chip-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 6px 16px 10px;
}

.error-chip {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  border-radius: 999px;
  border: 1px solid rgba(239, 68, 68, 0.35);
  background: rgba(239, 68, 68, 0.08);
  color: #dc2626;
  font-size: 12px;
  cursor: pointer;
}

.quick-divider {
  border-top: 1px solid var(--md-sys-color-outline-variant);
  margin: 4px 16px 10px;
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
  color: var(--md-sys-color-on-surface-variant);
}

.data-table .num {
  text-align: right;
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
  font-size: 11px;
  cursor: pointer;
}

.user-chip:hover {
  border-color: var(--md-sys-color-primary);
  color: var(--md-sys-color-primary);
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
  cursor: pointer;
}

.risk-badge {
  display: inline-block;
  padding: 1px 6px;
  border-radius: 6px;
  font-size: 10px;
  font-weight: 700;
}

.risk-l0 { background: rgba(16, 185, 129, 0.14); color: #059669; }
.risk-l1 { background: rgba(14, 165, 233, 0.14); color: #0284c7; }
.risk-l2 { background: rgba(245, 158, 11, 0.18); color: #b45309; }
.risk-l3 { background: rgba(239, 68, 68, 0.16); color: #dc2626; }

.err-num { color: #dc2626; font-weight: 600; }
.strong { font-weight: 600; }
.muted { color: var(--md-sys-color-on-surface-variant); }
.empty-cell { text-align: center !important; padding: 28px !important; color: var(--md-sys-color-on-surface-variant); }
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }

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
