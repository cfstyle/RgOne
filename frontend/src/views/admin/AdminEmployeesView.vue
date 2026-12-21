<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import {
  Search,
  Plus,
  Upload,
  Download,
  Edit2,
  Trash2,
  AlertCircle,
  RotateCcw,
  RefreshCw,
  Shield,
  BarChart3,
} from 'lucide-vue-next'
import { AdaptiveModal, MdButton, MdDrawer, MdSelect, MdSwitch, useToast } from '@/components/m3'
import EmployeeAnalyticsDrawer from '@/views/admin/EmployeeAnalyticsDrawer.vue'
import { api } from '@/api'
import { useAuthStore } from '@/stores/auth'
import { formatBeijingTime } from '@/utils/datetime'
import {
  createAdminGrant,
  getMcpErrorMessage,
  getUserMcpPermissions,
  revokeAdminGrant,
} from '@/api/mcp'
import type { UserMcpPermissionsResponse, UserMcpToolPermission } from '@/types/mcp'

interface EmployeeItem {
  id: number
  emp_no: string
  name: string
  department: string
  dept_code?: string | null
  job_title?: string | null
  seclevel?: string | null
  phone_last4?: string | null
  is_active: boolean
  hub_sync_status?: string | null
  has_token?: boolean
  token_status?: string | null
  admin_role?: 'super_admin' | 'operator' | 'auditor' | null
  admin_is_active?: boolean
  created_at?: string
  updated_at?: string
}

interface EmployeeEditForm {
  id: number
  emp_no: string
  name: string
  department: string
  dept_code: string
  job_title: string
  phone_last4: string
  is_active: boolean
}

interface ImportReport {
  total?: number
  created?: number
  updated?: number
  skipped?: number
  errors?: string[]
}

const employees = ref<EmployeeItem[]>([])
const total = ref(0)
const page = ref(1)
const keyword = ref('')
const adminRoleFilter = ref('all')
const loading = ref(false)

const roleFilterOptions = [
  { label: '全部角色', value: 'all' },
  { label: '全部管理员', value: 'any_admin' },
  { label: '超级管理员', value: 'super_admin' },
  { label: '运维审批员', value: 'operator' },
  { label: '只读审计员', value: 'auditor' },
  { label: '普通员工', value: 'none' },
]

const roleAssignOptions = [
  { label: '无后台权限', value: 'none' },
  { label: '只读审计员', value: 'auditor' },
  { label: '运维审批员', value: 'operator' },
  { label: '超级管理员', value: 'super_admin' },
]

// 单条编辑/新增弹窗
const showEditModal = ref(false)
const isEditing = ref(false)
const editForm = ref<EmployeeEditForm>({
  id: 0,
  emp_no: '',
  name: '',
  department: '',
  dept_code: '',
  job_title: '',
  phone_last4: '',
  is_active: true,
})
const syncingOa = ref(false)

// 批量导入弹窗
const showImportModal = ref(false)
const importFile = ref<File | null>(null)
const importing = ref(false)
const importReport = ref<ImportReport | null>(null)

async function loadList() {
  loading.value = true
  try {
    const res = await api.getAdminEmployees(
      page.value,
      keyword.value || undefined,
      adminRoleFilter.value
    ) as { items?: EmployeeItem[]; total?: number }
    employees.value = res.items || []
    total.value = res.total || 0
  } catch (e) {
    console.error('加载名单失败', e)
  } finally {
    loading.value = false
  }
}

function openAddModal() {
  isEditing.value = false
  editForm.value = {
    id: 0,
    emp_no: '',
    name: '',
    department: '金融科技部',
    dept_code: '',
    job_title: '',
    phone_last4: '',
    is_active: true,
  }
  showEditModal.value = true
}

function openEditModal(emp: EmployeeItem) {
  isEditing.value = true
  editForm.value = {
    id: emp.id,
    emp_no: emp.emp_no,
    name: emp.name,
    department: emp.department,
    dept_code: emp.dept_code || '',
    job_title: emp.job_title || '',
    phone_last4: emp.phone_last4 || '',
    is_active: emp.is_active,
  }
  showEditModal.value = true
}

