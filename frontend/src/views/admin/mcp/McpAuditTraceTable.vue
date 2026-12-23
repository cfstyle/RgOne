<script setup lang="ts">
import { ref } from 'vue'
import { ChevronDown, ChevronRight, Copy, Download, Eye } from 'lucide-vue-next'
import MdButton from '@/components/m3/MdButton.vue'
import { useToast } from '@/composables/useToast'
import { copyToClipboard } from '@/utils/clipboard'
import { formatBeijingTime } from '@/utils/datetime'
import type { AuditLog, AuditTraceItem, AuditTraceOverallStatus } from '@/types/mcp'

const props = defineProps<{
  traces: AuditTraceItem[]
  loading: boolean
  serviceNameMap: Map<string, string>
  formatUser: (userId?: string) => string
}>()

const emit = defineEmits<{
  (e: 'inspect-log', log: AuditLog): void
}>()

const toast = useToast()
const expandedKeys = ref<Set<string>>(new Set())

function toggleExpand(traceKey: string) {
  const next = new Set(expandedKeys.value)
  if (next.has(traceKey)) {
    next.delete(traceKey)
  } else {
    next.add(traceKey)
  }
  expandedKeys.value = next
}

function isExpanded(traceKey: string): boolean {
  return expandedKeys.value.has(traceKey)
}

function getServiceName(serviceId: string): string {
  return props.serviceNameMap.get(serviceId) || serviceId
}

function getAllServiceNames(services: string[]): string {
  return services.map((id) => getServiceName(id)).join(' → ')
}

function formatTimeDate(ts: string): string {
  return formatBeijingTime(ts).split(' ')[0] || ''
}

function formatTimeClock(ts: string): string {
  return formatBeijingTime(ts).split(' ')[1] || ''
}

function getOverallStatusMeta(status: AuditTraceOverallStatus): { label: string; cls: string } {
  if (status === 'success') return { label: '全部成功', cls: 'st-success' }
  if (status === 'recovered') return { label: '含失败重试', cls: 'st-warning' }
  return { label: '存在失败', cls: 'st-danger' }
}

function isStepSuccess(status: string): boolean {
  return status.toLowerCase() === 'success'
}

function buildEvalCasePayload(trace: AuditTraceItem) {
  const expectedToolsAny = Array.from(new Set(trace.steps.map((s) => s.tool_name).filter(Boolean)))
  return {
    case_id: `trace_${trace.trace_key}`,
    source: 'audit_trace',
    emp_no: trace.user_id,
    user_question: trace.user_question || '',
    reference_trace: {
      started_at: trace.started_at,
      ended_at: trace.ended_at,
      step_count: trace.step_count,
      overall_status: trace.overall_status,
      total_duration_ms: trace.total_duration_ms,
      services: trace.services,
      steps: trace.steps.map((step, index) => ({
        step: index + 1,
        timestamp: step.timestamp,
        service_id: step.service_id,
        tool_name: step.tool_name,
        arguments: step.params_summary || {},
        result_status: step.result_status,
        duration_ms: step.duration_ms,
      })),
    },
    assertions: {
      expected_services: trace.services,
      expected_tools_any: expectedToolsAny,
      forbid_unrecovered_error: true,
      notes: '',
    },
  }
}

async function handleCopyEvalCase(trace: AuditTraceItem) {
  const jsonText = JSON.stringify(buildEvalCasePayload(trace), null, 2)
  const ok = await copyToClipboard(jsonText)
  if (ok) {
    toast.success('已复制 L2 评测用例 JSON')
  }
}

