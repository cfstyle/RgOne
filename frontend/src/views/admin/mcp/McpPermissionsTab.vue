<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { Check, Plus, RefreshCw, Search, ShieldOff, X } from 'lucide-vue-next'
import AdaptiveModal from '@/components/m3/AdaptiveModal.vue'
import MdButton from '@/components/m3/MdButton.vue'
import MdCard from '@/components/m3/MdCard.vue'
import MdInput from '@/components/m3/MdInput.vue'
import MdPagination from '@/components/m3/MdPagination.vue'
import MdSelect, { type SelectOption } from '@/components/m3/MdSelect.vue'
import MdSwitch from '@/components/m3/MdSwitch.vue'
import { useToast } from '@/composables/useToast'
import { useAuthStore } from '@/stores/auth'
import { api } from '@/api'
import { formatBeijingTime } from '@/utils/datetime'
import {
  createAdminGrant,
  getAdminGrants,
  getAdminPermissionRequests,
  getMcpErrorMessage,
  getServices,
  isMcpEngineUnavailable,
  listTools,
  reviewAdminPermissionRequest,
  revokeAdminGrant,
} from '@/api/mcp'
import type { AdminGrant, McpService, PermissionRequest, RegisteredTool } from '@/types/mcp'

const emit = defineEmits<{
  (e: 'engine-error', message: string): void
}>()

const toast = useToast()
const authStore = useAuthStore()
const activeMainTab = ref<'requests' | 'grants'>('requests')

const loading = ref(true)
const requests = ref<PermissionRequest[]>([])
const statusFilter = ref<'pending' | 'approved' | 'rejected' | 'all'>('pending')
const page = ref(1)
const pageSize = ref(20)
const employeeNameMap = ref<Record<string, string>>({})

// 已生效权限管控状态
const grantsLoading = ref(false)
const grants = ref<AdminGrant[]>([])
const grantsTotal = ref(0)
const grantsPage = ref(1)
const grantsPageSize = ref(20)
const grantFilters = reactive({
  user_query: '',
  service_id: '',
  tool_name: '',
})
const services = ref<McpService[]>([])
const revokeModalVisible = ref(false)
const revokingGrant = ref<AdminGrant | null>(null)
const revokingSubmitting = ref(false)

// 直接授予权限弹窗状态
const grantModalVisible = ref(false)
const grantForm = reactive({
  user_id: '',
  service_id: '',
  tool_ids: [] as string[],
  reason: '管理员后台直接授权',
})
const grantServiceTools = ref<RegisteredTool[]>([])
const loadingGrantTools = ref(false)
const creatingGrant = ref(false)

const reviewModalVisible = ref(false)
const reviewingReq = ref<PermissionRequest | null>(null)
const reviewAction = ref<'approved' | 'rejected'>('approved')
const reviewComment = ref('')
const submittingReview = ref(false)

let abortController: AbortController | null = null

const filteredRequests = computed(() => {
  if (statusFilter.value === 'all') return requests.value
  return requests.value.filter((item) => item.status === statusFilter.value)
})

const paginatedRequests = computed(() => {
  const start = (page.value - 1) * pageSize.value
  return filteredRequests.value.slice(start, start + pageSize.value)
})

watch(statusFilter, () => {
  page.value = 1
})

function handlePageChange(payload: { page: number; pageSize: number }) {
  page.value = payload.page
  pageSize.value = payload.pageSize
}

function formatRequestUser(req: PermissionRequest): string {
  const name = employeeNameMap.value[req.user_id] || req.user_name
  if (name && name !== req.user_id) {
    return `${name}(${req.user_id})`
  }
  return req.user_id || '-'
}

function formatGrantUser(grant: AdminGrant): string {
  const name = employeeNameMap.value[grant.user_id] || grant.user_name
  if (name && name !== grant.user_id) {
    return `${name}(${grant.user_id})`
  }
  return grant.user_id || '-'
}

function resolveUserQuery(input: string): string | undefined {
  const q = input.trim()
  if (!q) return undefined
  for (const [empNo, empName] of Object.entries(employeeNameMap.value)) {
    if (empName === q) return empNo
  }
  return q
}