async function handleSaveEmployee() {
  if (!editForm.value.emp_no || !editForm.value.name || !editForm.value.department) {
    alert('请将必填字段填写完整')
    return
  }

  try {
    if (isEditing.value) {
      await api.updateEmployee(editForm.value.id, {
        name: editForm.value.name,
        department: editForm.value.department,
        dept_code: editForm.value.dept_code.trim() || null,
        job_title: editForm.value.job_title.trim() || null,
        phone_last4: editForm.value.phone_last4 || null,
        is_active: editForm.value.is_active,
      })
    } else {
      await api.createEmployee({
        emp_no: editForm.value.emp_no,
        name: editForm.value.name,
        department: editForm.value.department,
        dept_code: editForm.value.dept_code.trim() || null,
        job_title: editForm.value.job_title.trim() || null,
        phone_last4: editForm.value.phone_last4 || null,
        is_active: editForm.value.is_active,
      })
    }
    showEditModal.value = false
    loadList()
  } catch (e: unknown) {
    const err = e as { message?: string }
    alert(err.message || '保存失败')
  }
}

async function handleSyncOa() {
  if (syncingOa.value) return
  syncingOa.value = true
  try {
    const res = await api.syncOaEmployees()
    const d = res.data
    const summary = d
      ? `OA 同步完成：更新 ${d.updated} 人，停用 ${d.deactivated} 人`
      : (res.message || 'OA 同步完成')
    if (d?.warnings?.length) {
      toast.warning(`${summary}（存在 ${d.warnings.length} 条告警）`)
    } else {
      toast.success(summary)
    }
    await loadList()
  } catch (e: unknown) {
    const err = e as { message?: string }
    toast.error(err.message || 'OA 同步失败')
  } finally {
    syncingOa.value = false
  }
}

async function handleDeleteEmployee(emp: EmployeeItem) {
  if (!confirm(`确定要删除工号 ${emp.emp_no} (${emp.name}) 吗？`)) return
  try {
    await api.deleteEmployee(emp.id)
    loadList()
  } catch (e: unknown) {
    const err = e as { message?: string }
    alert(err.message || '删除失败')
  }
}

async function handleRetryDisableToken(emp: EmployeeItem) {
  try {
    const res = await api.retryDisableEmployeeToken(emp.id) as { message?: string }
    alert(res.message || '网关 Token 吊销重试成功')
    loadList()
  } catch (e: unknown) {
    const err = e as { message?: string }
    alert(err.message || '网关吊销重试失败')
  }
}

async function handleRetryHubSync(emp: EmployeeItem) {
  try {
    const res = await api.retryHubSync(emp.id) as { message?: string }
    alert(res.message || '能力中心状态同步成功')
    loadList()
  } catch (e: unknown) {
    const err = e as { message?: string }
    alert(err.message || '能力中心状态同步失败')
  }
}

function handleFileSelect(e: Event) {
  const target = e.target as HTMLInputElement
  const file = target.files?.[0]
  importFile.value = file || null
}

async function handleStartImport() {
  if (!importFile.value) {
    alert('请选择要导入的 .xlsx 或 .csv 文件')
    return
  }

  importing.value = true
  importReport.value = null
  const fd = new FormData()
  fd.append('file', importFile.value)

  try {
    const res = await api.importEmployees(fd) as { data?: ImportReport }
    importReport.value = res.data || null
    loadList()
  } catch (e: unknown) {
    const err = e as { message?: string }
    alert(err.message || '导入失败')
  } finally {
    importing.value = false
  }
}

onMounted(() => {
  loadList()
})

const toast = useToast()
const authStore = useAuthStore()
const roleUpdatingEmpId = ref<number | null>(null)
const analyticsDrawerVisible = ref(false)
const analyticsEmpNo = ref('')

function openAnalyticsDrawer(emp: EmployeeItem) {
  analyticsEmpNo.value = emp.emp_no
  analyticsDrawerVisible.value = true
}

function getAdminRoleLabel(role?: string | null): string {
  if (role === 'super_admin') return 'super_admin'
  if (role === 'operator') return 'operator'
  if (role === 'auditor') return 'auditor'
  return '无权限'
}

