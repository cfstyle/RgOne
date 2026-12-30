<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { ECharts } from 'echarts/core'
import { Activity, AlertTriangle, Cpu, HardDrive, MemoryStick, RefreshCw, Server, Terminal, Users } from 'lucide-vue-next'
import { MdButton, MdCard, MdSwitch, useToast } from '@/components/m3'
import { init as initChart } from '@/components/workbench/usageCharts'
import {
  getAdminSystemMonitor,
  type MonitorRange,
  type SystemMonitorOverview,
} from '@/api/monitor'
import { useThemeStore } from '@/stores/theme'

const toast = useToast()
const themeStore = useThemeStore()

const rangeOptions: Array<{ value: MonitorRange; label: string }> = [
  { value: '24h', label: '24 小时' },
  { value: '7d', label: '7 天' },
  { value: '30d', label: '30 天' },
  { value: '90d', label: '90 天' },
]

const range = ref<MonitorRange>('24h')
const loading = ref(false)
const autoRefresh = ref(true)
const overview = ref<SystemMonitorOverview>({
  range: '24h',
  collector_status: 'not_configured',
  last_collected_at: null,
  retention_days: 90,
  latest_host: null,
  host_series: [],
  container_series: [],
  containers: [],
})

const hostChartEl = ref<HTMLDivElement | null>(null)
const containerChartEl = ref<HTMLDivElement | null>(null)
let hostChart: ECharts | null = null
let containerChart: ECharts | null = null
let timer: number | null = null

const statusMeta = computed(() => {
  const s = overview.value.collector_status
  if (s === 'ok') return { label: '采集正常', cls: 'st-ok' }
  if (s === 'stale') return { label: '采集延迟 (>5m)', cls: 'st-stale' }
  return { label: '未启用采集', cls: 'st-off' }
})

const runningCount = computed(
  () => overview.value.containers.filter((c) => c.status === 'running').length
)
const oomCount = computed(() => overview.value.containers.filter((c) => c.oom_killed).length)
const restartTotal = computed(() =>
  overview.value.containers.reduce((acc, c) => acc + (c.restart_count || 0), 0)
)
const memHighAlert = computed(() => (overview.value.latest_host?.mem_pct ?? 0) >= 80)
const realtime = computed(() => overview.value.realtime_activity ?? {
  active_2m: 0,
  active_5m: 0,
  active_15m: 0,
  active_60m: 0,
  requests_5m: 0,
  safe_to_restart: true,
  recent_users: [],
  updated_at: '',
})

function fmtIdle(seconds: number): string {
  if (seconds < 60) return `${seconds}秒前`
  const mins = Math.floor(seconds / 60)
  return `${mins}分钟前`
}

function fmtMb(mb: number): string {
  if (mb >= 1024) return `${(mb / 1024).toFixed(2)} GiB`
  return `${mb.toFixed(0)} MiB`
}

function fmtCollected(iso: string | null): string {
  if (!iso) return '暂无数据'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString('zh-CN', { hour12: false })
}

function cssVar(name: string, fallback: string): string {
  const val = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  return val || fallback
}