const serviceOptions = computed<SelectOption[]>(() => [
  { label: '全部服务', value: '' },
  ...services.value.map((svc) => ({ label: svc.name, value: svc.id })),
])

const grantServiceSelectOptions = computed<SelectOption[]>(() =>
  services.value.map((svc) => ({ label: `${svc.name} (${svc.id})`, value: svc.id }))
)

const serviceNameMap = computed(() => new Map(services.value.map((svc) => [svc.id, svc.name])))

const employeeOptions = computed(() =>
  Object.entries(employeeNameMap.value).map(([empNo, name]) => ({
    empNo,
    label: `${name} (${empNo})`,
  }))
)

async function ensureServicesLoaded() {
  if (services.value.length > 0) return
  try {
    services.value = await getServices()
  } catch {
    // 忽略降级
  }
}

async function fetchGrants() {
  grantsLoading.value = true
  try {
    await ensureServicesLoaded()
    const res = await getAdminGrants({
      user_id: resolveUserQuery(grantFilters.user_query),
      service_id: grantFilters.service_id || undefined,
      keyword: grantFilters.tool_name.trim() || undefined,
      limit: grantsPageSize.value,
      offset: (grantsPage.value - 1) * grantsPageSize.value,
    })
    grants.value = res.items
    grantsTotal.value = res.total
  } catch (err: unknown) {
    const msg = getMcpErrorMessage(err, '获取已生效权限列表失败')
    if (isMcpEngineUnavailable(err)) emit('engine-error', msg)
    else toast.error(msg)
  } finally {
    grantsLoading.value = false
  }
}

function handleGrantSearch() {
  grantsPage.value = 1
  void fetchGrants()
}

function handleGrantPageChange(payload: { page: number; pageSize: number }) {
  grantsPage.value = payload.page
  grantsPageSize.value = payload.pageSize
  void fetchGrants()
}

function openRevokeModal(grant: AdminGrant) {
  revokingGrant.value = grant
  revokeModalVisible.value = true
}

async function confirmRevokeGrant() {
  if (!revokingGrant.value) return
  revokingSubmitting.value = true
  try {
    await revokeAdminGrant(revokingGrant.value.id)
    toast.success('已撤销该工具权限')
    revokeModalVisible.value = false
    await fetchGrants()
  } catch (err: unknown) {
    toast.error(getMcpErrorMessage(err, '撤销权限失败'))
  } finally {
    revokingSubmitting.value = false
  }
}

async function openCreateGrantModal() {
  await ensureServicesLoaded()
  grantForm.user_id = ''
  grantForm.service_id = services.value[0]?.id || ''
  grantForm.tool_ids = []
  grantForm.reason = '管理员后台直接授权'
  grantModalVisible.value = true
  if (grantForm.service_id) {
    await loadGrantTools(grantForm.service_id)
  }
}

async function loadGrantTools(serviceId: string) {
  if (!serviceId) {
    grantServiceTools.value = []
    return
  }
  loadingGrantTools.value = true
  try {
    grantServiceTools.value = await listTools(serviceId)
  } catch {
    grantServiceTools.value = []
  } finally {
    loadingGrantTools.value = false
  }
}

watch(
  () => grantForm.service_id,
  (newSvc) => {
    grantForm.tool_ids = []
    if (grantModalVisible.value && newSvc) {
      void loadGrantTools(newSvc)
    }
  }
)

function toggleGrantTool(toolId: string) {
  const idx = grantForm.tool_ids.indexOf(toolId)
  if (idx >= 0) grantForm.tool_ids.splice(idx, 1)
  else grantForm.tool_ids.push(toolId)
}