async function handleChangeAdminRole(emp: EmployeeItem, nextValue: string) {
  const targetRole = (nextValue || 'none') as 'none' | 'auditor' | 'operator' | 'super_admin'
  roleUpdatingEmpId.value = emp.id
  try {
    const res = await api.updateEmployeeAdminRole(emp.id, targetRole)
    emp.admin_role = (res.admin_role as EmployeeItem['admin_role']) || null
    emp.admin_is_active = Boolean(res.admin_role)
    toast.success(`已更新 ${emp.name} (${emp.emp_no}) 后台授权为：${getAdminRoleLabel(res.admin_role)}`)
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : '更新后台授权失败'
    toast.error(msg)
    await loadList()
  } finally {
    roleUpdatingEmpId.value = null
  }
}

const mcpDrawerVisible = ref(false)
const mcpTargetEmployee = ref<EmployeeItem | null>(null)
const mcpPermissions = ref<UserMcpPermissionsResponse | null>(null)
const mcpDrawerLoading = ref(false)
const mcpActionBusyKey = ref<string | null>(null)

const mcpDrawerTitle = computed(() =>
  mcpTargetEmployee.value
    ? `MCP 权限详情 — ${mcpTargetEmployee.value.name} (${mcpTargetEmployee.value.emp_no})`
    : 'MCP 权限详情'
)

async function openMcpDrawer(emp: EmployeeItem) {
  mcpTargetEmployee.value = emp
  mcpPermissions.value = null
  mcpDrawerVisible.value = true
  await refreshMcpPermissions()
}

async function refreshMcpPermissions() {
  if (!mcpTargetEmployee.value) return
  mcpDrawerLoading.value = true
  try {
    mcpPermissions.value = await getUserMcpPermissions(mcpTargetEmployee.value.emp_no)
  } catch (err: unknown) {
    toast.error(getMcpErrorMessage(err, '获取员工 MCP 权限失败'))
  } finally {
    mcpDrawerLoading.value = false
  }
}

function getToolStatusMeta(status: string): { label: string; cls: string } {
  if (status === 'auto' || status === 'auto_l0') return { label: 'L0 自动开放', cls: 'perm-auto' }
  if (status === 'granted' || status === 'approved') return { label: '已审批开通', cls: 'perm-granted' }
  if (status === 'pending') return { label: '待审批', cls: 'perm-pending' }
  return { label: '未开通', cls: 'perm-none' }
}

async function handleGrantToolInDrawer(serviceId: string, tool: UserMcpToolPermission) {
  if (!mcpTargetEmployee.value) return
  const key = `grant:${tool.tool_id}`
  mcpActionBusyKey.value = key
  try {
    await createAdminGrant({
      user_id: mcpTargetEmployee.value.emp_no,
      service_id: serviceId,
      tool_ids: [tool.tool_id],
      reason: '管理员在员工列表抽屉直接开通',
    })
    toast.success(`已为 ${mcpTargetEmployee.value.name} 开通 ${tool.tool_name}`)
    await refreshMcpPermissions()
  } catch (err: unknown) {
    toast.error(getMcpErrorMessage(err, '开通权限失败'))
  } finally {
    mcpActionBusyKey.value = null
  }
}

async function handleRevokeToolInDrawer(tool: UserMcpToolPermission) {
  if (!mcpTargetEmployee.value || !tool.grant_id) return
  if (!confirm(`确定要撤销 ${mcpTargetEmployee.value.name} 对工具 ${tool.tool_name} 的权限吗？`)) return
  const key = `revoke:${tool.tool_id}`
  mcpActionBusyKey.value = key
  try {
    await revokeAdminGrant(tool.grant_id)
    toast.success(`已撤销 ${tool.tool_name} 权限`)
    await refreshMcpPermissions()
  } catch (err: unknown) {
    toast.error(getMcpErrorMessage(err, '撤销权限失败'))
  } finally {
    mcpActionBusyKey.value = null
  }
}
</script>