function renderCharts() {
  const textColor = cssVar('--md-sys-color-on-surface-variant', '#5f6368')
  const borderColor = cssVar('--md-sys-color-outline-variant', '#e0e3eb')
  const primary = cssVar('--md-sys-color-primary', '#1b6ef3')
  const errorColor = cssVar('--md-sys-color-error', '#b3261e')
  const tertiary = cssVar('--md-sys-color-tertiary', '#7d5260')

  if (hostChartEl.value) {
    if (!hostChart) hostChart = initChart(hostChartEl.value)
    const series = overview.value.host_series
    const labels = series.map((p) => p.label)
    hostChart.setOption(
      {
        tooltip: {
          trigger: 'axis',
          formatter: (params: Array<{ seriesName: string; dataIndex: number; color: string }>) => {
            const first = params?.[0]
            if (!first) return ''
            const pt = series[first.dataIndex]
            if (!pt) return ''
            return [
              `<strong>${pt.label}</strong>`,
              `CPU 均值 ${pt.cpu_avg.toFixed(1)}% · 峰值 ${pt.cpu_max.toFixed(1)}%`,
              `内存均值 ${pt.mem_avg.toFixed(1)}% · 峰值 ${pt.mem_max.toFixed(1)}%`,
              `Load 1m 均值 ${pt.load_avg.toFixed(2)}`,
            ].join('<br/>')
          },
        },
        legend: {
          top: 0,
          textStyle: { color: textColor, fontSize: 12 },
        },
        grid: { left: 42, right: 20, top: 36, bottom: 28 },
        xAxis: {
          type: 'category',
          data: labels,
          axisLabel: { color: textColor, fontSize: 11 },
          axisLine: { lineStyle: { color: borderColor } },
        },
        yAxis: {
          type: 'value',
          min: 0,
          max: 100,
          axisLabel: { color: textColor, fontSize: 11, formatter: '{value}%' },
          splitLine: { lineStyle: { color: borderColor, type: 'dashed' } },
        },
        series: [
          {
            name: 'CPU 使用率(%)',
            type: 'line',
            smooth: true,
            showSymbol: false,
            data: series.map((p) => p.cpu_avg),
            lineStyle: { width: 2, color: tertiary },
            itemStyle: { color: tertiary },
          },
          {
            name: '内存使用率(%)',
            type: 'line',
            smooth: true,
            showSymbol: false,
            data: series.map((p) => p.mem_avg),
            lineStyle: { width: 2.5, color: primary },
            itemStyle: { color: primary },
            markLine: {
              symbol: ['none', 'none'],
              silent: true,
              lineStyle: { color: errorColor, type: 'dashed', width: 1.5 },
              label: { formatter: '警戒 80%', color: errorColor, fontSize: 11 },
              data: [{ yAxis: 80 }],
            },
          },
        ],
      },
      true
    )
  }

  if (containerChartEl.value) {
    if (!containerChart) containerChart = initChart(containerChartEl.value)
    const items = overview.value.container_series
    const palette = [primary, '#0f9d58', '#f59e0b', '#8b5cf6', '#06b6d4', '#ec4899']
    const labelSet = new Set<string>()
    items.forEach((it) => it.points.forEach((p) => labelSet.add(p.label)))
    const labels = Array.from(labelSet)
    containerChart.setOption(
      {
        tooltip: {
          trigger: 'axis',
          valueFormatter: (v: number) => `${Number(v || 0).toFixed(1)} MiB`,
        },
        legend: {
          top: 0,
          type: 'scroll',
          textStyle: { color: textColor, fontSize: 11 },
        },
        grid: { left: 56, right: 20, top: 38, bottom: 28 },
        xAxis: {
          type: 'category',
          data: labels,
          axisLabel: { color: textColor, fontSize: 11 },
          axisLine: { lineStyle: { color: borderColor } },
        },
        yAxis: {
          type: 'value',
          axisLabel: { color: textColor, fontSize: 11, formatter: '{value}M' },
          splitLine: { lineStyle: { color: borderColor, type: 'dashed' } },
        },
        series: items.map((item, idx) => {
          const map = new Map(item.points.map((p) => [p.label, p.mem_avg_mb]))
          return {
            name: item.name,
            type: 'line',
            smooth: true,
            showSymbol: false,
            data: labels.map((lb) => map.get(lb) ?? null),
            lineStyle: { width: 2, color: palette[idx % palette.length] },
            itemStyle: { color: palette[idx % palette.length] },
          }
        }),
      },
      true
    )
  }
}

async function loadData(silent = false) {
  if (!silent) loading.value = true
  try {
    overview.value = await getAdminSystemMonitor(range.value)
    await nextTick()
    renderCharts()
  } catch (err: unknown) {
    if (!silent) {
      toast.error(err instanceof Error ? err.message : '加载系统监控数据失败')
    }
  } finally {
    loading.value = false
  }
}

