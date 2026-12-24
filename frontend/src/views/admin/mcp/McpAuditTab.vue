<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { Eye, RefreshCw, Search } from 'lucide-vue-next'
import AdaptiveModal from '@/components/m3/AdaptiveModal.vue'
import MdButton from '@/components/m3/MdButton.vue'
import MdCard from '@/components/m3/MdCard.vue'
import MdInput from '@/components/m3/MdInput.vue'
import MdPagination from '@/components/m3/MdPagination.vue'
import MdSelect, { type SelectOption } from '@/components/m3/MdSelect.vue'
import { useToast } from '@/composables/useToast'
import { api } from '@/api'
import { formatBeijingTime } from '@/utils/datetime'
import { getAuditLogs, getAuditTraces, getMcpErrorMessage, getServices, isMcpEngineUnavailable } from '@/api/mcp'
import type { AuditLog, AuditTraceItem, McpService } from '@/types/mcp'
import McpAuditTraceTable from './McpAuditTraceTable.vue'
import { formatDebugResponse, highlightDebugJson } from './responseFormat'

const props = defineProps<{
  initialServiceId?: string
  initialStatus?: string
}>()

const statusOptions: SelectOption[] = [
  { label: '全部状态', value: '' },
  { label: '仅看失败 (非 success)', value: 'failed' },
  { label: 'success', value: 'success' },
  { label: 'tool_error', value: 'tool_error' },
  { label: 'exception', value: 'exception' },
  { label: 'rejected', value: 'rejected' },
]

const emit = defineEmits<{
  (e: 'engine-error', message: string): void
}>()

const toast = useToast()
const viewMode = ref<'trace' | 'flat'>('trace')
const loading = ref(true)
const logs = ref<AuditLog[]>([])
const traces = ref<AuditTraceItem[]>([])
const scanTruncated = ref(false)
const services = ref<McpService[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)

const filters = reactive({
  service_id: props.initialServiceId || '',
  tool_name: '',
  status: props.initialStatus || '',
  user_query: '',
  user_question: '',
})
const employeeNameMap = ref<Record<string, string>>({})

function resolveUserIdFilter(input: string): string | undefined {
  const q = input.trim()
  if (!q) return undefined
  if (Object.prototype.hasOwnProperty.call(employeeNameMap.value, q)) {
    return q
  }
  const lower = q.toLowerCase()
  const exactMatched: string[] = []
  const fuzzyMatched: string[] = []
  for (const [empNo, empName] of Object.entries(employeeNameMap.value)) {
    if (empName === q) {
      exactMatched.push(empNo)
    } else if (empName.toLowerCase().includes(lower)) {
      fuzzyMatched.push(empNo)
    }
  }
  if (exactMatched.length > 0) return Array.from(new Set(exactMatched)).join(',')
  if (fuzzyMatched.length > 0) return Array.from(new Set(fuzzyMatched)).join(',')
  return q
}

function formatAuditUser(userId?: string): string {
  if (!userId) return '-'
  const name = employeeNameMap.value[userId]
  return name ? `${name}(${userId})` : userId
}

const serviceOptions = computed<SelectOption[]>(() => [
  { label: '全部服务', value: '' },
  ...services.value.map((svc) => ({ label: svc.name, value: svc.id })),
])

const serviceNameMap = computed(() => new Map(services.value.map((svc) => [svc.id, svc.name])))

const detailModalVisible = ref(false)
const activeLog = ref<AuditLog | null>(null)

let abortController: AbortController | null = null

