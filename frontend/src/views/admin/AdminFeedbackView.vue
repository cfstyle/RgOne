<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { CheckCircle2, MessageSquarePlus, RotateCcw } from 'lucide-vue-next'
import { AdaptiveModal, MdButton, MdCard, MdSelect, useToast, type SelectOption } from '@/components/m3'
import { api, type FeedbackCategory, type FeedbackItem, type FeedbackStatus } from '@/api'
import { formatBeijingTime } from '@/utils/datetime'

const toast = useToast()

const statusFilter = ref<'all' | FeedbackStatus>('all')
const loading = ref(false)
const items = ref<FeedbackItem[]>([])
const openCount = ref(0)

const editing = ref<FeedbackItem | null>(null)
const editStatus = ref<FeedbackStatus>('resolved')
const editNote = ref('')
const saving = ref(false)

const statusOptions: SelectOption[] = [
  { label: '待处理', value: 'open' },
  { label: '已处理', value: 'resolved' },
]

const categoryLabels: Record<FeedbackCategory, string> = {
  suggestion: '功能建议',
  bug: '问题反馈',
  wish: '新能力许愿',
}

async function loadFeedback() {
  loading.value = true
  try {
    const res = await api.getAdminFeedback(statusFilter.value === 'all' ? undefined : statusFilter.value)
    items.value = res.items || []
    openCount.value = res.open_count || 0
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : '加载反馈列表失败')
  } finally {
    loading.value = false
  }
}

function changeFilter(next: 'all' | FeedbackStatus) {
  statusFilter.value = next
  void loadFeedback()
}

async function quickResolve(row: FeedbackItem) {
  const nextStatus: FeedbackStatus = row.status === 'open' ? 'resolved' : 'open'
  try {
    await api.updateAdminFeedback(row.id, { status: nextStatus })
    toast.success(nextStatus === 'resolved' ? '已标记为已处理' : '已重新打开反馈')
    window.dispatchEvent(new CustomEvent('rgone:admin-badges-refresh'))
    await loadFeedback()
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : '更新反馈状态失败')
  }
}

function openProcessModal(row: FeedbackItem) {
  editing.value = row
  editStatus.value = row.status === 'open' ? 'resolved' : row.status
  editNote.value = row.admin_note || ''
}

async function saveProcess() {
  if (!editing.value || saving.value) return
  saving.value = true
  try {
    await api.updateAdminFeedback(editing.value.id, {
      status: editStatus.value,
      admin_note: editNote.value.trim(),
    })
    editing.value = null
    toast.success('反馈处理记录已保存')
    window.dispatchEvent(new CustomEvent('rgone:admin-badges-refresh'))
    await loadFeedback()
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : '保存处理备注失败')
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  void loadFeedback()
})
</script>

<template>
  <div class="admin-feedback-view">
    <div class="page-top-bar">
      <div>
        <h2 class="page-title">员工意见与需求反馈</h2>
        <p class="page-desc">收集来自门户与 DSH 工作台的使用反馈与新能力许愿</p>
      </div>

      <div class="filter-pills" role="group" aria-label="反馈状态筛选">
        <button
          type="button"
          class="filter-pill md-state-layer"
          :class="{ 'is-active': statusFilter === 'all' }"
          @click="changeFilter('all')"
        >
          全部
        </button>
        <button
          type="button"
          class="filter-pill md-state-layer"
          :class="{ 'is-active': statusFilter === 'open' }"
          @click="changeFilter('open')"
        >
          待处理 ({{ openCount }})
        </button>
        <button
          type="button"
          class="filter-pill md-state-layer"
          :class="{ 'is-active': statusFilter === 'resolved' }"
          @click="changeFilter('resolved')"
        >
          已处理
        </button>
      </div>
    </div>

    <MdCard variant="elevated" class="feedback-table-card">
      <div class="table-scroll">
        <table class="m3-admin-table">
          <thead>
            <tr>
              <th>提交员工</th>
              <th>类型</th>
              <th>反馈内容</th>
              <th>来源页面</th>
              <th>状态</th>
              <th>提交时间</th>
              <th style="text-align: right">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="loading && !items.length">
              <td colspan="7" class="empty-cell">正在加载反馈列表…</td>
            </tr>
            <tr v-else-if="!items.length">
              <td colspan="7" class="empty-cell">暂无匹配的反馈记录</td>
            </tr>
            <tr v-for="row in items" :key="row.id">
              <td>
                <div class="emp-cell">
                  <strong>{{ row.emp_name || row.emp_no }}</strong>
                  <small class="tabular-nums">{{ row.emp_no }}<span v-if="row.department"> · {{ row.department }}</span></small>
                </div>
              </td>
              <td>
                <span :class="['cat-pill', `cat-pill--${row.category}`]">
                  {{ categoryLabels[row.category] || row.category }}
                </span>
              </td>
              <td class="content-cell">
                <p class="content-text">{{ row.content }}</p>
                <p v-if="row.admin_note" class="admin-note-line">备注：{{ row.admin_note }}</p>
              </td>
              <td>
                <code class="page-code">{{ row.page_context || '/' }}</code>
              </td>
              <td>
                <span :class="['status-pill', row.status === 'resolved' ? 'success' : 'warning']">
                  {{ row.status === 'resolved' ? '已处理' : '待处理' }}
                </span>
              </td>
              <td class="time-cell tabular-nums">{{ formatBeijingTime(row.created_at) }}</td>
              <td style="text-align: right">
                <div class="row-actions">
                  <MdButton
                    v-if="row.status === 'open'"
                    variant="tonal"
                    class="compact-op-btn"
                    @click="quickResolve(row)"
                  >
                    <template #icon><CheckCircle2 :size="14" /></template>
                    已处理
                  </MdButton>
                  <MdButton
                    v-else
                    variant="outlined"
                    class="compact-op-btn"
                    @click="quickResolve(row)"
                  >
                    <template #icon><RotateCcw :size="14" /></template>
                    重开
                  </MdButton>
                  <MdButton
                    variant="text"
                    class="compact-op-btn"
                    @click="openProcessModal(row)"
                  >
                    <template #icon><MessageSquarePlus :size="14" /></template>
                    备注
                  </MdButton>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </MdCard>

    <AdaptiveModal
      :model-value="!!editing"
      title="处理反馈与备注"
      max-width="500px"
      @update:model-value="val => !saving && !val && (editing = null)"
    >
      <div v-if="editing" class="process-form">
        <div class="process-quote">
          <span class="process-meta">{{ editing.emp_name }} ({{ editing.emp_no }}) · {{ categoryLabels[editing.category] }}</span>
          <p>{{ editing.content }}</p>
        </div>

        <div class="process-field">
          <span class="process-label">处理状态</span>
          <MdSelect v-model="editStatus" :options="statusOptions" :disabled="saving" />
        </div>

        <label class="process-field">
          <span class="process-label">管理员处理备注</span>
          <textarea
            v-model="editNote"
            class="process-textarea"
            rows="4"
            maxlength="2000"
            :disabled="saving"
            placeholder="记录处理方案、上线版本或跟进情况…"
          />
        </label>
      </div>

      <template #actions>
        <MdButton variant="text" :disabled="saving" @click="editing = null">取消</MdButton>
        <MdButton :disabled="saving" @click="saveProcess">{{ saving ? '保存中…' : '保存处理' }}</MdButton>
      </template>
    </AdaptiveModal>
  </div>