<template>
  <div class="admin-employees-view">
    <div class="page-top-bar">
      <div>
        <h2 class="page-title">行内员工白名单管理</h2>
        <p class="page-desc">维护已获授权接入大模型平台的员工底表，支持 Excel/CSV 批量增量导入</p>
      </div>

      <div class="top-actions">
        <button class="action-btn outline md-state-layer" :disabled="syncingOa" @click="handleSyncOa">
          <RefreshCw :size="16" :class="{ rotating: syncingOa }" />
          <span>{{ syncingOa ? '同步中...' : '同步 OA 组织' }}</span>
        </button>
        <a :href="api.getEmployeeTemplateUrl()" class="action-btn outline md-state-layer">
          <Download :size="16" />
          <span>下载导入模板</span>
        </a>
        <button class="action-btn outline md-state-layer" @click="showImportModal = true; importReport = null">
          <Upload :size="16" />
          <span>批量导入名单</span>
        </button>
        <button class="action-btn primary md-state-layer" @click="openAddModal">
          <Plus :size="16" />
          <span>新增单个员工</span>
        </button>
      </div>
    </div>

    <!-- 检索工具栏 -->
    <div class="search-toolbar">
      <div class="search-input-wrap">
        <Search :size="16" class="s-icon" />
        <input
          v-model="keyword"
          type="text"
          class="s-input"
          placeholder="搜索工号、姓名、部门、机构编码或岗位..."
          @keyup.enter="page = 1; loadList()"
        />
      </div>
      <MdSelect
        v-model="adminRoleFilter"
        :options="roleFilterOptions"
        size="sm"
        class="role-filter-select"
        @change="page = 1; loadList()"
      />
      <button class="filter-btn md-state-layer" @click="page = 1; loadList()">
        查询
      </button>
    </div>

    <!-- 数据表格 -->
    <div class="table-card studio-elevated-card">
      <table class="m3-admin-table">
        <thead>
          <tr>
            <th>工号</th>
            <th>姓名</th>
            <th>所属部门</th>
            <th>机构编码</th>
            <th>岗位</th>
            <th>手机尾号</th>
            <th>白名单状态</th>
            <th>后台授权</th>
            <th>是否已领 Key</th>
            <th>录入时间</th>
            <th style="text-align: right">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="employees.length === 0">
            <td colspan="11" class="empty-cell">未找到员工名单数据</td>
          </tr>
          <tr v-for="emp in employees" :key="emp.id">
            <td class="mono font-bold">{{ emp.emp_no }}</td>
            <td>
              <button
                type="button"
                class="emp-name-link"
                :title="`查看 ${emp.name} 用量全景`"
                @click="openAnalyticsDrawer(emp)"
              >
                {{ emp.name }}
              </button>
            </td>
            <td>{{ emp.department }}</td>
            <td class="mono">{{ emp.dept_code || '-' }}</td>
            <td>{{ emp.job_title || '-' }}</td>
            <td class="mono">{{ emp.phone_last4 || '-' }}</td>
            <td>
              <span class="status-pill" :class="{ active: emp.is_active }">
                {{ emp.is_active ? '有效' : '已停用' }}
              </span>
            </td>
            <td>
              <MdSelect
                v-if="authStore.isSuperAdmin"
                :model-value="emp.admin_role || 'none'"
                :options="roleAssignOptions"
                size="sm"
                class="role-assign-select"
                :disabled="roleUpdatingEmpId === emp.id || (!emp.is_active && !emp.admin_role)"
                @change="(val) => handleChangeAdminRole(emp, String(val))"
              />
              <span v-else class="status-pill" :class="{ active: !!emp.admin_role }">
                {{ getAdminRoleLabel(emp.admin_role) }}
              </span>
            </td>
            <td>
              <span v-if="emp.token_status === 'gateway_disable_pending'" class="token-pill warning">
                网关吊销待重试
              </span>
              <span
                v-else-if="emp.hub_sync_status === 'hub_revoke_pending' || emp.hub_sync_status === 'hub_restore_pending'"
                class="token-pill warning"
              >
                {{ emp.hub_sync_status === 'hub_revoke_pending' ? '能力中心吊销待重试' : '能力中心恢复待重试' }}
              </span>
              <span v-else class="token-pill" :class="{ claimed: emp.has_token }">
                {{ emp.has_token ? '已申领' : '未申领' }}
              </span>
            </td>
            <td class="time-cell">{{ formatBeijingTime(emp.created_at) }}</td>
            <td style="text-align: right">
              <div class="row-actions">
                <button
                  v-if="emp.token_status === 'gateway_disable_pending'"
                  class="row-btn warning"
                  title="重试网关吊销"
                  @click="handleRetryDisableToken(emp)"
                >
                  <RotateCcw :size="15" />
                </button>
                <button
                  v-if="emp.hub_sync_status === 'hub_revoke_pending' || emp.hub_sync_status === 'hub_restore_pending'"
                  class="row-btn warning"
                  title="重试同步能力中心状态"
                  @click="handleRetryHubSync(emp)"
                >
                  <RotateCcw :size="15" />
                </button>
                <button class="row-btn" title="用量全景" @click="openAnalyticsDrawer(emp)">
                  <BarChart3 :size="15" />
                </button>
                <button class="row-btn" title="MCP 权限" @click="openMcpDrawer(emp)">
                  <Shield :size="15" />
                </button>
                <button class="row-btn" title="编辑" @click="openEditModal(emp)">
                  <Edit2 :size="15" />
                </button>
                <button class="row-btn danger" title="删除" @click="handleDeleteEmployee(emp)">
                  <Trash2 :size="15" />
                </button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>

      <!-- 分页 -->
      <div v-if="total > 15" class="table-pagination">
        <button class="p-btn md-state-layer" :disabled="page <= 1" @click="page--; loadList()">上一页</button>
        <span class="p-info">第 {{ page }} 页 / 共 {{ Math.ceil(total / 15) }} 页 (总计 {{ total }} 人)</span>
        <button class="p-btn md-state-layer" :disabled="page >= Math.ceil(total / 15)" @click="page++; loadList()">下一页</button>
      </div>
    </div>

    <EmployeeAnalyticsDrawer
      v-model:visible="analyticsDrawerVisible"
      :emp-no="analyticsEmpNo"
    />

    <!-- 单条编辑/新增弹窗 -->
    <AdaptiveModal
      :model-value="showEditModal"
      :title="isEditing ? '修改员工信息' : '录入新员工白名单'"
      max-width="480px"
      @update:model-value="showEditModal = $event"
    >
      <div class="modal-form">
        <div class="f-group">
          <label class="f-label">员工工号*</label>
          <input
            v-model="editForm.emp_no"
            type="text"
            class="m3-modal-input"
            placeholder="例如：06700956 或 06701099"
            :disabled="isEditing"
          />
        </div>

        <div class="f-group">
          <label class="f-label">真实姓名*</label>
          <input
            v-model="editForm.name"
            type="text"
            class="m3-modal-input"
            placeholder="员工真实姓名"
          />
        </div>

        <div class="f-group">
          <label class="f-label">所属部门*</label>
          <input
            v-model="editForm.department"
            type="text"
            class="m3-modal-input"
            placeholder="例如：金融科技部 · 架构组"
          />
        </div>

        <div class="f-group">
          <label class="f-label">机构编码 (可选)</label>
          <input
            v-model="editForm.dept_code"
            type="text"
            class="m3-modal-input"
            placeholder="例如：320622044"
            maxlength="32"
          />
        </div>

        <div class="f-group">
          <label class="f-label">岗位名称 (可选)</label>
          <input
            v-model="editForm.job_title"
            type="text"
            class="m3-modal-input"
            placeholder="例如：授信调查经理"
            maxlength="128"
          />
        </div>

        <div class="f-group">
          <label class="f-label">手机后4位 (可选)</label>
          <input
            v-model="editForm.phone_last4"
            type="text"
            class="m3-modal-input"
            placeholder="4位数字"
            maxlength="4"
          />
        </div>

        <div class="f-group checkbox-group">
          <label class="checkbox-label">
            <MdSwitch v-model="editForm.is_active" />
            <span>是否激活白名单</span>
          </label>
        </div>

        <div class="modal-actions">
          <MdButton variant="text" @click="showEditModal = false">取消</MdButton>
          <MdButton variant="filled" @click="handleSaveEmployee">保存</MdButton>
        </div>
      </div>
    </AdaptiveModal>

    <!-- 批量导入弹窗 -->
    <AdaptiveModal
      :model-value="showImportModal"
      title="批量导入员工白名单"
      max-width="520px"
      @update:model-value="showImportModal = $event"
    >
      <div class="import-modal-body">
        <p class="import-tip">
          请上传包含 <strong>工号、姓名、所属部门</strong>（及可选的 <strong>手机后4位、机构编码、岗位</strong>）的 Excel (<code>.xlsx</code>) 或 CSV 文件。已有工号将自动覆盖更新。
        </p>

        <div class="file-drop-area">
          <input type="file" accept=".xlsx,.xls,.csv" @change="handleFileSelect" />
          <div class="file-drop-text">
            <Upload :size="28" style="color: var(--md-sys-color-primary); margin-bottom: 8px" />
            <span>{{ importFile ? importFile.name : '点击或拖拽上传 Excel / CSV 文件' }}</span>
          </div>
        </div>

        <!-- 导入报告 -->
        <div v-if="importReport" class="report-box">
          <div class="report-title">导入执行报告：</div>
          <div class="report-stats">
            <span class="r-stat green">新增: {{ importReport.created }} 条</span>
            <span class="r-stat blue">更新: {{ importReport.updated }} 条</span>
            <span class="r-stat orange">跳过: {{ importReport.skipped }} 条</span>
          </div>
          <div v-if="importReport.errors?.length" class="report-errors">
            <div v-for="err in importReport.errors" :key="err" class="err-line">
              <AlertCircle :size="12" />
              <span>{{ err }}</span>
            </div>
          </div>
        </div>

        <div class="modal-actions">
          <MdButton variant="text" @click="showImportModal = false">关闭</MdButton>
          <MdButton variant="filled" :disabled="importing || !importFile" @click="handleStartImport">
            {{ importing ? '正在导入解析...' : '开始导入' }}
          </MdButton>
        </div>
      </div>
    </AdaptiveModal>

    <!-- 员工 MCP 权限侧边抽屉 -->
    <MdDrawer v-model="mcpDrawerVisible" :title="mcpDrawerTitle" width="600px">
      <div v-if="mcpDrawerLoading" class="mcp-drawer-empty">正在加载员工 MCP 工具权限...</div>
      <div v-else-if="!mcpPermissions || !mcpPermissions.services?.length" class="mcp-drawer-empty">
        暂无 MCP 服务或工具权限数据
      </div>
      <div v-else class="mcp-drawer-services">
        <div v-for="svc in mcpPermissions.services" :key="svc.service_id" class="mcp-svc-group">
          <div class="mcp-svc-header">
            <strong>{{ svc.service_name || svc.service_id }}</strong>
            <span class="mono mcp-svc-id">{{ svc.service_id }}</span>
          </div>
          <div class="mcp-tool-list">
            <div v-for="tool in svc.tools" :key="tool.tool_id" class="mcp-tool-row">
              <div class="mcp-tool-info">
                <div class="mcp-tool-title-line">
                  <span class="mono mcp-tool-name">{{ tool.tool_name }}</span>
                  <span class="mcp-risk-pill">{{ tool.risk_level }}</span>
                </div>
                <p v-if="tool.description" class="mcp-tool-desc">{{ tool.description }}</p>
              </div>
              <div class="mcp-tool-ops">
                <span :class="['mcp-perm-badge', getToolStatusMeta(tool.status).cls]">
                  {{ getToolStatusMeta(tool.status).label }}
                </span>
                <button
                  v-if="tool.status === 'none' || tool.status === 'not_granted' || !tool.status"
                  type="button"
                  class="mcp-op-btn grant"
                  :disabled="mcpActionBusyKey === `grant:${tool.tool_id}`"
                  @click="handleGrantToolInDrawer(svc.service_id, tool)"
                >
                  开通
                </button>
                <button
                  v-else-if="(tool.status === 'granted' || tool.status === 'approved') && tool.grant_id"
                  type="button"
                  class="mcp-op-btn revoke"
                  :disabled="mcpActionBusyKey === `revoke:${tool.tool_id}`"
                  @click="handleRevokeToolInDrawer(tool)"
                >
                  撤销
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </MdDrawer>
  </div>