async function fetchLogs() {
  if (abortController) abortController.abort()
  abortController = new AbortController()
  const signal = abortController.signal
  loading.value = true
  try {
    const queryParams = {
      service_id: filters.service_id || undefined,
      tool_name: filters.tool_name.trim() || undefined,
      status: filters.status || undefined,
      user_id: resolveUserIdFilter(filters.user_query),
      question_keyword: filters.user_question.trim() || undefined,
      limit: pageSize.value,
      offset: (page.value - 1) * pageSize.value,
    }
    const svcPromise = services.value.length
      ? Promise.resolve(services.value)
      : getServices(undefined, signal).catch(() => [])

    if (viewMode.value === 'trace') {
      const [tracesRes, svcRes] = await Promise.all([
        getAuditTraces(queryParams, signal),
        svcPromise,
      ])
      if (signal.aborted) return
      traces.value = tracesRes.items || []
      total.value = tracesRes.total || 0
      scanTruncated.value = Boolean(tracesRes.scan_truncated)
      if (Array.isArray(svcRes)) services.value = svcRes
    } else {
      const [logsRes, svcRes] = await Promise.all([
        getAuditLogs(queryParams, signal),
        svcPromise,
      ])
      if (signal.aborted) return
      logs.value = logsRes.items || []
      total.value = logsRes.total || 0
      scanTruncated.value = false
      if (Array.isArray(svcRes)) services.value = svcRes
    }
  } catch (err: unknown) {
    if (signal.aborted || (err instanceof DOMException && err.name === 'AbortError')) return
    const msg = getMcpErrorMessage(err, '获取审计日志失败')
    if (isMcpEngineUnavailable(err)) emit('engine-error', msg)
    else toast.error(msg)
  } finally {
    if (!signal.aborted) loading.value = false
  }
}

function switchViewMode(mode: 'trace' | 'flat') {
  if (viewMode.value === mode) return
  if (abortController) abortController.abort()
  viewMode.value = mode
  page.value = 1
  scanTruncated.value = false
  void fetchLogs()
}

function openLogDetail(log: AuditLog) {
  activeLog.value = log
  detailModalVisible.value = true
}

function handleSearch() {
  page.value = 1
  void fetchLogs()
}

function handlePageChange(payload: { page: number; pageSize: number }) {
  page.value = payload.page
  pageSize.value = payload.pageSize
  void fetchLogs()
}

function formatArgs(args: Record<string, unknown> | undefined): string {
  if (!args) return '{}'
  return formatDebugResponse(args)
}

const highlightedParamsHtml = computed(() =>
  highlightDebugJson(formatArgs(activeLog.value?.params_summary))
)

const parsedResponseSummary = computed<{ isJson: boolean; html: string; text: string }>(() => {
  const raw = activeLog.value?.response_summary?.trim() || ''
  if (!raw) return { isJson: false, html: '', text: '' }
  try {
    const parsed = JSON.parse(raw)
    if (parsed !== null && typeof parsed === 'object') {
      return {
        isJson: true,
        html: highlightDebugJson(formatDebugResponse(parsed)),
        text: raw,
      }
    }
  } catch {
    // 非 JSON 文本直接原样展示
  }
  return { isJson: false, html: '', text: raw }
})

onMounted(() => {
  void api.getAdminEmployeeNameMap().then((map) => {
    employeeNameMap.value = map || {}
  }).catch(() => ({}))
  void fetchLogs()
})

watch(
  () => [props.initialServiceId, props.initialStatus],
  ([svcId, st]) => {
    let changed = false
    if (svcId !== undefined && svcId !== filters.service_id) {
      filters.service_id = svcId
      changed = true
    }
    if (st !== undefined && st !== filters.status) {
      filters.status = st
      changed = true
    }
    if (changed) {
      page.value = 1
      void fetchLogs()
    }
  }
)

onBeforeUnmount(() => {
  if (abortController) abortController.abort()
})
</script>