function handleDownloadEvalCase(trace: AuditTraceItem) {
  const jsonText = JSON.stringify(buildEvalCasePayload(trace), null, 2)
  const blob = new Blob([jsonText], { type: 'application/json;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  const safeKey = trace.trace_key.replace(/[^A-Za-z0-9_-]/g, '_')
  anchor.href = url
  anchor.download = `l2_case_${safeKey}.json`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  toast.success('已下载 L2 评测用例 JSON')
}
</script>

<template>
  <div v-if="loading && !traces.length" class="empty-box">正在加载聚合调用记录...</div>
  <div v-else-if="!traces.length" class="empty-box">暂无匹配的调用轨迹记录</div>
  <div v-else class="trace-table-wrap">
    <table class="m3-trace-table">
      <thead>
        <tr>
          <th class="col-expand" aria-label="展开" />
          <th>时间</th>
          <th>调用主体</th>
          <th>用户原话</th>
          <th>涉及服务</th>
          <th>调用步数</th>
          <th>整体状态</th>
          <th class="num-col">总耗时</th>
          <th class="col-actions">操作</th>
        </tr>
      </thead>
      <tbody>
        <template v-for="trace in traces" :key="trace.trace_key">
          <tr
            class="trace-row md-state-layer"
            :class="{ 'is-expanded': isExpanded(trace.trace_key) }"
            @click="toggleExpand(trace.trace_key)"
          >
            <td class="col-expand">
              <button
                type="button"
                class="expand-btn"
                :aria-expanded="isExpanded(trace.trace_key)"
                :aria-label="isExpanded(trace.trace_key) ? '收起时间线' : '展开时间线'"
                @click.stop="toggleExpand(trace.trace_key)"
              >
                <ChevronDown v-if="isExpanded(trace.trace_key)" :size="16" />
                <ChevronRight v-else :size="16" />
              </button>
            </td>

            <td class="mono sub-text time-col">
              <span class="time-date">{{ formatTimeDate(trace.started_at) }}</span>
              <span v-if="trace.step_count <= 1" class="time-clock">
                {{ formatTimeClock(trace.started_at) }}
              </span>
              <span v-else class="time-clock">
                {{ formatTimeClock(trace.started_at) }} ~ {{ formatTimeClock(trace.ended_at) }}
              </span>
            </td>

            <td class="nowrap">{{ formatUser(trace.user_id) }}</td>

            <td class="question-cell">
              <span
                v-if="trace.user_question && trace.user_question.trim()"
                class="question-clamp"
                :title="trace.user_question"
              >
                {{ trace.user_question }}
              </span>
              <span v-else class="empty-question">无提问记录</span>
            </td>

            <td class="nowrap">
              <div
                class="services-cell"
                :title="getAllServiceNames(trace.services)"
              >
                <span class="service-chip">
                  {{ trace.services[0] ? getServiceName(trace.services[0]) : '-' }}
                </span>
                <span v-if="trace.services.length > 1" class="service-more-chip">
                  +{{ trace.services.length - 1 }}
                </span>
              </div>
            </td>

            <td class="nowrap">
              <span
                class="step-count-badge"
                :class="trace.step_count > 1 ? 'is-multi' : 'is-single'"
              >
                {{ trace.step_count }} 步
              </span>
            </td>

            <td class="nowrap">
              <span class="status-pill" :class="getOverallStatusMeta(trace.overall_status).cls">
                <i class="status-dot" />
                <span>{{ getOverallStatusMeta(trace.overall_status).label }}</span>
              </span>
            </td>

            <td class="mono nowrap num-col">{{ trace.total_duration_ms }} ms</td>

            <td class="col-actions" @click.stop>
              <MdButton variant="text" @click="handleCopyEvalCase(trace)">
                <Copy :size="14" />
                <span>导出用例</span>
              </MdButton>
            </td>
          </tr>

          <tr v-if="isExpanded(trace.trace_key)" class="trace-detail-row">
            <td colspan="9" class="trace-detail-cell">
              <div class="timeline-panel">
                <div class="timeline-list">
                  <div
                    v-for="(step, idx) in trace.steps"
                    :key="step.id"
                    class="timeline-item"
                  >
                    <div class="timeline-rail" aria-hidden="true">
                      <span
                        class="rail-dot"
                        :class="isStepSuccess(step.result_status) ? 'st-success' : 'st-danger'"
                      />
                      <span v-if="idx < trace.steps.length - 1" class="rail-line" />
                    </div>

                    <div class="timeline-content">
                      <span class="step-index mono">#{{ idx + 1 }}</span>
                      <span class="step-time mono sub-text">
                        {{ formatTimeClock(step.timestamp) }}
                      </span>
                      <span class="step-service-tag">
                        {{ getServiceName(step.service_id) }}
                      </span>
                      <code class="step-tool-name" :title="step.tool_name">
                        {{ step.tool_name }}
                      </code>
                      <span
                        class="status-pill step-status"
                        :class="isStepSuccess(step.result_status) ? 'st-success' : 'st-danger'"
                        :title="step.result_status"
                      >
                        <i class="status-dot" />
                        <span class="step-status-text">{{ step.result_status }}</span>
                      </span>
                      <span class="step-duration mono num-col">{{ step.duration_ms }} ms</span>
                      <MdButton variant="text" @click="emit('inspect-log', step)">
                        <Eye :size="14" />
                        <span>查看</span>
                      </MdButton>
                    </div>
                  </div>
                </div>

                <div class="timeline-footer">
                  <span class="timeline-summary">
                    共 {{ trace.step_count }} 步 · 涉及 {{ trace.services.length }} 个服务 · 失败
                    {{ trace.failed_count }} 步 · 总耗时 {{ trace.total_duration_ms }} ms
                  </span>
                  <div class="timeline-actions">
                    <MdButton variant="tonal" @click="handleCopyEvalCase(trace)">
                      <Copy :size="14" />
                      <span>复制 L2 评测用例 JSON</span>
                    </MdButton>
                    <MdButton variant="outlined" @click="handleDownloadEvalCase(trace)">
                      <Download :size="14" />
                      <span>下载 JSON</span>
                    </MdButton>
                  </div>
                </div>
              </div>
            </td>
          </tr>
        </template>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.trace-table-wrap {
  overflow-x: auto;
}

.m3-trace-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.m3-trace-table th,
.m3-trace-table td {
  padding: 12px 10px;
  text-align: left;
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
}

.m3-trace-table th {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
  white-space: nowrap;
}

.col-expand {
  width: 36px;
  padding-right: 2px !important;
}

.col-actions {
  white-space: nowrap;
  text-align: right !important;
}

.expand-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border: none;
  border-radius: var(--md-sys-shape-corner-full);
  background: transparent;
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
}

.expand-btn:hover {
  background: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface);
}