async function submitCreateGrant() {
  const uid = resolveUserQuery(grantForm.user_id)
  if (!uid) {
    toast.warning('请填写或选择目标员工工号')
    return
  }
  if (!grantForm.service_id) {
    toast.warning('请选择目标服务')
    return
  }
  if (grantForm.tool_ids.length === 0) {
    toast.warning('请至少勾选一个需要授予的工具')
    return
  }
  creatingGrant.value = true
  try {
    await createAdminGrant({
      user_id: uid,
      service_id: grantForm.service_id,
      tool_ids: grantForm.tool_ids,
      reason: grantForm.reason.trim() || undefined,
    })
    toast.success(`已为 ${uid} 授予 ${grantForm.tool_ids.length} 个工具权限`)
    grantModalVisible.value = false
    await fetchGrants()
  } catch (err: unknown) {
    toast.error(getMcpErrorMessage(err, '直接授予权限失败'))
  } finally {
    creatingGrant.value = false
  }
}

function switchMainTab(tab: 'requests' | 'grants') {
  activeMainTab.value = tab
  if (tab === 'grants' && grants.value.length === 0) {
    void fetchGrants()
  }
}

async function fetchRequests() {
  if (abortController) abortController.abort()
  abortController = new AbortController()
  loading.value = true
  try {
    requests.value = await getAdminPermissionRequests(undefined, abortController.signal)
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === 'AbortError') return
    const msg = getMcpErrorMessage(err, '获取权限审批单失败')
    if (isMcpEngineUnavailable(err)) emit('engine-error', msg)
    else toast.error(msg)
  } finally {
    loading.value = false
  }
}

function openReviewModal(req: PermissionRequest, action: 'approved' | 'rejected') {
  reviewingReq.value = req
  reviewAction.value = action
  reviewComment.value = action === 'approved' ? '同意开通授权' : ''
  reviewModalVisible.value = true
}

async function submitReview() {
  if (!reviewingReq.value) return
  if (reviewAction.value === 'rejected' && !reviewComment.value.trim()) {
    toast.warning('驳回申请时请填写驳回原因')
    return
  }
  submittingReview.value = true
  try {
    await reviewAdminPermissionRequest(reviewingReq.value.id, {
      status: reviewAction.value,
      reviewer: authStore.adminUsername || 'admin',
      comment: reviewComment.value.trim() || undefined,
    })
    toast.success(reviewAction.value === 'approved' ? '已批准该权限申请' : '已驳回该权限申请')
    reviewModalVisible.value = false
    window.dispatchEvent(new CustomEvent('rgone:admin-badges-refresh'))
    await fetchRequests()
  } catch (err: unknown) {
    toast.error(getMcpErrorMessage(err, '审批提交失败'))
  } finally {
    submittingReview.value = false
  }
}

onMounted(() => {
  void api.getAdminEmployeeNameMap().then((map) => {
    employeeNameMap.value = map || {}
  }).catch(() => ({}))
  void fetchRequests()
})

onBeforeUnmount(() => {
  if (abortController) abortController.abort()
})
</script>

