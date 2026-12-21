<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { Download, Eye, RefreshCw, Search } from 'lucide-vue-next'
import { AdaptiveModal, MdSelect, useToast } from '@/components/m3'
import { api } from '@/api'
import { formatBeijingTime } from '@/utils/datetime'

const categoryOptions = [
  { label: '全部分类', value: '' },
  { label: '认证', value: 'auth' },
  { label: '审批', value: 'approval' },
  { label: '安全', value: 'security' },
  { label: '配置', value: 'config' },
  { label: '内容', value: 'content' },
]

const resultOptions = [
  { label: '全部结果', value: '' },
  { label: '成功', value: 'success' },
  { label: '失败', value: 'failed' },
  { label: '拒绝', value: 'denied' },
]

function roleLabel(role?: string, actorType?: string): string {
  if (role === 'super_admin') return '超级管理员'
  if (role === 'operator') return '运维审批员'
  if (role === 'auditor') return '只读审计员'
  if (role === 'employee') return '普通员工'
  if (role === 'admin') return '管理员'
  if (actorType === 'hub_callback') return 'Hub 回调'
  if (actorType === 'system') return '系统'
  return role || actorType || '-'
}

function roleBadgeClass(role?: string): string {
  if (role === 'super_admin') return 'role-super'
  if (role === 'operator') return 'role-op'
  if (role === 'auditor') return 'role-aud'
  return 'role-default'
}

interface AuditLogItem {
  id: number
  occurred_at: string
  actor_type: string
  actor_id: string
  actor_name: string
  actor_role: string
  action: string
  category: string
  result: string
  target_type: string | null
  target_id: string | null
  target_name: string | null
  detail: Record<string, unknown>
  detail_json: string
  ip: string
  user_agent: string
  request_id: string
  error_reason: string | null
}

const route = useRoute()
const toast = useToast()
const items = ref<AuditLogItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const exporting = ref(false)

const filters = ref({
  start_time: '',
  end_time: '',
  actor_id: '',
  category: '',
  result: '',
  keyword: '',
})

const selectedLog = ref<AuditLogItem | null>(null)

function resultTone(res: string): string {
  if (res === 'success') return 'ok'
  if (res === 'denied') return 'warn'
  return 'err'
}

function resultLabel(res: string): string {
  if (res === 'success') return '成功'
  if (res === 'denied') return '拒绝'
  if (res === 'failed') return '失败'
  return res
}

function categoryLabel(cat: string): string {
  const map: Record<string, string> = {
    auth: '认证',
    approval: '审批',
    security: '安全',
    config: '配置',
    content: '内容',
  }
  return map[cat] || cat
}

function formatDetail(log: AuditLogItem): string {
  try {
    return JSON.stringify(log.detail || JSON.parse(log.detail_json || '{}'), null, 2)
  } catch {
    return log.detail_json || '{}'
  }
}

async function loadLogs() {
  loading.value = true
  try {
    const res = await api.getAdminAuditLogs({
      page: page.value,
      page_size: pageSize,
      start_time: filters.value.start_time || undefined,
      end_time: filters.value.end_time || undefined,
      actor_id: filters.value.actor_id || undefined,
      category: filters.value.category || undefined,
      result: filters.value.result || undefined,
      keyword: filters.value.keyword || undefined,
    })
    items.value = res.items || []
    total.value = res.total || 0
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : '加载审计日志失败')
  } finally {
    loading.value = false
  }
}

function applySearch() {
  page.value = 1
  void loadLogs()
}

function resetFilters() {
  filters.value = {
    start_time: '',
    end_time: '',
    actor_id: '',
    category: '',
    result: '',
    keyword: '',
  }
  page.value = 1
  void loadLogs()
}