function handleResize() {
  hostChart?.resize()
  containerChart?.resize()
}

function resetTimer() {
  if (timer !== null) {
    window.clearInterval(timer)
    timer = null
  }
  if (autoRefresh.value) {
    timer = window.setInterval(() => void loadData(true), 60_000)
  }
}

watch(range, () => void loadData())
watch(autoRefresh, resetTimer)
watch(() => themeStore.isDark, () => nextTick(renderCharts))

onMounted(() => {
  void loadData()
  resetTimer()
  window.addEventListener('resize', handleResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  if (timer !== null) window.clearInterval(timer)
  hostChart?.dispose()
  containerChart?.dispose()
})
</script>

<template>
  <div class="monitor-page">
    <header class="page-head">
      <div class="head-left">
        <div class="title-row">
          <Activity :size="20" class="title-icon" />
          <h1>系统监控</h1>
          <span :class="['status-pill', statusMeta.cls]">{{ statusMeta.label }}</span>
        </div>
        <p class="sub-meta">
          最近采集：{{ fmtCollected(overview.last_collected_at) }} · 保留 {{ overview.retention_days }} 天
        </p>
      </div>

      <div class="head-actions">
        <div class="range-group" role="tablist" aria-label="时间范围">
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
        <label class="auto-refresh-toggle">
          <span>60s 自动刷新</span>
          <MdSwitch v-model="autoRefresh" />
        </label>
        <MdButton variant="tonal" size="sm" :disabled="loading" @click="loadData()">
          <RefreshCw :size="14" :class="{ spinning: loading }" />
          <span>刷新</span>
        </MdButton>
      </div>
    </header>

    <MdCard variant="outlined" class="realtime-card">
      <div class="realtime-head">
        <div class="realtime-title">
          <Users :size="16" class="title-icon" />
          <h3>OneChat 实时活跃</h3>
          <span :class="['status-pill', realtime.safe_to_restart ? 'st-ok' : 'st-stale']">
            {{ realtime.safe_to_restart ? '可安全升级 · 近 5 分钟无新请求' : `近 5 分钟有 ${realtime.active_5m} 人活跃` }}
          </span>
        </div>
        <span class="card-hint">基于内部代理实时统计 · 避开高峰期升级参考</span>
      </div>
      <div class="realtime-stats">
        <div class="rt-stat">
          <span class="rt-label">近 5 分钟（活跃/对话中）</span>
          <strong :class="['rt-num tabular-nums', { 'warn-text': realtime.active_5m > 0 }]">{{ realtime.active_5m }} <small>人</small></strong>
        </div>
        <div class="rt-stat">
          <span class="rt-label">近 15 分钟活跃</span>
          <strong class="rt-num tabular-nums">{{ realtime.active_15m }} <small>人</small></strong>
        </div>
        <div class="rt-stat">
          <span class="rt-label">近 1 小时活跃</span>
          <strong class="rt-num tabular-nums">{{ realtime.active_60m }} <small>人</small></strong>
        </div>
        <div class="rt-stat">
          <span class="rt-label">近 5 分钟模型请求（含标题/状态）</span>
          <strong class="rt-num tabular-nums">{{ realtime.requests_5m }} <small>次</small></strong>
        </div>
      </div>
      <div v-if="realtime.recent_users.length > 0" class="rt-users">
        <span class="rt-users-label">近期活跃：</span>
        <span
          v-for="u in realtime.recent_users"
          :key="u.emp_no"
          :class="['rt-user-chip', { 'is-live': u.is_active_5m }]"
          :title="`${u.name} (${u.emp_no}) ${u.department ? '· ' + u.department : ''}`"
        >
          <span :class="['rt-dot', u.is_active_5m ? 'dot-ok' : 'dot-idle']" />
          <span>{{ u.name }}</span>
          <span v-if="u.department" class="muted">· {{ u.department }}</span>
          <span class="muted tabular-nums">{{ fmtIdle(u.idle_seconds) }}</span>
        </span>
      </div>
    </MdCard>

    <MdCard v-if="overview.collector_status === 'not_configured'" variant="outlined" class="empty-card">
      <div class="empty-guide">
        <Terminal :size="28" class="empty-icon" />
        <h3>尚未检测到宿主机监控采集数据</h3>
        <p>在服务器部署目录执行一次幂等安装命令，即可每分钟采集宿主机与容器指标（纯标准库、零常驻内存）：</p>
        <pre class="install-cmd">bash install-monitor-cron.sh</pre>
      </div>
    </MdCard>

    <template v-else>
      <section class="kpi-grid">
        <MdCard variant="outlined" class="kpi-card">
          <div class="kpi-top">
            <span class="kpi-label">宿主机 CPU / Load 1m</span>
            <Cpu :size="16" class="kpi-icon" />
          </div>
          <div class="kpi-value tabular-nums">
            {{ (overview.latest_host?.cpu_pct ?? 0).toFixed(1) }}%
          </div>
          <div class="kpi-sub tabular-nums">
            Load 1m：{{ (overview.latest_host?.load_1m ?? 0).toFixed(2) }}
          </div>
        </MdCard>

        <MdCard variant="outlined" :class="['kpi-card', { 'kpi-alert': memHighAlert }]">
          <div class="kpi-top">
            <span class="kpi-label">内存水位</span>
            <MemoryStick :size="16" class="kpi-icon" />
          </div>
          <div class="kpi-value tabular-nums">
            {{ (overview.latest_host?.mem_pct ?? 0).toFixed(1) }}%
          </div>
          <div class="kpi-sub tabular-nums">
            {{ fmtMb(overview.latest_host?.mem_used_mb ?? 0) }} / {{ fmtMb(overview.latest_host?.mem_total_mb ?? 0) }}
            <span class="swap-badge">
              {{ (overview.latest_host?.swap_total_mb ?? 0) <= 0 ? '0 Swap' : `Swap ${fmtMb(overview.latest_host?.swap_total_mb ?? 0)}` }}
            </span>
          </div>
        </MdCard>

        <MdCard variant="outlined" class="kpi-card">
          <div class="kpi-top">
            <span class="kpi-label">数据盘 ({{ overview.latest_host?.disk_path || '/' }})</span>
            <HardDrive :size="16" class="kpi-icon" />
          </div>
          <div class="kpi-value tabular-nums">
            {{ (overview.latest_host?.disk_pct ?? 0).toFixed(1) }}%
          </div>
          <div class="kpi-sub tabular-nums">
            {{ (overview.latest_host?.disk_used_gb ?? 0).toFixed(1) }} / {{ (overview.latest_host?.disk_total_gb ?? 0).toFixed(1) }} GiB
          </div>
        </MdCard>

        <MdCard variant="outlined" :class="['kpi-card', { 'kpi-alert': oomCount > 0 }]">
          <div class="kpi-top">
            <span class="kpi-label">核心容器在线</span>
            <Server :size="16" class="kpi-icon" />
          </div>
          <div class="kpi-value tabular-nums">
            {{ runningCount }} / {{ overview.containers.length }}
          </div>
          <div class="kpi-sub tabular-nums">
            累计重启 {{ restartTotal }} 次
            <span v-if="oomCount > 0" class="oom-flag">
              <AlertTriangle :size="12" /> OOM {{ oomCount }}
            </span>
          </div>
        </MdCard>
      </section>

      <section class="charts-grid">
        <MdCard variant="outlined" class="chart-card">
          <div class="card-head">
            <h3>宿主机 CPU &amp; 内存趋势</h3>
            <span class="card-hint">悬停查看均值与峰值，虚线为 80% 警戒线</span>
          </div>
          <div ref="hostChartEl" class="chart-box" />
        </MdCard>

        <MdCard variant="outlined" class="chart-card">
          <div class="card-head">
            <h3>核心容器内存趋势（Top 6）</h3>
            <span class="card-hint">单位：MiB</span>
          </div>
          <div ref="containerChartEl" class="chart-box" />
        </MdCard>
      </section>

      <MdCard variant="outlined" class="table-card">
        <div class="card-head">
          <h3>核心容器健康清单</h3>
          <span class="card-hint">按当前内存占用降序排列</span>
        </div>
        <div class="table-wrap">
          <table class="container-table">
            <thead>
              <tr>
                <th>分组</th>
                <th>容器名称</th>
                <th>状态</th>
                <th class="num">CPU%</th>
                <th>内存占用 / 限额</th>
                <th class="num">重启</th>
                <th>OOM</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="c in overview.containers" :key="c.name">
                <td><span class="group-pill">{{ c.group_name }}</span></td>
                <td class="mono">{{ c.name }}</td>
                <td>
                  <span :class="['dot', c.status === 'running' ? 'dot-ok' : 'dot-warn']" />
                  {{ c.status }}
                </td>
                <td class="num tabular-nums">{{ c.cpu_pct.toFixed(1) }}%</td>
                <td class="mem-cell">
                  <div class="mem-bar-top tabular-nums">
                    <span>{{ fmtMb(c.mem_used_mb) }}</span>
                    <span class="muted">
                      {{ c.mem_limit_mb > 0 ? `/ ${fmtMb(c.mem_limit_mb)} (${c.mem_pct.toFixed(1)}%)` : '未设限额' }}
                    </span>
                  </div>
                  <div class="mem-track">
                    <div
                      :class="['mem-fill', { danger: c.mem_pct >= 80 }]"
                      :style="{ width: `${Math.min(100, Math.max(0, c.mem_pct))}%` }"
                    />
                  </div>
                </td>
                <td class="num tabular-nums">
                  <span :class="{ 'warn-text': c.restart_count > 0 }">{{ c.restart_count }}</span>
                </td>
                <td>
                  <span v-if="c.oom_killed" class="oom-flag">OOMKilled</span>
                  <span v-else class="muted">正常</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </MdCard>
    </template>
  </div>
</template>

<style scoped>
.monitor-page {
  display: grid;
  gap: 18px;
}

.page-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 14px;
}