<template>
  <div class="mcp-audit-tab">
    <div class="tab-toolbar">
      <div class="filter-row">
        <MdSelect
          v-model="filters.service_id"
          :options="serviceOptions"
          size="sm"
          @change="handleSearch"
        />

        <MdInput
          v-model="filters.tool_name"
          type="search"
          size="sm"
          autocomplete="off"
          name="mcp-audit-tool-search"
          placeholder="按工具名称过滤..."
          class="search-input" @keydown.enter="handleSearch"
        >
          <template #prefix><Search :size="15" /></template>
        </MdInput>

        <MdInput
          v-model="filters.user_query"
          type="search"
          size="sm"
          autocomplete="off"
          name="mcp-audit-user-search"
          placeholder="员工工号或姓名..."
          class="search-input-sm"
          @keydown.enter="handleSearch"
        />

        <MdInput
          v-model="filters.user_question"
          type="search"
          size="sm"
          autocomplete="off"
          name="mcp-audit-question-search"
          placeholder="原话关键字 (user_question)..."
          class="search-input"
          @keydown.enter="handleSearch"
        />

        <MdSelect
          v-model="filters.status"
          :options="statusOptions"
          size="sm"
          @change="handleSearch"
        />

        <div class="quick-status-pills" role="group" aria-label="快捷状态筛选">
          <button
            v-for="pill in [
              { label: '全部', value: '' },
              { label: '仅看失败', value: 'failed' },
              { label: '仅看成功', value: 'success' },
            ]"
            :key="pill.value"
            type="button"
            :class="['quick-pill', { 'is-active': filters.status === pill.value }]"
            @click="
              () => {
                filters.status = pill.value
                handleSearch()
              }
            "
          >
            {{ pill.label }}
          </button>
        </div>

        <MdButton variant="tonal" @click="handleSearch">查询</MdButton>
      </div>

      <div class="toolbar-right">
        <div class="view-mode-switch" role="group" aria-label="审计视图切换">
          <button
            type="button"
            class="view-mode-btn"
            :class="{ 'is-active': viewMode === 'trace' }"
            @click="switchViewMode('trace')"
          >
            按提问聚合
          </button>
          <button
            type="button"
            class="view-mode-btn"
            :class="{ 'is-active': viewMode === 'flat' }"
            @click="switchViewMode('flat')"
          >
            明细流水
          </button>
        </div>

        <MdButton variant="text" :disabled="loading" @click="fetchLogs">
          <RefreshCw :size="15" :class="{ 'is-spinning': loading }" />
          <span>刷新</span>
        </MdButton>
      </div>
    </div>

    <MdCard variant="elevated">
      <McpAuditTraceTable
        v-if="viewMode === 'trace'"
        :traces="traces"
        :loading="loading"
        :service-name-map="serviceNameMap"
        :format-user="formatAuditUser"
        @inspect-log="openLogDetail"
      />
      <template v-else>
        <div v-if="loading && !logs.length" class="empty-box">正在加载审计记录...</div>
        <div v-else-if="!logs.length" class="empty-box">暂无匹配的调用审计记录</div>
        <div v-else class="table-wrap">
          <table class="m3-native-table">
            <thead>
              <tr>
                <th>时间</th>
                <th>调用主体</th>
                <th>用户原话</th>
                <th>来源 IP</th>
                <th>服务 / 工具</th>
                <th>客户端</th>
                <th>状态</th>
                <th>耗时</th>
                <th>详情</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in logs" :key="item.id">
                <td class="mono sub-text time-col">
                  <span class="time-date">{{ formatBeijingTime(item.timestamp).split(' ')[0] }}</span>
                  <span class="time-clock">{{ formatBeijingTime(item.timestamp).split(' ')[1] || '' }}</span>
                </td>
                <td class="nowrap">{{ formatAuditUser(item.user_id) }}</td>
                <td class="question-cell">
                  <span class="question-clamp" :title="item.user_question || ''">
                    {{ item.user_question || '-' }}
                  </span>
                </td>
                <td class="mono sub-text nowrap">{{ item.client_ip || '-' }}</td>
                <td class="tool-col">
                  <div class="tool-cell">
                    <strong class="truncate" :title="item.tool_name">{{ item.tool_name }}</strong>
                    <span class="sub-text truncate" :title="serviceNameMap.get(item.service_id) || item.service_id">
                      {{ serviceNameMap.get(item.service_id) || item.service_id }}
                    </span>
                  </div>
                </td>
                <td class="nowrap">
                  <span class="tag-pill">{{ item.client_id || '-' }}</span>
                </td>
                <td class="status-col">
                  <span
                    class="status-soft"
                    :class="item.result_status.toLowerCase() === 'success' ? 'st-success' : 'st-error'"
                    :title="item.result_status"
                  >
                    <i class="status-dot" />
                    <span class="status-text">{{ item.result_status }}</span>
                  </span>
                </td>
                <td class="mono nowrap num-col">{{ item.duration_ms }} ms</td>
                <td>
                  <MdButton variant="text" @click="openLogDetail(item)">
                    <Eye :size="14" />
                    <span>查看</span>
                  </MdButton>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>

      <div v-if="total > 0" class="pagination-wrap">
        <span v-if="viewMode === 'trace' && scanTruncated" class="scan-truncated-hint">
          仅聚合最近 5000 条调用记录，建议缩小筛选条件
        </span>
        <MdPagination :page="page" :page-size="pageSize" :total="total" @change="handlePageChange" />
      </div>
    </MdCard>

    <AdaptiveModal v-model="detailModalVisible" title="调用审计详情" max-width="640px">
      <div v-if="activeLog" class="audit-detail">
        <div class="kv-grid">
          <div class="kv-item">
            <span class="kv-label">调用时间</span>
            <span class="kv-val mono">{{ formatBeijingTime(activeLog.timestamp) }}</span>
          </div>
          <div class="kv-item">
            <span class="kv-label">调用主体</span>
            <span class="kv-val">{{ formatAuditUser(activeLog.user_id) }}</span>
          </div>
          <div class="kv-item">
            <span class="kv-label">来源 IP</span>
            <span class="kv-val mono">{{ activeLog.client_ip || '-' }}</span>
          </div>
          <div class="kv-item">
            <span class="kv-label">客户端</span>
            <span class="kv-val">{{ activeLog.client_id || '-' }}</span>
          </div>
          <div class="kv-item">
            <span class="kv-label">所属服务</span>
            <span class="kv-val">{{ serviceNameMap.get(activeLog.service_id) || activeLog.service_id }}</span>
          </div>
          <div class="kv-item">
            <span class="kv-label">工具名称</span>
            <span class="kv-val mono break-all-cell">{{ activeLog.tool_name }}</span>
          </div>
          <div class="kv-item">
            <span class="kv-label">执行状态</span>
            <span class="kv-val">{{ activeLog.result_status }}</span>
          </div>
          <div class="kv-item">
            <span class="kv-label">耗时</span>
            <span class="kv-val mono">{{ activeLog.duration_ms }} ms</span>
          </div>
        </div>
        <div class="detail-block">
          <strong>用户原话 (User Question)</strong>
          <div v-if="!activeLog.user_question" class="empty-inline">无用户原话记录</div>
          <pre v-else class="detail-pre question-full">{{ activeLog.user_question }}</pre>
        </div>
        <div class="detail-block">
          <strong>脱敏入参 (Params Summary)</strong>
          <div
            v-if="!activeLog.params_summary || Object.keys(activeLog.params_summary).length === 0"
            class="empty-params-hint"
          >
            无调用入参
          </div>
          <!-- eslint-disable-next-line vue/no-v-html -->
          <pre v-else class="detail-pre"><code v-html="highlightedParamsHtml"></code></pre>
        </div>
        <div class="detail-block">
          <strong>响应 / 错误摘要 (Response Summary)</strong>
          <div
            v-if="!activeLog.response_summary"
            class="empty-params-hint"
          >
            无返回摘要
          </div>
          <!-- eslint-disable-next-line vue/no-v-html -->
          <pre v-else-if="parsedResponseSummary.isJson" class="detail-pre"><code v-html="parsedResponseSummary.html"></code></pre>
          <pre v-else class="detail-pre"><code>{{ parsedResponseSummary.text }}</code></pre>
        </div>
      </div>
      <template #actions>
        <div class="modal-footer-actions">
          <MdButton variant="filled" @click="detailModalVisible = false">关闭</MdButton>
        </div>
      </template>
    </AdaptiveModal>
  </div>