async function handleExport() {
  exporting.value = true
  try {
    await api.exportAdminAuditLogsCsv({
      start_time: filters.value.start_time || undefined,
      end_time: filters.value.end_time || undefined,
      actor_id: filters.value.actor_id || undefined,
      category: filters.value.category || undefined,
      result: filters.value.result || undefined,
      keyword: filters.value.keyword || undefined,
    })
    toast.success('审计日志 CSV 已开始下载')
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : '导出失败')
  } finally {
    exporting.value = false
  }
}

function applyQueryFilters() {
  const qActor = typeof route.query.actor_id === 'string' ? route.query.actor_id.trim() : ''
  const qCategory = typeof route.query.category === 'string' ? route.query.category.trim() : ''
  const qResult = typeof route.query.result === 'string' ? route.query.result.trim() : ''
  const qKeyword = typeof route.query.keyword === 'string' ? route.query.keyword.trim() : ''
  if (qActor) filters.value.actor_id = qActor
  if (qCategory) filters.value.category = qCategory
  if (qResult) filters.value.result = qResult
  if (qKeyword) filters.value.keyword = qKeyword
}

watch(
  () => [route.query.actor_id, route.query.category, route.query.result, route.query.keyword],
  () => {
    applyQueryFilters()
    page.value = 1
    void loadLogs()
  }
)

onMounted(() => {
  applyQueryFilters()
  void loadLogs()
})
</script>