.title-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.title-row h1 {
  margin: 0;
  font-size: 22px;
  font-weight: 700;
}

.title-icon {
  color: var(--md-sys-color-primary);
}

.sub-meta {
  margin: 4px 0 0;
  font-size: 12.5px;
  color: var(--md-sys-color-on-surface-variant);
}

.status-pill {
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
}

.status-pill.st-ok {
  background: var(--sys-status-success-bg, rgba(15, 157, 88, 0.14));
  color: var(--sys-status-success-text, #0f7a43);
}

.status-pill.st-stale {
  background: rgba(245, 158, 11, 0.16);
  color: #b45309;
}

.status-pill.st-off {
  background: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface-variant);
}

.head-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}

.range-group {
  display: inline-flex;
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: 999px;
  overflow: hidden;
  background: var(--md-sys-color-surface-container-lowest);
}

.range-btn {
  border: none;
  background: transparent;
  padding: 6px 12px;
  font-size: 12.5px;
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
}

.range-btn.active {
  background: var(--md-sys-color-primary);
  color: var(--md-sys-color-on-primary);
  font-weight: 600;
}

.auto-refresh-toggle {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
  color: var(--md-sys-color-on-surface-variant);
}

.spinning {
  animation: mon-spin 1s linear infinite;
}

@keyframes mon-spin {
  to { transform: rotate(360deg); }
}