</template>

<style scoped>
.admin-employees-view {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.page-top-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 16px;
}

.page-title {
  font-size: 20px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.page-desc {
  font-size: 13px;
  color: var(--md-sys-color-outline);
}

.top-actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}

.action-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  text-decoration: none;
  transition: all 0.2s ease;
}

.action-btn.outline {
  border: 1px solid rgba(0, 0, 0, 0.08);
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface);
}

.action-btn.primary {
  background-color: var(--md-sys-color-primary);
  color: var(--md-sys-color-on-primary);
}

.search-toolbar {
  display: flex;
  gap: 10px;
}

.search-input-wrap {
  position: relative;
  display: flex;
  align-items: center;
}

.s-icon {
  position: absolute;
  left: 12px;
  color: var(--md-sys-color-outline);
}

.s-input {
  width: 320px;
  padding: 8px 14px 8px 36px;
  border-radius: var(--md-sys-shape-corner-full);
  border: 1px solid rgba(0, 0, 0, 0.06);
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface);
  font-size: 13px;
  font-family: var(--md-sys-typescale-font-family-brand);
  outline: none;
}

.s-input:focus {
  border-color: var(--md-sys-color-primary);
}

.filter-btn {
  padding: 8px 18px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-surface-container-highest);
  color: var(--md-sys-color-on-surface);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
}