<template>
  <div class="admin-audit-view">
    <div class="page-top-bar">
      <div>
        <h2 class="page-title">平台安全审计日志</h2>
        <p class="page-desc">只追加不可篡改记录登录认证、审批驳回、密钥运维、员工授权与系统配置变更</p>
      </div>
      <div class="top-actions">
        <button class="action-btn outline md-state-layer" :disabled="loading" @click="loadLogs">
          <RefreshCw :size="15" :class="{ rotating: loading }" />
          <span>刷新</span>
        </button>
        <button class="action-btn primary md-state-layer" :disabled="exporting" @click="handleExport">
          <Download :size="15" />
          <span>{{ exporting ? '导出中...' : '导出 CSV' }}</span>
        </button>
      </div>
    </div>

    <div class="filter-bar studio-elevated-card">
      <input v-model="filters.start_time" type="date" class="f-input" aria-label="开始日期" />
      <span class="f-sep">至</span>
      <input v-model="filters.end_time" type="date" class="f-input" aria-label="结束日期" />
      <input
        v-model="filters.actor_id"
        type="text"
        class="f-input"
        placeholder="操作人工号/账号"
        @keyup.enter="applySearch"
      />
      <MdSelect
        v-model="filters.category"
        :options="categoryOptions"
        size="sm"
        placeholder="全部分类"
        class="filter-select"
        @change="applySearch"
      />
      <MdSelect
        v-model="filters.result"
        :options="resultOptions"
        size="sm"
        placeholder="全部结果"
        class="filter-select"
        @change="applySearch"
      />
      <div class="kw-wrap">
        <Search :size="14" class="kw-icon" />
        <input
          v-model="filters.keyword"
          type="text"
          class="f-input kw-input"
          placeholder="关键词 / IP / 动作 / 目标..."
          @keyup.enter="applySearch"
        />
      </div>
      <button class="action-btn primary md-state-layer" @click="applySearch">查询</button>
      <button class="action-btn outline md-state-layer" @click="resetFilters">重置</button>
    </div>

    <div class="table-card studio-elevated-card">
      <table class="audit-table">
        <thead>
          <tr>
            <th>时间 (北京时间)</th>
            <th>操作人</th>
            <th>角色</th>
            <th>分类</th>
            <th>动作</th>
            <th>结果</th>
            <th>目标</th>
            <th>来源 IP</th>
            <th style="text-align: right">详情</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="!loading && items.length === 0">
            <td colspan="9" class="empty-cell">暂无匹配的审计日志</td>
          </tr>
          <tr v-for="log in items" :key="log.id">
            <td class="mono time-col">{{ formatBeijingTime(log.occurred_at) }}</td>
            <td>
              <div class="actor-cell">
                <span class="actor-name">{{ log.actor_name || log.actor_id }}</span>
                <span v-if="log.actor_name && log.actor_name !== log.actor_id" class="actor-id mono">{{ log.actor_id }}</span>
              </div>
            </td>
            <td>
              <span class="role-chip" :class="roleBadgeClass(log.actor_role)">
                {{ roleLabel(log.actor_role, log.actor_type) }}
              </span>
            </td>
            <td><span class="cat-chip">{{ categoryLabel(log.category) }}</span></td>
            <td class="mono action-col">{{ log.action }}</td>
            <td>
              <span class="res-pill" :class="resultTone(log.result)">
                {{ resultLabel(log.result) }}
              </span>
            </td>
            <td class="target-col">
              <span v-if="log.target_name || log.target_id">
                {{ log.target_name || '' }}
                <small v-if="log.target_id" class="mono">({{ log.target_id }})</small>
              </span>
              <span v-else>-</span>
            </td>
            <td class="mono">{{ log.ip || '-' }}</td>
            <td style="text-align: right">
              <button class="row-btn" title="查看结构化详情" @click="selectedLog = log">
                <Eye :size="15" />
              </button>
            </td>
          </tr>
        </tbody>
      </table>

      <div v-if="total > pageSize" class="table-pagination">
        <button class="p-btn md-state-layer" :disabled="page <= 1" @click="page--; loadLogs()">上一页</button>
        <span class="p-info">第 {{ page }} 页 / 共 {{ Math.ceil(total / pageSize) }} 页（总计 {{ total }} 条）</span>
        <button
          class="p-btn md-state-layer"
          :disabled="page >= Math.ceil(total / pageSize)"
          @click="page++; loadLogs()"
        >
          下一页
        </button>
      </div>
    </div>

    <AdaptiveModal
      :model-value="!!selectedLog"
      :title="`审计详情 #${selectedLog?.id || ''}`"
      max-width="640px"
      @update:model-value="!$event && (selectedLog = null)"
    >
      <div v-if="selectedLog" class="detail-body">
        <div class="detail-grid">
          <div><label>时间</label><span class="mono">{{ formatBeijingTime(selectedLog.occurred_at) }}</span></div>
          <div><label>动作</label><span class="mono">{{ selectedLog.action }}</span></div>
          <div><label>操作人</label><span>{{ selectedLog.actor_name || selectedLog.actor_id }} ({{ selectedLog.actor_id }})</span></div>
          <div><label>角色 / 类型</label><span>{{ roleLabel(selectedLog.actor_role, selectedLog.actor_type) }}</span></div>
          <div><label>结果</label><span>{{ resultLabel(selectedLog.result) }}</span></div>
          <div><label>来源 IP</label><span class="mono">{{ selectedLog.ip || '-' }}</span></div>
          <div><label>Request-ID</label><span class="mono">{{ selectedLog.request_id || '-' }}</span></div>
          <div><label>目标</label><span>{{ selectedLog.target_type || '-' }} / {{ selectedLog.target_name || selectedLog.target_id || '-' }}</span></div>
        </div>
        <div v-if="selectedLog.error_reason" class="detail-block">
          <label>原因</label>
          <p class="err-text">{{ selectedLog.error_reason }}</p>
        </div>
        <div class="detail-block">
          <label>User-Agent</label>
          <p class="mono ua-text">{{ selectedLog.user_agent || '-' }}</p>
        </div>
        <div class="detail-block">
          <label>结构化详情 / Diff（已脱敏）</label>
          <pre class="json-pre mono">{{ formatDetail(selectedLog) }}</pre>
        </div>
      </div>
    </AdaptiveModal>
  </div>
</template>