.empty-card {
  --md-card-padding: 40px 24px;
}

.empty-guide {
  display: grid;
  justify-items: center;
  gap: 10px;
  text-align: center;
  color: var(--md-sys-color-on-surface-variant);
}

.empty-guide h3 {
  margin: 0;
  color: var(--md-sys-color-on-surface);
}

.empty-guide p {
  margin: 0;
  max-width: 560px;
  font-size: 13px;
}

.empty-icon {
  color: var(--md-sys-color-primary);
}

.install-cmd {
  margin: 6px 0 0;
  padding: 10px 18px;
  border-radius: 10px;
  background: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface);
  font-size: 13px;
}

.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 14px;
}

.kpi-card {
  --md-card-padding: 16px 18px;
  display: grid;
  gap: 6px;
}

.kpi-card.kpi-alert {
  border-color: var(--md-sys-color-error);
  background: color-mix(in srgb, var(--md-sys-color-error-container) 28%, transparent);
}

.kpi-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.kpi-label {
  font-size: 12.5px;
  color: var(--md-sys-color-on-surface-variant);
}

.kpi-icon {
  color: var(--md-sys-color-primary);
}

.kpi-value {
  font-size: 28px;
  font-weight: 700;
  line-height: 1.2;
}

.kpi-sub {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.swap-badge {
  padding: 1px 6px;
  border-radius: 999px;
  font-size: 11px;
  background: var(--md-sys-color-surface-container-high);
}

.oom-flag {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 1px 7px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  background: var(--md-sys-color-error-container);
  color: var(--md-sys-color-on-error-container);
}

.charts-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(360px, 1fr));
  gap: 14px;
}