.table-card {
  background-color: var(--md-sys-color-surface-container-lowest);
  border: 1px solid rgba(0, 0, 0, 0.04);
  border-radius: 20px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.03), 0 1px 2px rgba(0, 0, 0, 0.02);
  overflow-x: auto;
}

.m3-admin-table {
  width: 100%;
  border-collapse: collapse;
  text-align: left;
  font-size: 13px;
}

.m3-admin-table th {
  padding: 12px 16px;
  background-color: var(--md-sys-color-surface-container-low);
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
  border-bottom: 1px solid rgba(0, 0, 0, 0.04);
}

.m3-admin-table td {
  padding: 12px 16px;
  border-bottom: 1px solid rgba(0, 0, 0, 0.04);
  color: var(--md-sys-color-on-surface);
  font-variant-numeric: tabular-nums;
}

.mono { font-family: var(--md-sys-typescale-font-family-code); }
.font-bold { font-weight: 600; }
.time-cell { font-size: 12px; color: var(--md-sys-color-outline); }

.status-pill {
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 11px;
  font-weight: 500;
  background-color: #FEE2E2;
  color: #B91C1C;
}

.status-pill.active {
  background-color: #E6F4EA;
  color: #137333;
}

.token-pill {
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 11px;
  font-weight: 500;
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-outline);
}