</template>

<style scoped>
.admin-feedback-view {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.page-top-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 14px;
}

.page-title {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.page-desc {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.filter-pills {
  display: flex;
  align-items: center;
  gap: 8px;
}

.filter-pill {
  appearance: none;
  padding: 6px 14px;
  border-radius: var(--md-sys-shape-corner-full);
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface-container-low);
  color: var(--md-sys-color-on-surface-variant);
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
}

.filter-pill.is-active {
  background: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
  border-color: transparent;
  font-weight: 600;
}

.feedback-table-card {
  --md-card-padding: 0px;
  overflow: hidden;
}

.table-scroll {
  overflow-x: auto;
}

.m3-admin-table {
  width: 100%;
  border-collapse: collapse;
  text-align: left;
  font-size: 13px;
}

.m3-admin-table th {
  padding: 12px 14px;
  background-color: var(--md-sys-color-surface-container-low);
  font-weight: 600;
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
  white-space: nowrap;
}

.m3-admin-table td {
  padding: 12px 14px;
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
  color: var(--md-sys-color-on-surface);
  vertical-align: top;
}

.emp-cell {
  display: grid;
  gap: 2px;
  white-space: nowrap;
}

.emp-cell small {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.cat-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}

.cat-pill--suggestion {
  background: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
}

.cat-pill--bug {
  background: var(--md-sys-color-error-container);
  color: var(--md-sys-color-on-error-container);
}

.cat-pill--wish {
  background: var(--md-sys-color-tertiary-container);
  color: var(--md-sys-color-on-tertiary-container);
}

.content-cell {
  min-width: 240px;
  max-width: 440px;
}

.content-text {
  margin: 0;
  line-height: 1.5;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.admin-note-line {
  margin: 6px 0 0;
  padding: 6px 8px;
  border-radius: 6px;
  background: var(--md-sys-color-surface-container-low);
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.page-code {
  font-size: 12px;
  padding: 2px 6px;
  border-radius: 6px;
  background: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface-variant);
  white-space: nowrap;
}

.time-cell {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
  white-space: nowrap;
}

.row-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
}

.compact-op-btn {
  height: 30px;
  padding: 0 10px;
  font-size: 12px;
}

.empty-cell {
  text-align: center;
  padding: 40px;
  color: var(--md-sys-color-on-surface-variant);
}

.process-form {
  display: grid;
  gap: 14px;
}

.process-quote {
  display: grid;
  gap: 6px;
  padding: 10px 12px;
  border-radius: var(--md-sys-shape-corner-small);
  background: var(--md-sys-color-surface-container-low);
  border: 1px solid var(--md-sys-color-outline-variant);
}

.process-quote p {
  margin: 0;
  font-size: 13px;
  line-height: 1.5;
}

.process-meta {
  font-size: 12px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface-variant);
}

.process-field {
  display: grid;
  gap: 6px;
}

.process-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.process-textarea {
  width: 100%;
  padding: 10px 12px;
  border-radius: var(--md-sys-shape-corner-small);
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface);
  font-family: inherit;
  font-size: 13px;
  line-height: 1.5;
  resize: vertical;
  outline: none;
}

.process-textarea:focus {
  border-color: var(--md-sys-color-primary);
}
</style>