<template>
  <div class="mcp-permissions-tab">
    <div class="main-subtabs">
      <button
        type="button"
        :class="['main-subtab', { 'is-active': activeMainTab === 'requests' }]"
        @click="switchMainTab('requests')"
      >
        权限审批单
      </button>
      <button
        type="button"
        :class="['main-subtab', { 'is-active': activeMainTab === 'grants' }]"
        @click="switchMainTab('grants')"
      >
        已生效权限管控
      </button>
    </div>

    <template v-if="activeMainTab === 'requests'">
      <div class="tab-toolbar">
      <div class="status-pills">
        <button
          v-for="tab in [
            { key: 'pending', label: '待审批' },
            { key: 'approved', label: '已通过' },
            { key: 'rejected', label: '已驳回' },
            { key: 'all', label: '全部记录' },
          ] as const"
          :key="tab.key"
          type="button"
          :class="['filter-pill', { 'is-active': statusFilter === tab.key }]"
          @click="statusFilter = tab.key"
        >
          {{ tab.label }}
        </button>
      </div>
      <MdButton variant="tonal" :disabled="loading" @click="fetchRequests">
        <RefreshCw :size="15" :class="{ 'is-spinning': loading }" />
        <span>刷新列表</span>
      </MdButton>
    </div>

    <MdCard variant="elevated">
      <div v-if="loading && !requests.length" class="empty-box">正在加载权限申请...</div>
      <div v-else-if="!filteredRequests.length" class="empty-box">当前筛选下暂无审批工单</div>
      <div v-else class="table-wrap">
        <table class="m3-native-table">
          <thead>
            <tr>
              <th>申请员工</th>
              <th>目标服务</th>
              <th>申请工具</th>
              <th>申请原因</th>
              <th>状态</th>
              <th>提交时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="req in paginatedRequests" :key="req.id">
              <td>
                <div class="user-cell">
                  <strong>{{ formatRequestUser(req) }}</strong>
                </div>
              </td>
              <td>{{ req.service_name || req.service_id }}</td>
              <td>
                <div class="tool-chips">
                  <span v-for="tName in req.tool_names" :key="tName" class="tag-pill">
                    {{ tName }}
                  </span>
                </div>
              </td>
              <td class="reason-cell">{{ req.reason || '-' }}</td>
              <td>
                <span class="status-pill" :class="`st-${req.status}`">
                  {{
                    req.status === 'approved'
                      ? '已通过'
                      : req.status === 'rejected'
                        ? '已驳回'
                        : '待审批'
                  }}
                </span>
              </td>
              <td class="mono sub-id">
                {{ formatBeijingTime(req.created_at) }}
              </td>
              <td>
                <div v-if="req.status === 'pending'" class="row-actions">
                  <MdButton variant="tonal" @click="openReviewModal(req, 'approved')">
                    <Check :size="14" />
                    <span>通过</span>
                  </MdButton>
                  <MdButton variant="text" @click="openReviewModal(req, 'rejected')">
                    <X :size="14" />
                    <span>驳回</span>
                  </MdButton>
                </div>
                <span v-else class="sub-id">{{ req.reviewed_by || '-' }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="filteredRequests.length > 0" class="pagination-wrap">
        <MdPagination
          :page="page"
          :page-size="pageSize"
          :total="filteredRequests.length"
          @change="handlePageChange"
        />
      </div>
    </MdCard>
    </template>

    <!-- 已生效权限管控视图 -->
    <template v-else>
      <div class="tab-toolbar">
        <div class="filter-row">
          <MdInput
            v-model="grantFilters.user_query"
            type="search"
            size="sm"
            placeholder="员工工号或姓名..."
            class="filter-input-sm"
            @keydown.enter="handleGrantSearch"
          >
            <template #prefix><Search :size="15" /></template>
          </MdInput>
          <MdSelect
            v-model="grantFilters.service_id"
            :options="serviceOptions"
            size="sm"
            @change="handleGrantSearch"
          />
          <MdInput
            v-model="grantFilters.tool_name"
            type="search"
            size="sm"
            placeholder="工具名称过滤..."
            class="filter-input-sm"
            @keydown.enter="handleGrantSearch"
          />
          <MdButton variant="tonal" @click="handleGrantSearch">查询</MdButton>
        </div>

        <div class="row-actions">
          <MdButton variant="text" :disabled="grantsLoading" @click="fetchGrants">
            <RefreshCw :size="15" :class="{ 'is-spinning': grantsLoading }" />
            <span>刷新</span>
          </MdButton>
          <MdButton variant="filled" @click="openCreateGrantModal">
            <Plus :size="15" />
            <span>直接授予权限</span>
          </MdButton>
        </div>
      </div>

      <MdCard variant="elevated">
        <div v-if="grantsLoading && !grants.length" class="empty-box">正在加载已生效权限...</div>
        <div v-else-if="!grants.length" class="empty-box">当前筛选下暂无已生效权限记录</div>
        <div v-else class="table-wrap">
          <table class="m3-native-table">
            <thead>
              <tr>
                <th>员工</th>
                <th>目标服务</th>
                <th>工具名称</th>
                <th>授权说明</th>
                <th>授权时间</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="g in grants" :key="g.id">
                <td><strong>{{ formatGrantUser(g) }}</strong></td>
                <td>{{ g.service_name || serviceNameMap.get(g.service_id) || g.service_id }}</td>
                <td><span class="tag-pill mono">{{ g.tool_name || g.tool_id }}</span></td>
                <td class="reason-cell">{{ g.reason || g.source || '-' }}</td>
                <td class="mono sub-id">{{ formatBeijingTime(g.created_at) }}</td>
                <td>
                  <MdButton variant="text" class="revoke-btn" @click="openRevokeModal(g)">
                    <ShieldOff :size="14" />
                    <span>撤销权限</span>
                  </MdButton>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-if="grantsTotal > 0" class="pagination-wrap">
          <MdPagination
            :page="grantsPage"
            :page-size="grantsPageSize"
            :total="grantsTotal"
            @change="handleGrantPageChange"
          />
        </div>
      </MdCard>
    </template>

    <!-- 撤销权限二次确认弹窗 -->
    <AdaptiveModal v-model="revokeModalVisible" title="撤销工具权限" max-width="440px">
      <div v-if="revokingGrant" class="review-body">
        <p class="review-summary">
          确定要撤销员工 <strong>{{ formatGrantUser(revokingGrant) }}</strong> 对工具
          <strong class="mono">{{ revokingGrant.tool_name || revokingGrant.tool_id }}</strong>
          （服务：{{ revokingGrant.service_name || revokingGrant.service_id }}）的访问权限吗？
          撤销后该员工将立即无法调用此工具。
        </p>
      </div>
      <template #actions>
        <div class="modal-footer-actions">
          <MdButton variant="text" :disabled="revokingSubmitting" @click="revokeModalVisible = false">取消</MdButton>
          <MdButton variant="filled" :disabled="revokingSubmitting" @click="confirmRevokeGrant">
            {{ revokingSubmitting ? '撤销中...' : '确认撤销' }}
          </MdButton>
        </div>
      </template>
    </AdaptiveModal>

    <!-- 直接授予权限弹窗 -->
    <AdaptiveModal v-model="grantModalVisible" title="直接授予员工 MCP 工具权限" max-width="560px">
      <div class="review-body">
        <div class="form-item">
          <label class="form-label">目标员工工号 *</label>
          <input
            v-model="grantForm.user_id"
            list="rgone-grant-emp-list"
            type="text"
            placeholder="输入工号或选择员工，如 06700956"
            class="form-textarea"
          />
          <datalist id="rgone-grant-emp-list">
            <option v-for="opt in employeeOptions" :key="opt.empNo" :value="opt.empNo">
              {{ opt.label }}
            </option>
          </datalist>
        </div>

        <div class="form-item">
          <label class="form-label">目标服务 *</label>
          <MdSelect v-model="grantForm.service_id" :options="grantServiceSelectOptions" />
        </div>

        <div class="form-item">
          <label class="form-label">选择授权工具 *</label>
          <div v-if="loadingGrantTools" class="sub-id">正在加载服务工具列表...</div>
          <div v-else-if="!grantServiceTools.length" class="sub-id">该服务暂无可选工具</div>
          <div v-else class="grant-tools-grid">
            <div
              v-for="t in grantServiceTools"
              :key="t.id"
              :class="['grant-tool-chip', { selected: grantForm.tool_ids.includes(t.id) }]"
              @click="toggleGrantTool(t.id)"
            >
              <MdSwitch
                :model-value="grantForm.tool_ids.includes(t.id)"
                @click.stop
                @update:model-value="toggleGrantTool(t.id)"
              />
              <span class="mono">{{ t.name }}</span>
              <span class="risk-tag">{{ t.risk_level }}</span>
            </div>
          </div>
        </div>

        <div class="form-item">
          <label class="form-label">授权说明</label>
          <input v-model="grantForm.reason" type="text" class="form-textarea" placeholder="管理员后台直接授权" />
        </div>
      </div>
      <template #actions>
        <div class="modal-footer-actions">
          <MdButton variant="text" :disabled="creatingGrant" @click="grantModalVisible = false">取消</MdButton>
          <MdButton variant="filled" :disabled="creatingGrant" @click="submitCreateGrant">
            {{ creatingGrant ? '授权中...' : '确认授予' }}
          </MdButton>
        </div>
      </template>
    </AdaptiveModal>

    <AdaptiveModal
      v-model="reviewModalVisible"
      :title="reviewAction === 'approved' ? '批准工具权限申请' : '驳回工具权限申请'"
      max-width="480px"
    >
      <div v-if="reviewingReq" class="review-body">
        <p class="review-summary">
          员工 <strong>{{ reviewingReq.user_name || reviewingReq.user_id }}</strong> 申请开通服务
          <strong>{{ reviewingReq.service_name }}</strong> 下 {{ reviewingReq.tool_names.length }} 个工具。
        </p>
        <div class="form-item">
          <label class="form-label">审批批注</label>
          <textarea
            v-model="reviewComment"
            rows="3"
            placeholder="请输入审批意见或驳回原因"
            class="form-textarea"
          ></textarea>
        </div>
      </div>
      <template #actions>
        <div class="modal-footer-actions">
          <MdButton variant="text" @click="reviewModalVisible = false">取消</MdButton>
          <MdButton variant="filled" :disabled="submittingReview" @click="submitReview">
            {{ submittingReview ? '处理中...' : '确认提交' }}
          </MdButton>
        </div>
      </template>
    </AdaptiveModal>
  </div>
</template>

<style scoped>
.mcp-permissions-tab {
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

.status-pills {
  display: flex;
  gap: 6px;
}

.filter-pill {
  padding: 6px 14px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 12px;
  background-color: var(--md-sys-color-surface-container-low);
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
}

.filter-pill.is-active {
  background-color: var(--md-sys-color-primary);
  color: var(--md-sys-color-on-primary);
  font-weight: 600;
}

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
}

.user-cell {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.sub-id {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.tool-chips {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
}

.tag-pill,
.status-pill {
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 12px;
  font-weight: 600;
}

.tag-pill {
  background-color: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface);
}

.status-pill.st-approved {
  background-color: var(--sys-status-success-bg);
  color: var(--sys-status-success-text);
}

.status-pill.st-pending {
  background-color: var(--sys-status-warning-bg);
  color: var(--sys-status-warning-text);
}

.status-pill.st-rejected {
  background-color: var(--sys-status-danger-bg);
  color: var(--sys-status-danger-text);
}

.reason-cell {
  max-width: 240px;
  color: var(--md-sys-color-on-surface-variant);
}

.row-actions {
  display: flex;
  gap: 6px;
}

.review-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.review-summary {
  margin: 0;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.form-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.form-label {
  font-size: 12px;
  font-weight: 600;
}

.form-textarea {
  width: 100%;
  padding: 8px 10px;
  border-radius: var(--md-sys-shape-corner-small);
  border: 1px solid var(--md-sys-color-outline-variant);
  background-color: var(--md-sys-color-surface-container-lowest);
  color: var(--md-sys-color-on-surface);
  font-size: 13px;
  box-sizing: border-box;
}

.modal-footer-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}

.empty-box {
  padding: 28px;
  text-align: center;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.pagination-wrap {
  padding: 12px 16px;
  border-top: 1px solid var(--md-sys-color-outline-variant);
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

.main-subtabs {
  display: inline-flex;
  align-self: flex-start;
  gap: 6px;
  padding: 4px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-surface-container);
}

.main-subtab {
  padding: 6px 16px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 13px;
  font-weight: 500;
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
}

.main-subtab.is-active {
  background-color: var(--md-sys-color-primary);
  color: var(--md-sys-color-on-primary);
  font-weight: 600;
}

.filter-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.filter-input-sm {
  width: 170px;
}

.revoke-btn {
  color: var(--md-sys-color-error);
}

.grant-tools-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  max-height: 220px;
  overflow-y: auto;
  padding: 4px 0;
}

.grant-tool-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  border-radius: var(--md-sys-shape-corner-small);
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface-container-lowest);
  font-size: 12px;
  cursor: pointer;
  user-select: none;
}

.grant-tool-chip.selected {
  border-color: var(--md-sys-color-primary);
  background: var(--md-sys-color-primary-container);
}

.risk-tag {
  font-size: 12px;
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface-variant);
}
</style>