.chart-card,
.table-card {
  --md-card-padding: 16px 18px;
}

.card-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
}

.card-head h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 650;
}

.card-hint {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.chart-box {
  width: 100%;
  height: 280px;
}

.table-wrap {
  overflow-x: auto;
}

.container-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.container-table th,
.container-table td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
  text-align: left;
  white-space: nowrap;
}

.container-table th {
  font-size: 12px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface-variant);
}

.container-table th.num,
.container-table td.num {
  text-align: right;
}

.group-pill {
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  background: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface-variant);
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 12.5px;
}

.dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  margin-right: 6px;
}

.dot-ok {
  background: #0f9d58;
}

.dot-warn {
  background: #d97706;
}

.mem-cell {
  min-width: 200px;
}

.mem-bar-top {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  margin-bottom: 4px;
}

.mem-track {
  width: 100%;
  height: 6px;
  border-radius: 999px;
  background: var(--md-sys-color-surface-container-high);
  overflow: hidden;
}

.mem-fill {
  height: 100%;
  border-radius: 999px;
  background: var(--md-sys-color-primary);
}

.mem-fill.danger {
  background: var(--md-sys-color-error);
}

.warn-text {
  color: #b45309;
  font-weight: 600;
}

.muted {
  color: var(--md-sys-color-on-surface-variant);
}

.tabular-nums {
  font-variant-numeric: tabular-nums;
}

.realtime-card {
  --md-card-padding: 14px 18px;
  display: grid;
  gap: 12px;
}

.realtime-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.realtime-title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.realtime-title h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 650;
}

.realtime-stats {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px;
}

.rt-stat {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 12px;
  border-radius: 10px;
  background: var(--md-sys-color-surface-container-low);
}

.rt-label {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.rt-num {
  font-size: 20px;
  font-weight: 700;
  line-height: 1.25;
}

.rt-num small {
  font-size: 12px;
  font-weight: 500;
  color: var(--md-sys-color-on-surface-variant);
}

.rt-users {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 12px;
}

.rt-users-label {
  color: var(--md-sys-color-on-surface-variant);
}

.rt-user-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 9px;
  border-radius: 999px;
  background: var(--md-sys-color-surface-container-high);
}

.rt-user-chip.is-live {
  background: var(--sys-status-success-bg, rgba(15, 157, 88, 0.12));
}

.rt-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
}

.rt-dot.dot-idle {
  background: var(--md-sys-color-outline);
}
</style>