<style scoped>
.admin-audit-view {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.page-top-bar {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  flex-wrap: wrap;
}

.page-title {
  margin: 0;
  font-size: 20px;
  font-weight: 700;
  color: var(--md-sys-color-on-surface);
}

.page-desc {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.top-actions {
  display: flex;
  gap: 8px;
}

.action-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 14px;
  border-radius: 10px;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  border: 1px solid transparent;
}

.action-btn.primary {
  background: var(--md-sys-color-primary);
  color: var(--md-sys-color-on-primary);
}

.action-btn.outline {
  background: var(--md-sys-color-surface);
  color: var(--md-sys-color-on-surface);
  border-color: var(--md-sys-color-outline-variant);
}

.action-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.filter-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 12px;
  border-radius: 12px;
}

.f-input {
  height: 36px;
  padding: 0 11px;
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: 10px;
  background: var(--md-sys-color-surface);
  color: var(--md-sys-color-on-surface);
  font-size: 13px;
  transition: border-color 0.15s ease;
}

.f-input:focus {
  outline: none;
  border-color: var(--md-sys-color-primary);
}

.filter-select {
  min-width: 122px;
}

.role-chip {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}

.role-chip.role-super {
  background: color-mix(in srgb, var(--md-sys-color-primary) 12%, transparent);
  color: var(--md-sys-color-primary);
}

.role-chip.role-op {
  background: color-mix(in srgb, #0284c7 12%, transparent);
  color: #0284c7;
}

.role-chip.role-aud {
  background: color-mix(in srgb, #059669 12%, transparent);
  color: #059669;
}

.role-chip.role-default {
  background: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface-variant);
}

.f-sep {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.kw-wrap {
  position: relative;
  display: inline-flex;
  align-items: center;
}

.kw-icon {
  position: absolute;
  left: 10px;
  color: var(--md-sys-color-on-surface-variant);
  pointer-events: none;
}

.kw-input {
  padding-left: 30px;
  min-width: 200px;
}

.table-card {
  border-radius: 14px;
  overflow-x: auto;
}

.audit-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.audit-table th,
.audit-table td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
  text-align: left;
  white-space: nowrap;
}

.audit-table th {
  font-weight: 600;
  color: var(--md-sys-color-on-surface-variant);
  background: var(--md-sys-color-surface-container-low);
}

.actor-cell {
  display: flex;
  flex-direction: column;
}

.actor-name {
  font-weight: 500;
}

.actor-id {
  font-size: 11px;
  color: var(--md-sys-color-on-surface-variant);
}

.cat-chip {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  background: var(--md-sys-color-surface-container-high);
}

.res-pill {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
}

.res-pill.ok {
  background: rgba(16, 185, 129, 0.14);
  color: #059669;
}

.res-pill.warn {
  background: rgba(245, 158, 11, 0.16);
  color: #b45309;
}

.res-pill.err {
  background: rgba(239, 68, 68, 0.14);
  color: #dc2626;
}

.row-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: 8px;
  background: transparent;
  color: var(--md-sys-color-on-surface);
  cursor: pointer;
}

.empty-cell {
  text-align: center !important;
  color: var(--md-sys-color-on-surface-variant);
  padding: 36px 12px !important;
}

.table-pagination {
  display: flex;
  justify-content: flex-end;
  align-items: center;
  gap: 10px;
  padding: 12px;
}

.p-btn {
  padding: 5px 12px;
  border-radius: 8px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface);
  color: var(--md-sys-color-on-surface);
  cursor: pointer;
}

.p-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.p-info {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.detail-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.detail-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.detail-grid div,
.detail-block {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.detail-grid label,
.detail-block label {
  font-size: 11px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface-variant);
}

.err-text {
  margin: 0;
  color: #dc2626;
  font-size: 13px;
}

.ua-text {
  margin: 0;
  font-size: 12px;
  word-break: break-all;
}

.json-pre {
  margin: 0;
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--md-sys-color-surface-container-low);
  font-size: 12px;
  max-height: 280px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-word;
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}

.rotating {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