.token-pill.claimed {
  background-color: var(--md-sys-color-surface-container-highest);
  color: var(--md-sys-color-on-surface);
}

.row-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

.row-btn {
  width: 28px;
  height: 28px;
  border-radius: 6px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--md-sys-color-on-surface-variant);
  background-color: var(--md-sys-color-surface-container);
  cursor: pointer;
}

.row-btn:hover {
  background-color: var(--md-sys-color-surface-container-highest);
}

.row-btn.danger:hover {
  color: var(--md-sys-color-error);
}

.empty-cell {
  text-align: center;
  padding: 40px;
  color: var(--md-sys-color-outline);
}

.table-pagination {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 12px;
  padding: 14px 16px;
}

.p-btn {
  padding: 6px 14px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface);
  font-size: 12px;
  cursor: pointer;
}

.p-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.p-info {
  font-size: 12px;
  color: var(--md-sys-color-outline);
}

/* 弹窗表单 */
.modal-form {
  padding: 8px 4px 16px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.f-group {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.f-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.m3-modal-input {
  padding: 10px 12px;
  border-radius: var(--md-sys-shape-corner-small);
  border: 1px solid var(--md-sys-color-outline);
  background-color: var(--md-sys-color-surface-container-low);
  color: var(--md-sys-color-on-surface);
  font-size: 14px;
  outline: none;
}

.checkbox-group {
  margin-top: 6px;
}

.checkbox-label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  cursor: pointer;
}

.modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 16px;
}

/* 导入区域 */
.import-modal-body {
  padding: 8px 4px 16px;
}

.import-tip {
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
  line-height: 1.5;
  margin-bottom: 16px;
}

.file-drop-area {
  position: relative;
  border: 2px dashed var(--md-sys-color-outline);
  border-radius: var(--md-sys-shape-corner-medium);
  padding: 30px;
  text-align: center;
  margin-bottom: 16px;
}

.file-drop-area input {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  opacity: 0;
  cursor: pointer;
}