</template>

<style scoped>
.mcp-audit-tab {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.tab-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.filter-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.search-input { width: 220px; max-width: 100%; }

.table-wrap {
  overflow-x: auto;
}

.m3-native-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.m3-native-table th,
.m3-native-table td {
  padding: 12px 10px;
  text-align: left;
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
}

.m3-native-table th {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
  white-space: nowrap;
}

.nowrap {
  white-space: nowrap;
}

.num-col {
  text-align: right !important;
  font-variant-numeric: tabular-nums;
}

.time-col {
  white-space: nowrap;
  line-height: 1.35;
}

.time-date,
.time-clock {
  display: block;
}

.time-clock {
  opacity: 0.8;
}

.tool-col {
  min-width: 180px;
  max-width: 240px;
}

.tool-cell {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.truncate {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.question-cell {
  min-width: 180px;
  max-width: 280px;
}

.question-clamp {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  line-height: 1.45;
  color: var(--md-sys-color-on-surface);
}

.status-col {
  max-width: 340px;
  min-width: 110px;
}

.sub-text {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.tag-pill {
  display: inline-block;
  white-space: nowrap;
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 12px;
  font-weight: 600;
  background-color: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface-variant);
}

.status-soft {
  display: inline-flex;
  align-items: flex-start;
  gap: 6px;
  max-width: 340px;
  padding: 3px 8px;
  border-radius: 6px;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.4;
}

.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 999px;
  margin-top: 5px;
  flex-shrink: 0;
  background: currentColor;
}

.status-text {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-word;
}

.status-soft.st-success {
  background-color: var(--sys-status-success-bg);
  color: var(--sys-status-success-text);
}

.status-soft.st-error {
  background-color: var(--sys-status-danger-bg);
  color: var(--sys-status-danger-text);
}

.toolbar-right {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}

.view-mode-switch {
  display: inline-flex;
  align-items: center;
  padding: 2px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-surface-container-high);
}

.view-mode-btn {
  border: none;
  border-radius: var(--md-sys-shape-corner-full);
  padding: 5px 12px;
  font-size: 12px;
  font-weight: 500;
  background: transparent;
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.view-mode-btn.is-active {
  background-color: var(--md-sys-color-primary);
  color: var(--md-sys-color-on-primary);
  font-weight: 600;
}

.pagination-wrap {
  margin-top: 14px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.scan-truncated-hint {
  font-size: 12px;
  color: var(--sys-status-warning-text);
}

.audit-detail {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.kv-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 16px;
  padding: 12px 14px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-surface-container-low);
  font-size: 12px;
}

.kv-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.kv-label {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.kv-val {
  color: var(--md-sys-color-on-surface);
  font-weight: 500;
}

.break-all-cell {
  word-break: break-all;
}

.empty-params-hint {
  padding: 14px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface-variant);
  font-size: 12px;
  text-align: center;
}

.detail-block {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 12px;
}

.detail-pre {
  margin: 0;
  padding: 12px 14px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface);
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12px;
  line-height: 1.6;
  overflow: auto;
  max-height: 360px;
  white-space: pre-wrap;
  word-break: break-word;
}

.detail-pre :deep(.json-key) {
  color: var(--md-sys-color-primary);
  font-weight: 600;
}

.detail-pre :deep(.json-string) {
  color: var(--sys-status-success-text);
}

.detail-pre :deep(.json-number),
.detail-pre :deep(.json-boolean) {
  color: var(--sys-status-warning-text);
}

.detail-pre :deep(.json-null) {
  color: var(--md-sys-color-on-surface-variant);
}

.error-box {
  padding: 10px 12px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--sys-status-danger-bg);
  color: var(--sys-status-danger-text);
  font-size: 12px;
}

.modal-footer-actions {
  display: flex;
  justify-content: flex-end;
}

.empty-box {
  padding: 28px;
  text-align: center;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.is-spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}
.quick-status-pills {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.quick-pill {
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: var(--md-sys-shape-corner-full);
  padding: 5px 12px;
  font-size: 12px;
  background: transparent;
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
}

.quick-pill.is-active {
  background: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
  border-color: transparent;
  font-weight: 600;
}

.search-input-sm {
  width: 165px;
}

.question-cell {
  max-width: 240px;
}

.question-clamp {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12.5px;
  line-height: 1.4;
  color: var(--md-sys-color-on-surface);
  word-break: break-word;
}

.question-full {
  white-space: pre-wrap;
  word-break: break-word;
}
</style>