.trace-row {
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.trace-row.is-expanded {
  background-color: var(--md-sys-color-surface-container-lowest);
}

.trace-detail-row td.trace-detail-cell {
  padding: 0 12px 14px 44px;
  background-color: var(--md-sys-color-surface-container-lowest);
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
}

.timeline-panel {
  border-radius: var(--md-sys-shape-corner-medium);
  background-color: var(--md-sys-color-surface-container-low);
  padding: 12px 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.timeline-list {
  display: flex;
  flex-direction: column;
}

.timeline-item {
  display: flex;
  align-items: stretch;
  gap: 12px;
  min-height: 38px;
}

.timeline-rail {
  width: 14px;
  display: flex;
  flex-direction: column;
  align-items: center;
  flex-shrink: 0;
  padding-top: 12px;
}

.rail-dot {
  width: 8px;
  height: 8px;
  border-radius: 999px;
  flex-shrink: 0;
}

.rail-dot.st-success {
  background-color: var(--sys-status-success-text);
}

.rail-dot.st-danger {
  background-color: var(--sys-status-danger-text);
}

.rail-line {
  flex: 1;
  width: 2px;
  margin-top: 4px;
  background-color: var(--md-sys-color-outline-variant);
}

.timeline-content {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 4px 0;
  flex-wrap: wrap;
}

.step-index {
  min-width: 26px;
  font-size: 12px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface-variant);
}

.step-time {
  min-width: 62px;
}

.step-service-tag {
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 11.5px;
  font-weight: 600;
  background-color: var(--md-sys-color-secondary-container);
  color: var(--md-sys-color-on-secondary-container);
  white-space: nowrap;
}

.step-tool-name {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12.5px;
  color: var(--md-sys-color-on-surface);
  background-color: var(--md-sys-color-surface-container);
  padding: 2px 6px;
  border-radius: 4px;
  max-width: 320px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.step-status {
  max-width: 220px;
}

.step-status-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.step-duration {
  margin-left: auto;
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.timeline-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--md-sys-color-outline-variant);
  flex-wrap: wrap;
}

.timeline-summary {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
  font-variant-numeric: tabular-nums;
}

.timeline-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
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

.sub-text {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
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
  text-overflow: ellipsis;
  font-size: 12.5px;
  line-height: 1.4;
  color: var(--md-sys-color-on-surface);
  word-break: break-word;
}

.empty-question {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
  opacity: 0.75;
}

.services-cell {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.service-chip {
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 12px;
  background-color: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface);
}

.service-more-chip {
  padding: 1px 6px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 11px;
  font-weight: 600;
  background-color: var(--md-sys-color-secondary-container);
  color: var(--md-sys-color-on-secondary-container);
}

.step-count-badge {
  display: inline-block;
  padding: 2px 9px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.step-count-badge.is-multi {
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
}

.step-count-badge.is-single {
  background-color: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface-variant);
}

.status-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 9px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.3;
  white-space: nowrap;
}

.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 999px;
  flex-shrink: 0;
  background: currentColor;
}

.status-pill.st-success {
  background-color: var(--sys-status-success-bg);
  color: var(--sys-status-success-text);
}

.status-pill.st-warning {
  background-color: var(--sys-status-warning-bg);
  color: var(--sys-status-warning-text);
}

.status-pill.st-danger {
  background-color: var(--sys-status-danger-bg);
  color: var(--sys-status-danger-text);
}

.empty-box {
  padding: 28px;
  text-align: center;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}
</style>