.file-drop-text {
  display: flex;
  flex-direction: column;
  align-items: center;
  font-size: 14px;
  color: var(--md-sys-color-on-surface);
}

.report-box {
  padding: 12px 16px;
  background-color: var(--md-sys-color-surface-container);
  border-radius: var(--md-sys-shape-corner-small);
  font-size: 13px;
  margin-bottom: 16px;
}

.report-title {
  font-weight: 700;
  margin-bottom: 6px;
}

.report-stats {
  display: flex;
  gap: 12px;
  font-weight: 600;
}

.r-stat.green { color: #059669; }
.r-stat.blue { color: #2563eb; }
.r-stat.orange { color: #d97706; }

.report-errors {
  margin-top: 8px;
  font-size: 12px;
  color: var(--md-sys-color-error);
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.err-line {
  display: flex;
  align-items: center;
  gap: 4px;
}

.mcp-drawer-empty {
  padding: 32px 16px;
  text-align: center;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.mcp-drawer-services {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.mcp-svc-group {
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: var(--md-sys-shape-corner-medium);
  overflow: hidden;
  background-color: var(--md-sys-color-surface-container-lowest);
}

.mcp-svc-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px;
  background-color: var(--md-sys-color-surface-container);
  font-size: 13px;
}

.mcp-svc-id {
  font-size: 11.5px;
  color: var(--md-sys-color-on-surface-variant);
}

.mcp-tool-list {
  display: flex;
  flex-direction: column;
}

.mcp-tool-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 14px;
  border-top: 1px solid var(--md-sys-color-outline-variant);
}

.mcp-tool-info {
  min-width: 0;
  flex: 1;
}

.mcp-tool-title-line {
  display: flex;
  align-items: center;
  gap: 6px;
}

.mcp-tool-name {
  font-size: 12.5px;
  font-weight: 600;
}

.mcp-risk-pill {
  font-size: 10.5px;
  padding: 1px 6px;
  border-radius: 4px;
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface-variant);
}

.mcp-tool-desc {
  margin: 4px 0 0;
  font-size: 11.5px;
  color: var(--md-sys-color-on-surface-variant);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mcp-tool-ops {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.mcp-perm-badge {
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 11px;
  font-weight: 500;
}

.mcp-perm-badge.perm-auto {
  background-color: #E6F4EA;
  color: #137333;
}

.mcp-perm-badge.perm-granted {
  background-color: #E0F2FE;
  color: #0369A1;
}

.mcp-perm-badge.perm-pending {
  background-color: #FEF3C7;
  color: #92400E;
}

.mcp-perm-badge.perm-none {
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface-variant);
}

.mcp-op-btn {
  padding: 3px 10px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 11.5px;
  font-weight: 600;
  cursor: pointer;
}

.mcp-op-btn.grant {
  background-color: var(--md-sys-color-primary);
  color: var(--md-sys-color-on-primary);
}

.mcp-op-btn.revoke {
  background-color: #FEE2E2;
  color: #B91C1C;
}

.mcp-op-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.rotating {
  animation: spin 1s linear infinite;
}

.role-select {
  height: 28px;
  padding: 0 8px;
  border-radius: 8px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface);
  color: var(--md-sys-color-on-surface);
  font-size: 12px;
  cursor: pointer;
}

.role-select.role-super_admin {
  border-color: rgba(124, 58, 237, 0.45);
  background: rgba(124, 58, 237, 0.1);
  color: #6d28d9;
  font-weight: 600;
}

.role-select.role-operator {
  border-color: rgba(14, 165, 233, 0.45);
  background: rgba(14, 165, 233, 0.1);
  color: #0369a1;
  font-weight: 600;
}

.role-select.role-auditor {
  border-color: rgba(16, 185, 129, 0.45);
  background: rgba(16, 185, 129, 0.1);
  color: #047857;
  font-weight: 600;
}

.role-select:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.role-filter-select {
  min-width: 140px;
}

.role-assign-select {
  min-width: 126px;
}

.emp-name-link {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--md-sys-color-on-surface);
  font: inherit;
  cursor: pointer;
}

.emp-name-link:hover {
  color: var(--md-sys-color-primary);
  text-decoration: underline;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
