<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  Activity,
  AlertCircle,
  ArrowRight,
  BarChart3,
  BookOpen,
  Bot,
  Check,
  CheckCircle,
  ChevronDown,
  ChevronUp,
  Code,
  Copy,
  FileSpreadsheet,
  FileText,
  FolderKanban,
  Info,
  Key,
  Layers,
  ListChecks,
  MessageSquarePlus,
  RefreshCw,
  Search,
  SearchX,
  ServerCrash,
  Shield,
  ShieldCheck,
  Wrench,
  X,
  Zap,
} from 'lucide-vue-next'
import AdaptiveModal from '@/components/m3/AdaptiveModal.vue'
import MdButton from '@/components/m3/MdButton.vue'
import MdCard from '@/components/m3/MdCard.vue'
import MdDrawer from '@/components/m3/MdDrawer.vue'
import MdSwitch from '@/components/m3/MdSwitch.vue'
import McpApplyModal from '@/components/mcp/McpApplyModal.vue'
import McpQuickstartGuide from '@/components/mcp/McpQuickstartGuide.vue'
import { useToast } from '@/composables/useToast'
import { useOneChat } from '@/composables/useOneChat'
import { useAuthStore } from '@/stores/auth'
import { copyToClipboard } from '@/utils/clipboard'
import { buildMcpPatchSnippet } from '@/utils/cordisPatch'
import {
  getMcpErrorMessage,
  getPortalCapabilities,
  getPortalCapabilityDetail,
  getPortalMyConfig,
  getPortalMyGrants,
  getPortalMyMcps,
  getPortalMyRequests,
  getPortalOverview,
  isMcpEngineUnavailable,
  togglePortalServiceEnabled,
  unbindPortalServiceBinding,
  updatePortalServiceBinding,
} from '@/api/mcp'
import type {
  PermissionRequest,
  PortalCapabilityCard,
  PortalCapabilityDetail,
  PortalOverview,
  PortalToolItem,
  UserClientConfig,
  UserMcpDetail,
} from '@/types/mcp'
import {
  computeEffectiveEnabled,
  countEffectiveEnabledCapabilities,
  getCapabilityAccessBadge,
  getCapabilitySwitchAction,
  getMyMcpStatusLabel,
  getMyMcpStatusTone,
  isServiceUnavailable,
} from './mcpStatus'

const toast = useToast()
const { launchOneChat } = useOneChat()
const authStore = useAuthStore()
const router = useRouter()

// 核心身份直接绑定 RgOne 员工态
const isLoggedIn = computed(() => authStore.isEmployeeLoggedIn)
const currentUserId = computed(() => authStore.empNo || '')
const currentUserName = computed(() => authStore.empName || authStore.empNo || '未登录')
const myEffectiveMcpCount = computed(() =>
  capabilities.value.length > 0
    ? countEffectiveEnabledCapabilities(capabilities.value)
    : (overview.value?.my_mcp_count ?? 0)
)

// 引擎可用性（故障隔离，绝不拖垮 RgOne 主站）
const engineUnavailable = ref(false)
const engineErrorMessage = ref('')

// 数据状态
const loadingOverview = ref(true)
const overview = ref<PortalOverview | null>(null)
const loadingCapabilities = ref(true)
const capabilities = ref<PortalCapabilityCard[]>([])

const searchInputRef = ref<HTMLInputElement | null>(null)
const searchKeyword = ref('')
const selectedCategory = ref('全部')
const sortBy = ref<'popular' | 'recent_active' | 'newest'>('popular')

// 一键接入弹窗
const accessModalVisible = ref(false)
const selectedCap = ref<PortalCapabilityCard | null>(null)
const activeAccessTab = ref<'dsh' | 'form' | 'json' | 'prompt'>('dsh')
const pendingAccessCap = ref<PortalCapabilityCard | null | undefined>(undefined)

// 能力详情抽屉
const detailDrawerVisible = ref(false)
const loadingDetail = ref(false)
const currentDetail = ref<PortalCapabilityDetail | null>(null)
const expandedTools = ref<Set<string>>(new Set())

// 员工授权与凭据资产
const userClientConfig = ref<UserClientConfig | null>(null)
const myGrantedToolIds = ref<Set<string>>(new Set())

// 权限申请弹窗
const selectedToolIdsForApply = ref<Set<string>>(new Set())
const applyModalVisible = ref(false)
const applyModalServiceId = ref('')
const applyModalDetail = ref<PortalCapabilityDetail | null>(null)
const applyModalInitialToolIds = ref<string[]>([])
const applyModalAccessStatus = ref('')

// 申请记录抽屉
const myRequestsDrawerVisible = ref(false)
const myRequests = ref<PermissionRequest[]>([])
const loadingMyRequests = ref(false)

// 我的 MCP 抽屉与改密弹窗
const myMcpsDrawerVisible = ref(false)
const loadingMyMcps = ref(false)
const myMcpsList = ref<UserMcpDetail[]>([])
const editBindingModalVisible = ref(false)
const editingMcpItem = ref<UserMcpDetail | null>(null)
const editBindingForm = ref({ username: '', password: '' })
const submittingEditBinding = ref(false)

// 接入指引弹窗
const guideModalVisible = ref(false)
const togglingServiceIds = ref<Set<string>>(new Set())

let activeAbortController: AbortController | null = null

const pendingRequestsCount = computed(() =>
  myRequests.value.filter((item) => item.status === 'pending').length
)

const currentServiceExistingBinding = computed(() => {
  const targetId = applyModalServiceId.value || currentDetail.value?.id
  if (!targetId || !myMcpsList.value.length) return null
  return (
    myMcpsList.value.find(
      (item) =>
        item.service_id === targetId &&
        (item.credential_status === 'saved' ||
          item.credential_status === 'verified' ||
          item.credential_status === 'active')
    ) || null
  )
})

function isInternalGatewayCandidate(raw: string): boolean {
  try {
    const parsed = new URL(raw, window.location.origin)
    if (parsed.port === '8080') return true
    if (['hub-core', 'ai-capability-hub', 'capability-hub', 'localhost'].includes(parsed.hostname)) {
      return parsed.origin !== window.location.origin
    }
    return false
  } catch {
    return true
  }
}

const currentGatewayUrl = computed(() => {
  const fallback = `${window.location.origin}/mcp/`
  const candidate = userClientConfig.value?.gateway_url || currentDetail.value?.gateway_url
  if (!candidate || isInternalGatewayCandidate(candidate)) {
    return fallback
  }
  return candidate.endsWith('/mcp') ? `${candidate}/` : candidate
})

const filteredUsageExamples = computed(() => {
  const examples = currentDetail.value?.usage_examples || []
  return examples.filter(
    (example) => typeof example === 'string' && example.trim() && !/^使用\s+\S+\s+分析业务数据/.test(example.trim())
  )
})

const availableCategories = computed(() => {
  const cats = new Set<string>(['全部'])
  capabilities.value.forEach((cap) => {
    if (cap.category) cats.add(cap.category)
  })
  return Array.from(cats)
})

const filteredCapabilities = computed(() => {
  return capabilities.value.filter((cap) => {
    if (selectedCategory.value !== '全部' && cap.category !== selectedCategory.value) {
      return false
    }
    const kw = searchKeyword.value.trim().toLowerCase()
    if (!kw) return true
    return (
      cap.name.toLowerCase().includes(kw) ||
      (cap.description || '').toLowerCase().includes(kw) ||
      (cap.category || '').toLowerCase().includes(kw)
    )
  })
})

const generatedMcpJson = computed(() => {
  const token = userClientConfig.value?.token || ''
  const config = {
    mcpServers: {
      'rgone-hub': {
        transport: 'streamable-http',
        url: currentGatewayUrl.value,
        headers: token ? { Authorization: `Bearer ${token}` } : undefined,
      },
    },
  }
  return JSON.stringify(config, null, 2)
})

const mcpPatchSnippet = computed(() => {
  const token = userClientConfig.value?.token || ''
  if (!token) return ''
  return buildMcpPatchSnippet(currentGatewayUrl.value, token)
})

function goToHomePatch() {
  guideModalVisible.value = false
  router.push({ name: 'home-guide', query: { setup: 'patch' }, hash: '#harness-config' })
}

const generatedNaturalLanguagePrompt = computed(() => {
  const name = selectedCap.value ? selectedCap.value.name : 'AI Capability Hub'
  const desc = selectedCap.value?.description
    ? `主要功能：${selectedCap.value.description}`
    : '提供企业统一业务能力'
  return `请帮我添加并配置以下 MCP 服务：
- 服务名称: rgone-hub（${name}）
- 传输协议: Streamable HTTP
- 端点地址: ${currentGatewayUrl.value}
- 鉴权: 请保留 Authorization 请求头，由我在客户端填写 Bearer Token。
- 说明: ${desc}
如果客户端是 DeepSeek Harness，请使用 RgOne 下载的 cordis.patch.yml。配置完成后重新加载 MCP 工具列表。`
})

const selectableToolsCount = computed(() => {
  if (!currentDetail.value) return 0
  return currentDetail.value.tools.filter((tool) => isToolSelectable(tool)).length
})

const allSelectableSelected = computed(() => {
  if (!currentDetail.value) return false
  const selectable = currentDetail.value.tools.filter((tool) => isToolSelectable(tool))
  return (
    selectable.length > 0 &&
    selectable.every((tool) => selectedToolIdsForApply.value.has(getToolKey(tool)))
  )
})

function openEmployeeLogin() {
  window.dispatchEvent(
    new CustomEvent('rgone:open-login', {
      detail: { mode: 'employee' },
    })
  )
}

function handleAccessClick(cap?: PortalCapabilityCard) {
  if (!isLoggedIn.value) {
    pendingAccessCap.value = cap ?? null
    toast.info('请先使用小秘书工号登录，以便为您自动签发专属 MCP 鉴权 Token')
    openEmployeeLogin()
    return
  }
  if (cap) {
    openAccessModal(cap)
  } else {
    openGlobalAccessModal()
  }
}

function openGlobalAccessModal() {
  selectedCap.value = null
  activeAccessTab.value = 'dsh'
  accessModalVisible.value = true
}

function openAccessModal(cap: PortalCapabilityCard) {
  selectedCap.value = cap
  activeAccessTab.value = 'dsh'
  accessModalVisible.value = true
}

function getCategoryIcon(cat?: string) {
  if (!cat) return Bot
  if (cat.includes('知识') || cat.includes('文档')) return FileText
  if (cat.includes('数据') || cat.includes('分析')) return BarChart3
  if (cat.includes('业务') || cat.includes('协作')) return FolderKanban
  return Bot
}

function getToolKey(tool: PortalToolItem): string {
  return tool.id || tool.namespace_name || tool.name
}

function isToolL0(tool: PortalToolItem): boolean {
  return (tool.risk_level || '').toUpperCase() === 'L0'
}

function isToolGranted(tool: PortalToolItem): boolean {
  if (isToolL0(tool)) return true
  const tid = getToolKey(tool)
  return (
    (Boolean(tid) && myGrantedToolIds.value.has(tid)) ||
    (Boolean(tool.namespace_name) && myGrantedToolIds.value.has(tool.namespace_name))
  )
}

function isToolSelectable(tool: PortalToolItem): boolean {
  return !isToolL0(tool) && !isToolGranted(tool)
}

function getToolBusinessTitle(tool: PortalToolItem): string {
  const rawName = tool.name || tool.namespace_name || ''
  const cleanName = rawName.includes('__') ? rawName.split('__')[1] || rawName : rawName
  const knownMap: Record<string, string> = {
    send_notification: '发送消息通知',
    list_pending: '查询待办消息列表',
    portfolio_summary: '投资组合汇总分析',
    market_quotes: '实时市场行情查询',
    risk_assessment: '资产风险合规评估',
    document_export: '业务文档格式导出',
    search_docs: '业务知识文档检索',
    export_pdf: '导出为 PDF 报告',
    export_excel: '导出为 Excel 表格',
  }
  if (knownMap[cleanName]) return knownMap[cleanName]

  const desc = (tool.description || '').trim()
  if (desc) {
    const firstSentence = desc.split(/[。；;\n]/)[0]?.trim() || ''
    if (firstSentence && firstSentence.length <= 18) return firstSentence
    if (desc.length <= 22) return desc
    return `${desc.slice(0, 16)}...`
  }

  const words = cleanName.split(/[_-]/).filter(Boolean)
  if (words.length > 0) {
    return words.map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(' ')
  }
  return rawName || '未知功能'
}

function getToolBusinessDesc(tool: PortalToolItem): string {
  const title = getToolBusinessTitle(tool)
  const desc = (tool.description || '').trim()
  if (desc && desc !== title) return desc
  return isToolL0(tool)
    ? '基础只读功能，连接本服务后在 AI 客户端中输入自然语言即可直接调用。'
    : '涉及业务写入或敏感数据，需勾选申请开通后方可在 AI 对话中启用。'
}

function toggleToolSelection(tool: PortalToolItem) {
  const tid = getToolKey(tool)
  const next = new Set(selectedToolIdsForApply.value)
  if (next.has(tid)) {
    next.delete(tid)
  } else {
    next.add(tid)
  }
  selectedToolIdsForApply.value = next
}

function toggleSelectAllNonL0() {
  if (!currentDetail.value) return
  const selectable = currentDetail.value.tools.filter((tool) => isToolSelectable(tool))
  const next = new Set(selectedToolIdsForApply.value)
  if (allSelectableSelected.value) {
    selectable.forEach((tool) => next.delete(getToolKey(tool)))
  } else {
    selectable.forEach((tool) => next.add(getToolKey(tool)))
  }
  selectedToolIdsForApply.value = next
}

interface HumanSchemaField {
  name: string
  type: string
  required: boolean
  description: string
  enumValues: string[]
  defaultValue?: string
}

function extractSchemaFields(schema: Record<string, unknown> | undefined): HumanSchemaField[] {
  if (!schema || typeof schema.properties !== 'object' || schema.properties === null) {
    return []
  }
  const propsObj = schema.properties as Record<string, Record<string, unknown>>
  const requiredSet = new Set(
    Array.isArray(schema.required) ? schema.required.map((r) => String(r)) : []
  )
  return Object.entries(propsObj).map(([name, prop]) => ({
    name,
    type: String(prop?.type || 'string'),
    required: requiredSet.has(name),
    description: String(prop?.description || '暂无参数说明'),
    enumValues: Array.isArray(prop?.enum) ? prop.enum.map((v) => String(v)) : [],
    defaultValue: prop?.default !== undefined ? String(prop.default) : undefined,
  }))
}

function getCredentialDisplayText(item: UserMcpDetail): string {
  const summary = item.credential_summary
  if (summary?.display_label && summary?.display_value) {
    return `${summary.display_label}：${summary.display_value}`
  }
  if (summary?.username) {
    return `业务账号：${summary.username}`
  }
  return '专属配置：待填写'
}

const pendingApplyAfterLogin = ref(false)

const selectedCapNeedsConfig = computed(() => {
  if (!selectedCap.value?.credential_schema?.enabled) return false
  if (!isLoggedIn.value) return true
  const existing = myMcpsList.value.find((m) => m.service_id === selectedCap.value?.id)
  if (!existing) return true
  return (
    existing.credential_status === 'missing' ||
    existing.credential_status === 'unbound' ||
    existing.credential_status === 'invalid'
  )
})

function goToConfigFromAccess() {
  const capId = selectedCap.value?.id
  accessModalVisible.value = false
  if (capId) {
    const existing = myMcpsList.value.find((m) => m.service_id === capId)
    if (existing) {
      openEditBindingDialog(existing)
      return
    }
    void openDetailDrawer(capId)
  }
}

function toggleToolSchema(toolName: string) {
  const next = new Set(expandedTools.value)
  if (next.has(toolName)) {
    next.delete(toolName)
  } else {
    next.add(toolName)
  }
  expandedTools.value = next
}

function resetSignal(): AbortSignal {
  if (activeAbortController) {
    activeAbortController.abort()
  }
  activeAbortController = new AbortController()
  return activeAbortController.signal
}

function markEngineError(err: unknown) {
  if (isMcpEngineUnavailable(err)) {
    engineUnavailable.value = true
    engineErrorMessage.value = getMcpErrorMessage(err, '能力引擎暂不可用')
  }
}

async function loadOverview(signal?: AbortSignal) {
  loadingOverview.value = true
  try {
    overview.value = await getPortalOverview(signal)
    engineUnavailable.value = false
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === 'AbortError') return
    markEngineError(err)
  } finally {
    loadingOverview.value = false
  }
}

async function loadCapabilities(signal?: AbortSignal) {
  loadingCapabilities.value = true
  try {
    capabilities.value = await getPortalCapabilities(
      {
        category: selectedCategory.value !== '全部' ? selectedCategory.value : undefined,
        sort_by: sortBy.value,
      },
      signal
    )
    engineUnavailable.value = false
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === 'AbortError') return
    markEngineError(err)
  } finally {
    loadingCapabilities.value = false
  }
}

async function loadMyMcps(signal?: AbortSignal) {
  if (!isLoggedIn.value) {
    myMcpsList.value = []
    return
  }
  loadingMyMcps.value = true
  try {
    myMcpsList.value = await getPortalMyMcps(true, signal)
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === 'AbortError') return
    markEngineError(err)
  } finally {
    loadingMyMcps.value = false
  }
}

async function loadUserConfigAndGrants(signal?: AbortSignal) {
  if (!isLoggedIn.value || !currentUserId.value) {
    userClientConfig.value = null
    myGrantedToolIds.value = new Set()
    myRequests.value = []
    myMcpsList.value = []
    return
  }
  try {
    void loadMyMcps(signal).catch(() => [])
    const [cfg, grants, reqs] = await Promise.all([
      getPortalMyConfig(currentUserId.value, signal),
      getPortalMyGrants(currentUserId.value, signal),
      getPortalMyRequests(currentUserId.value, signal).catch(() => []),
    ])
    userClientConfig.value = cfg
    myGrantedToolIds.value = new Set(grants.granted_tool_ids || [])
    myRequests.value = Array.isArray(reqs) ? reqs : []
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === 'AbortError') return
    markEngineError(err)
  }
}

async function reloadAll() {
  const signal = resetSignal()
  engineUnavailable.value = false
  engineErrorMessage.value = ''
  await Promise.all([
    loadOverview(signal),
    loadCapabilities(signal),
    loadUserConfigAndGrants(signal),
  ])
}

function selectCategory(cat: string) {
  selectedCategory.value = cat
}

function changeSort(sort: 'popular' | 'recent_active' | 'newest') {
  sortBy.value = sort
  void loadCapabilities()
}

function resetFilters() {
  searchKeyword.value = ''
  selectedCategory.value = '全部'
  sortBy.value = 'popular'
  void loadCapabilities()
}

const detailActiveTab = ref<'quickstart' | 'tools'>('quickstart')

const currentDetailCap = computed(
  () => capabilities.value.find((item) => item.id === currentDetail.value?.id) || null
)

const currentDetailNewToolsCount = computed(() =>
  currentDetailCap.value?.has_new_tools ? (currentDetailCap.value.ungranted_tool_count ?? 0) : 0
)

async function openDetailDrawer(id: string, initialTab: 'quickstart' | 'tools' = 'quickstart') {
  detailDrawerVisible.value = true
  detailActiveTab.value = initialTab
  loadingDetail.value = true
  expandedTools.value = new Set()
  selectedToolIdsForApply.value = new Set()
  try {
    currentDetail.value = await getPortalCapabilityDetail(id)
    if (isLoggedIn.value) {
      await loadUserConfigAndGrants()
    }
  } catch (err: unknown) {
    detailDrawerVisible.value = false
    if (isMcpEngineUnavailable(err)) {
      markEngineError(err)
      toast.error(getMcpErrorMessage(err, '能力引擎暂不可用'))
    } else {
      toast.error(getMcpErrorMessage(err, '获取能力详情失败'))
    }
  } finally {
    loadingDetail.value = false
  }
}

function openApplyModal() {
  if (!isLoggedIn.value) {
    pendingApplyAfterLogin.value = true
    toast.info('提交功能权限申请需先登录小秘书工号')
    openEmployeeLogin()
    return
  }
  pendingApplyAfterLogin.value = false
  if (selectedToolIdsForApply.value.size === 0) {
    toast.warning('请先勾选需要申请开通的功能')
    return
  }
  applyModalServiceId.value = currentDetail.value?.id || ''
  applyModalDetail.value = currentDetail.value
  applyModalInitialToolIds.value = Array.from(selectedToolIdsForApply.value)
  applyModalAccessStatus.value = ''
  applyModalVisible.value = true
}

function openApplyNewToolsFromMyMcp(item: UserMcpDetail) {
  if (!isLoggedIn.value) {
    openEmployeeLogin()
    return
  }
  applyModalServiceId.value = item.service_id
  applyModalDetail.value = null
  applyModalInitialToolIds.value = [...(item.ungranted_tool_ids || [])]
  applyModalAccessStatus.value = item.access_status || ''
  applyModalVisible.value = true
}

async function handleApplySubmitted(serviceId: string) {
  const submittedCap = capabilities.value.find((item) => item.id === serviceId)
  if (
    submittedCap &&
    submittedCap.access_status !== 'granted' &&
    submittedCap.access_status !== 'auto_granted'
  ) {
    submittedCap.access_status = 'pending'
    submittedCap.effective_enabled = false
  }
  selectedToolIdsForApply.value = new Set()
  const refreshes: Promise<unknown>[] = [
    loadUserConfigAndGrants(),
    loadCapabilities(),
    loadOverview(),
  ]
  if (myMcpsDrawerVisible.value) {
    refreshes.push(loadMyMcps())
  }
  await Promise.all(refreshes)
}

function handleMenuMyMcps() {
  if (!isLoggedIn.value) {
    openEmployeeLogin()
    return
  }
  myMcpsDrawerVisible.value = true
  void loadMyMcps()
}

function handleMenuMyRequests() {
  if (!isLoggedIn.value) {
    openEmployeeLogin()
    return
  }
  myRequestsDrawerVisible.value = true
  void loadMyRequests()
}

async function loadMyRequests() {
  loadingMyRequests.value = true
  try {
    myRequests.value = await getPortalMyRequests(currentUserId.value)
  } catch (err: unknown) {
    toast.error(getMcpErrorMessage(err, '加载申请历史失败'))
  } finally {
    loadingMyRequests.value = false
  }
}

function openEditBindingDialog(item: UserMcpDetail) {
  editingMcpItem.value = item
  editBindingForm.value = {
    username: item.credential_summary?.username || '',
    password: '',
  }
  editBindingModalVisible.value = true
}

async function submitEditBinding() {
  if (!editingMcpItem.value) return
  if (!editBindingForm.value.username.trim()) {
    toast.warning('请输入业务用户名')
    return
  }
  submittingEditBinding.value = true
  try {
    const payload: Record<string, string> = {
      username: editBindingForm.value.username.trim(),
    }
    if (editBindingForm.value.password) {
      payload.password = editBindingForm.value.password
    }
    await updatePortalServiceBinding(editingMcpItem.value.service_id, payload)
    toast.success('业务凭据已更新，原会话已失效')
    editBindingModalVisible.value = false
    await loadMyMcps()
  } catch (err: unknown) {
    toast.error(getMcpErrorMessage(err, '保存凭据失败，请重试'))
  } finally {
    submittingEditBinding.value = false
  }
}

async function handleUnbindService(item: UserMcpDetail) {
  if (
    !window.confirm(
      `确定要解绑 ${item.service_name} 的个人业务凭据吗？解绑后将立即阻断后续需要此绑定的工具调用。`
    )
  ) {
    return
  }
  try {
    await unbindPortalServiceBinding(item.service_id)
    toast.success(`已解绑 ${item.service_name} 的业务凭据`)
    await loadMyMcps()
  } catch (err: unknown) {
    toast.error(getMcpErrorMessage(err, '解绑失败，请重试'))
  }
}

function openAccessModalFromDetail() {
  if (!currentDetail.value) return
  const cap: PortalCapabilityCard = {
    id: currentDetail.value.id,
    name: currentDetail.value.name,
    description: currentDetail.value.description,
    category: currentDetail.value.category,
    tools_count: currentDetail.value.tools.length,
    status: currentDetail.value.status,
    auth_mode: currentDetail.value.auth_mode,
    auth_label: currentDetail.value.auth_label,
    auth_guide: currentDetail.value.auth_guide,
    auth_entry_url: currentDetail.value.auth_entry_url,
    call_count: currentDetail.value.total_calls,
    recent_calls_7d: currentDetail.value.recent_calls_7d,
    last_active_at: currentDetail.value.last_active_at,
    created_at: currentDetail.value.created_at,
  }
  detailDrawerVisible.value = false
  handleAccessClick(cap)
}

function openQuickApplyModal(cap: PortalCapabilityCard) {
  if (!isLoggedIn.value) {
    pendingApplyAfterLogin.value = true
    toast.info('提交功能权限申请需先登录小秘书工号')
    openEmployeeLogin()
    return
  }
  if (getCapabilitySwitchAction(cap) === 'locked_pending') {
    toast.info('该能力权限申请正在审批中，请耐心等待')
    return
  }
  applyModalServiceId.value = cap.id
  applyModalDetail.value = null
  applyModalInitialToolIds.value = []
  applyModalAccessStatus.value = cap.access_status || ''
  applyModalVisible.value = true
}

function handleCardSwitchChange(cap: PortalCapabilityCard, val: boolean) {
  const action = getCapabilitySwitchAction(cap)
  if (action === 'locked_pending') return
  if (action === 'apply') {
    void openQuickApplyModal(cap)
    return
  }
  void handleToggleServiceEnabled(cap.id, val)
}

async function handleToggleServiceEnabled(serviceId: string, enabled: boolean) {
  if (!isLoggedIn.value) {
    toast.info('调整个人 MCP 装配开关需先登录小秘书工号')
    openEmployeeLogin()
    return
  }
  const nextBusy = new Set(togglingServiceIds.value)
  nextBusy.add(serviceId)
  togglingServiceIds.value = nextBusy
  try {
    const res = await togglePortalServiceEnabled(serviceId, enabled)
    const cap = capabilities.value.find((item) => item.id === serviceId)
    if (cap) {
      cap.user_enabled = res.user_enabled
      if (res.access_status) cap.access_status = res.access_status
      cap.effective_enabled =
        typeof res.effective_enabled === 'boolean'
          ? res.effective_enabled
          : computeEffectiveEnabled({ ...cap, user_enabled: res.user_enabled })
    }
    const myItem = myMcpsList.value.find((item) => item.service_id === serviceId)
    if (myItem) {
      myItem.user_enabled = res.user_enabled
      if (typeof res.effective_enabled === 'boolean') {
        myItem.effective_enabled = res.effective_enabled
      }
    }
    if (overview.value) {
      overview.value.my_mcp_count = countEffectiveEnabledCapabilities(capabilities.value)
    }
    const serviceName = cap?.name || myItem?.service_name || '该服务'
    toast.success(
      res.user_enabled
        ? `已开启「${serviceName}」，在 OneChat 新建对话或稍等片刻即可使用`
        : `已关闭「${serviceName}」，后续对话将不再调用该能力`
    )
  } catch (err: unknown) {
    toast.error(getMcpErrorMessage(err, '更新装配开关失败'))
  } finally {
    const doneBusy = new Set(togglingServiceIds.value)
    doneBusy.delete(serviceId)
    togglingServiceIds.value = doneBusy
  }
}

async function copyText(text: string, label = '内容') {
  const ok = await copyToClipboard(text)
  if (ok) {
    toast.success(`${label}已复制到剪贴板`)
  } else {
    toast.error('复制失败，请手动选择复制')
  }
}

function handlePrimaryCopy() {
  if (activeAccessTab.value === 'form') {
    void copyText(currentGatewayUrl.value, '统一 MCP 服务地址')
  } else if (activeAccessTab.value === 'json') {
    void copyText(generatedMcpJson.value, '标准 JSON 配置')
  } else {
    void copyText(generatedNaturalLanguagePrompt.value, '自然语言接入指令')
  }
}

function handleGlobalKeydown(e: KeyboardEvent) {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    searchInputRef.value?.focus()
    searchInputRef.value?.select()
  }
}

watch(
  () => [authStore.empToken, authStore.empNo],
  async () => {
    await loadUserConfigAndGrants()
    if (isLoggedIn.value && pendingAccessCap.value !== undefined) {
      const target = pendingAccessCap.value
      pendingAccessCap.value = undefined
      if (target) {
        openAccessModal(target)
      } else {
        openGlobalAccessModal()
      }
    }
    if (isLoggedIn.value && pendingApplyAfterLogin.value) {
      pendingApplyAfterLogin.value = false
      if (currentDetail.value && selectedToolIdsForApply.value.size > 0) {
        openApplyModal()
      }
    }
  }
)

onMounted(() => {
  void reloadAll()
  window.addEventListener('keydown', handleGlobalKeydown)
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', handleGlobalKeydown)
  if (activeAbortController) {
    activeAbortController.abort()
    activeAbortController = null
  }
})
</script>

<template>
  <div class="capabilities-page">
    <!-- 顶部操作工具栏 -->
    <div class="portal-toolbar">
      <div class="toolbar-search">
        <Search :size="16" class="search-icon" />
        <input
          ref="searchInputRef"
          v-model="searchKeyword"
          type="text"
          placeholder="搜业务场景、能力服务或工具... (Ctrl+K)"
          class="search-input"
        />
        <button
          v-if="searchKeyword"
          type="button"
          class="search-clear-btn"
          title="清空搜索"
          @click="searchKeyword = ''"
        >
          <X :size="14" />
        </button>
      </div>

      <div class="toolbar-actions">
        <MdButton variant="filled" @click="handleAccessClick()">
          <Zap :size="15" />
          <span>一键接入</span>
        </MdButton>
        <template v-if="isLoggedIn">
          <MdButton variant="tonal" @click="handleMenuMyMcps">
            <template #icon><Layers /></template>
            <span>我的 MCP</span>
            <span v-if="myEffectiveMcpCount > 0" class="count-pill">{{ myEffectiveMcpCount }}</span>
          </MdButton>
          <MdButton variant="tonal" @click="handleMenuMyRequests">
            <template #icon><ListChecks /></template>
            <span>申请记录</span>
            <span v-if="pendingRequestsCount > 0" class="count-pill">{{
              pendingRequestsCount
            }}</span>
          </MdButton>
        </template>
        <MdButton variant="text" @click="guideModalVisible = true">
          <BookOpen :size="15" />
          <span>接入指引</span>
        </MdButton>
      </div>
    </div>

    <!-- 故障隔离兜底卡片：当 hub-core 未启动或网关不可达时优雅降级 -->
    <MdCard v-if="engineUnavailable" variant="elevated" class="engine-down-card">
      <div class="engine-down-content">
        <div class="engine-down-icon">
          <ServerCrash :size="28" />
        </div>
        <div class="engine-down-text">
          <h2>MCP 能力引擎暂不可用</h2>
          <p>
            {{ engineErrorMessage || '无法连接下游能力引擎（hub-core），已隔离异常，RgOne 主站其他功能不受影响。' }}
          </p>
        </div>
        <MdButton variant="tonal" @click="reloadAll">
          <RefreshCw :size="15" />
          <span>重新连接</span>
        </MdButton>
      </div>
    </MdCard>

    <template v-else>
      <!-- 紧凑单行页头 -->
      <div class="capabilities-compact-header">
        <div class="compact-header-main">
          <h1 class="compact-header-title">能力中心</h1>
          <p class="compact-header-desc">开启所需业务能力，OneChat 刷新对话或重启 DSH 后即可调用</p>
        </div>
        <div class="compact-header-stats">
          <span class="compact-stat-pill">
            <strong>{{ loadingOverview ? '—' : overview?.services_count ?? '-' }}</strong> 项服务
          </span>
          <span class="compact-stat-pill">
            <strong>{{ loadingOverview ? '—' : overview?.tools_count ?? '-' }}</strong> 个工具
          </span>
          <span class="compact-stat-pill">
            <strong>{{ loadingOverview ? '—' : overview?.total_calls ?? 0 }}</strong> 次调用
          </span>
        </div>
      </div>

      <!-- OneChat 实时联动提示条 -->
      <div class="onechat-sync-banner">
        <div class="onechat-sync-text">
          <Info :size="15" class="onechat-sync-icon" />
          <span>在此启用或获批的 MCP 能力将实时同步到 OneChat 权限；开关变更后，在 OneChat 刷新页面或新建对话即可调用最新工具。</span>
        </div>
        <button type="button" class="onechat-sync-btn" @click="launchOneChat">
          <span>打开 OneChat 体验</span>
          <ArrowRight :size="14" />
        </button>
      </div>

      <!-- 筛选栏 -->
      <div class="discovery-filter-bar">
        <div class="category-tabs">
          <button
            v-for="cat in availableCategories"
            :key="cat"
            type="button"
            :class="['category-tab-btn', { 'is-active': selectedCategory === cat }]"
            @click="selectCategory(cat)"
          >
            {{ cat }}
          </button>
        </div>

        <div class="sort-selector">
          <span class="sort-label">排序:</span>
          <div class="sort-options">
            <button
              type="button"
              :class="['sort-opt-btn', { 'is-active': sortBy === 'popular' }]"
              @click="changeSort('popular')"
            >
              最受欢迎
            </button>
            <button
              type="button"
              :class="['sort-opt-btn', { 'is-active': sortBy === 'recent_active' }]"
              @click="changeSort('recent_active')"
            >
              最近活跃
            </button>
            <button
              type="button"
              :class="['sort-opt-btn', { 'is-active': sortBy === 'newest' }]"
              @click="changeSort('newest')"
            >
              最新上线
            </button>
          </div>
        </div>
      </div>

      <!-- 能力列表 -->
      <div v-if="loadingCapabilities" class="cards-skeleton-grid">
        <MdCard v-for="i in 6" :key="i" variant="elevated" class="skeleton-card">
          <div class="skeleton-line short"></div>
          <div class="skeleton-line long"></div>
          <div class="skeleton-line medium"></div>
        </MdCard>
      </div>

      <MdCard
        v-else-if="filteredCapabilities.length === 0"
        variant="filled"
        class="empty-portal-state"
      >
        <div class="empty-inner">
          <SearchX :size="36" />
          <h3>未找到符合条件的能力服务</h3>
          <p>
            {{
              searchKeyword
                ? `没有与「${searchKeyword}」匹配的结果，请尝试更换关键词`
                : '当前分类下暂无已发布能力'
            }}
          </p>
          <MdButton
            v-if="searchKeyword || selectedCategory !== '全部'"
            variant="tonal"
            @click="resetFilters"
          >
            重置筛选条件
          </MdButton>
        </div>
      </MdCard>

      <div v-else class="capabilities-grid">
        <MdCard
          v-for="cap in filteredCapabilities"
          :key="cap.id"
          variant="elevated"
          class="cap-card"
        >
          <div class="cap-card__header">
            <div class="cap-card__avatar">
              <component :is="getCategoryIcon(cap.category)" :size="22" />
            </div>
            <div class="cap-card__title-area">
              <div class="cap-card__name-row">
                <div class="cap-card__name-group">
                  <h3 class="cap-name" :title="cap.name">{{ cap.name }}</h3>
                  <span
                    class="status-indicator"
                    :class="cap.status === 'active' ? 'is-active' : 'is-degraded'"
                    :title="cap.status === 'active' ? '服务运行正常' : '服务可能降级'"
                  ></span>
                </div>
                <label
                  v-if="isLoggedIn"
                  class="cap-switch-inline"
                  :title="
                    getCapabilitySwitchAction(cap) === 'apply'
                      ? '需申请授权后启用'
                      : getCapabilitySwitchAction(cap) === 'locked_pending'
                        ? '权限审批中'
                        : '启用'
                  "
                  @click.stop
                >
                  <span class="assembly-label">启用</span>
                  <span class="compact-switch-box">
                    <MdSwitch
                      :model-value="computeEffectiveEnabled(cap)"
                      :disabled="
                        togglingServiceIds.has(cap.id) ||
                        getCapabilitySwitchAction(cap) === 'locked_pending'
                      "
                      @update:model-value="(val) => handleCardSwitchChange(cap, val)"
                    />
                  </span>
                </label>
              </div>
              <div class="cap-card__tags">
                <span class="category-pill">{{ cap.category || '通用' }}</span>
                <span
                  v-if="getCapabilityAccessBadge(cap)"
                  class="access-status-pill"
                  :class="`tone-${getCapabilityAccessBadge(cap)!.tone}`"
                >
                  {{ getCapabilityAccessBadge(cap)!.label }}
                </span>
                <button
                  v-if="cap.has_new_tools && (cap.ungranted_tool_count ?? 0) > 0"
                  type="button"
                  class="new-tools-pill new-tools-pill--clickable"
                  :title="`查看并申请 ${cap.ungranted_tool_count} 项新功能`"
                  @click.stop="openDetailDrawer(cap.id, 'tools')"
                >
                  +{{ cap.ungranted_tool_count }} 项新功能可申请
                </button>
                <span class="auth-pill" :title="cap.auth_label">
                  <Shield :size="12" />
                  <span>{{ cap.auth_label || 'Hub 统一认证' }}</span>
                </span>
              </div>
            </div>
          </div>

          <p class="cap-card__desc" :title="cap.description || '暂无业务描述'">
            {{ cap.description || '为本地智能助手提供高可用、标准化的业务能力集成接口。' }}
          </p>

          <div class="cap-card__metrics">
            <div class="metric-item">
              <Wrench :size="14" />
              <span>包含 <strong>{{ cap.tools_count }}</strong> 个工具</span>
            </div>
            <div class="metric-item">
              <Activity :size="14" />
              <span v-if="cap.call_count > 0">累计调用 <strong>{{ cap.call_count }}</strong> 次</span>
              <span v-else>新上线</span>
            </div>
          </div>

          <div class="cap-card__footer">
            <MdButton
              v-if="isLoggedIn && getCapabilitySwitchAction(cap) === 'apply'"
              variant="filled"
              @click="openQuickApplyModal(cap)"
            >
              <span>申请启用</span>
            </MdButton>
            <MdButton
              v-else-if="isLoggedIn && getCapabilitySwitchAction(cap) === 'locked_pending'"
              variant="tonal"
              disabled
            >
              <span>审批中</span>
            </MdButton>
            <MdButton variant="tonal" @click="openDetailDrawer(cap.id)">
              <span>查看详情</span>
              <ArrowRight :size="14" />
            </MdButton>
          </div>
        </MdCard>
      </div>
    </template>

    <!-- 1. 一键接入弹窗 -->
    <AdaptiveModal
      v-model="accessModalVisible"
      :title="selectedCap ? `接入能力: ${selectedCap.name}` : '一键接入企业 AI 能力'"
      max-width="860px"
    >
      <div class="access-panel">
        <div class="aggregation-banner">
          <Info :size="18" class="banner-icon" />
          <div class="banner-content">
            <p class="banner-title">平台聚合统一端点提示</p>
            <p class="banner-text">
              在客户端添加一次 <code>rgone-hub</code>，即可发现当前账号已启用且有权限的工具。个人开关、工具审批和业务凭据在本页管理。
            </p>
          </div>
        </div>

        <div v-if="isLoggedIn && currentUserId && userClientConfig?.token" class="user-binding-banner is-logged-in">
          <CheckCircle :size="16" />
          <span>
            已取得 <strong>{{ currentUserName }} ({{ currentUserId }})</strong> 的个人 MCP Token。
          </span>
        </div>
        <div v-else-if="!isLoggedIn" class="user-binding-banner is-guest">
          <AlertCircle :size="16" />
          <span>请用工号登录领取个人 MCP Token。工具权限在能力详情中查看。</span>
          <MdButton variant="text" @click="openEmployeeLogin">立即登录</MdButton>
        </div>

        <div class="access-tabs">
          <button
            type="button"
            :class="['access-tab-btn', { 'is-active': activeAccessTab === 'dsh' }]"
            @click="activeAccessTab = 'dsh'"
          >
            <Code :size="15" />
            <span>DeepSeek Harness</span>
          </button>
          <button
            type="button"
            :class="['access-tab-btn', { 'is-active': activeAccessTab === 'form' }]"
            @click="activeAccessTab = 'form'"
          >
            <FileSpreadsheet :size="15" />
            <span>连接参数</span>
          </button>
          <button
            type="button"
            :class="['access-tab-btn', { 'is-active': activeAccessTab === 'json' }]"
            @click="activeAccessTab = 'json'"
          >
            <Code :size="15" />
            <span>兼容客户端 JSON</span>
          </button>
          <button
            type="button"
            :class="['access-tab-btn', { 'is-active': activeAccessTab === 'prompt' }]"
            @click="activeAccessTab = 'prompt'"
          >
            <MessageSquarePlus :size="15" />
            <span>自然语言指令 (AI 助手)</span>
          </button>
        </div>

        <div v-if="activeAccessTab === 'dsh'" class="tab-pane">
          <p>下载个人 <code>cordis.patch.yml</code> 并合并到当前 DSH 配置，保持一个 <code>rgone-hub</code> 实例。重启 DSH 后确认工具列表出现 <code>mcp__rgone-hub__</code> 前缀的工具。</p>
          <p>权限或服务开关变更后，重启客户端即可刷新工具列表。</p>
          <RouterLink
            class="patch-action-link"
            :to="{ name: 'home-guide', query: { setup: 'patch' }, hash: '#harness-config' }"
          >
            <MdButton variant="filled">
              <span>前往下载个人补丁</span>
              <ArrowRight :size="14" />
            </MdButton>
          </RouterLink>
        </div>

        <div v-else-if="activeAccessTab === 'form'" class="tab-pane">
          <div class="field-copy-group">
            <div class="field-row">
              <span class="field-title">服务名称 (Server Name)</span>
              <div class="field-box">
                <span class="field-val mono">rgone-hub</span>
                <MdButton
                  variant="text"
                  @click="copyText('rgone-hub', '服务名称')"
                >
                  <Copy :size="14" />
                  <span>复制</span>
                </MdButton>
              </div>
            </div>
            <div class="field-row">
              <span class="field-title">传输协议 (Transport)</span>
              <div class="field-box">
                <span class="field-val mono">Streamable HTTP (MCP)</span>
                <MdButton variant="text" @click="copyText('Streamable HTTP', '传输协议')">
                  <Copy :size="14" />
                  <span>复制</span>
                </MdButton>
              </div>
            </div>
            <div class="field-row">
              <span class="field-title">服务接入地址 (Endpoint URL)</span>
              <div class="field-box highlight-box">
                <span class="field-val mono break-all">{{ currentGatewayUrl }}</span>
                <MdButton
                  variant="tonal"
                  @click="copyText(currentGatewayUrl, '服务接入地址')"
                >
                  <Copy :size="14" />
                  <span>复制地址</span>
                </MdButton>
              </div>
            </div>
            <div v-if="userClientConfig?.token" class="field-row">
              <span class="field-title">个人长效 Token (Authorization Bearer)</span>
              <div class="field-box">
                <span class="field-val">用于客户端的 Authorization 请求头</span>
                <MdButton
                  variant="tonal"
                  class="copy-action-btn"
                  @click="copyText(`Bearer ${userClientConfig.token}`, 'Bearer Token')"
                >
                  <Copy :size="14" />
                  <span>复制 Token</span>
                </MdButton>
              </div>
            </div>
          </div>
        </div>

        <div v-else-if="activeAccessTab === 'json'" class="tab-pane">
          <div class="code-block-header">
            <span>适用于支持 <code>mcpServers</code> 格式的客户端</span>
            <MdButton variant="tonal" @click="copyText(generatedMcpJson, 'JSON 配置')">
              <Copy :size="14" />
              <span>复制 JSON</span>
            </MdButton>
          </div>
          <pre class="code-preview"><code>{{ generatedMcpJson }}</code></pre>
        </div>

        <div v-else class="tab-pane">
          <div class="code-block-header">
            <span>配置指令，Token 在客户端手动填写</span>
            <MdButton
              variant="tonal"
              @click="copyText(generatedNaturalLanguagePrompt, '自然语言指令')"
            >
              <Copy :size="14" />
              <span>复制指令</span>
            </MdButton>
          </div>
          <div class="natural-prompt-box">{{ generatedNaturalLanguagePrompt }}</div>
        </div>

        <div v-if="selectedCapNeedsConfig" class="auth-notice-card">
          <div class="auth-notice-left">
            <ShieldCheck :size="20" />
            <div>
              <div class="auth-notice-title">需要填写专属配置</div>
              <p class="auth-notice-desc">
                该能力包含需个人业务参数的工具，完成专属配置（加密托管）后即可正常调用。
              </p>
            </div>
          </div>
          <MdButton variant="tonal" size="sm" @click="goToConfigFromAccess">
            <span>立即填写</span>
          </MdButton>
        </div>
      </div>

      <template #actions>
        <div class="modal-footer-actions">
          <MdButton variant="text" @click="accessModalVisible = false">关闭</MdButton>
          <MdButton v-if="activeAccessTab !== 'dsh'" variant="filled" @click="handlePrimaryCopy">
            <Copy :size="15" />
            <span>一键复制当前配置</span>
          </MdButton>
        </div>
      </template>
    </AdaptiveModal>

    <!-- 2. 能力完整详情抽屉 -->
    <MdDrawer
      v-model="detailDrawerVisible"
      :title="currentDetail?.name || '能力详情'"
      width="740px"
    >
      <div v-if="loadingDetail" class="detail-loading-box">
        <RefreshCw :size="24" class="is-spinning" />
        <span>正在加载能力详情与工具契约...</span>
      </div>

      <div v-else-if="currentDetail" class="detail-drawer-body">
        <MdCard variant="tonal" class="detail-hero-card">
          <div class="detail-title-row">
            <div class="detail-avatar">
              <component :is="getCategoryIcon(currentDetail.category)" :size="24" />
            </div>
            <div>
              <h2 class="detail-title">{{ currentDetail.name }}</h2>
              <div class="detail-tags-row">
                <span class="category-pill">{{ currentDetail.category }}</span>
                <span class="auth-pill">
                  <Shield :size="12" />
                  <span>{{ currentDetail.auth_label }}</span>
                </span>
                <span class="version-pill">v{{ currentDetail.version }}</span>
              </div>
            </div>
          </div>
          <p class="detail-desc">{{ currentDetail.description || '暂无业务描述' }}</p>

          <div class="detail-stats-grid">
            <div class="detail-stat-box">
              <span class="stat-num">{{ currentDetail.total_calls }}</span>
              <span class="stat-sub">累计调用量</span>
            </div>
            <div class="detail-stat-box">
              <span class="stat-num">{{ currentDetail.recent_calls_7d }}</span>
              <span class="stat-sub">近 7 日调用</span>
            </div>
            <div class="detail-stat-box">
              <span class="stat-num">{{ currentDetail.tools.length }}</span>
              <span class="stat-sub">包含可用工具</span>
            </div>
          </div>
        </MdCard>

        <div class="detail-tabs" role="tablist" aria-label="能力详情视图切换">
          <button
            type="button"
            role="tab"
            :aria-selected="detailActiveTab === 'quickstart'"
            :class="['detail-tab-btn', { 'is-active': detailActiveTab === 'quickstart' }]"
            @click="detailActiveTab = 'quickstart'"
          >
            快速上手
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="detailActiveTab === 'tools'"
            :class="['detail-tab-btn', { 'is-active': detailActiveTab === 'tools' }]"
            @click="detailActiveTab = 'tools'"
          >
            <span>工具与技术细节 ({{ currentDetail.tools.length }})</span>
            <span
              v-if="currentDetailNewToolsCount > 0"
              class="detail-tab-new-badge"
              :title="`发现 ${currentDetailNewToolsCount} 项新功能可申请`"
            >
              <span class="detail-tab-new-dot" aria-hidden="true" />
              <span>+{{ currentDetailNewToolsCount }} 新</span>
            </span>
          </button>
        </div>

        <McpQuickstartGuide
          v-if="detailActiveTab === 'quickstart'"
          :quickstart-markdown="currentDetail.quickstart_markdown"
          :usage-examples="filteredUsageExamples"
          :service-name="currentDetail.name"
        />

        <!-- 工具列表与权限申请勾选 -->
        <div v-else class="tools-section">
          <div class="tools-header">
            <h3 class="section-title">
              <Wrench :size="17" />
              <span>包含业务工具 ({{ currentDetail.tools.length }})</span>
            </h3>
            <div v-if="selectableToolsCount > 0" class="tools-header-actions">
              <MdButton variant="text" @click="toggleSelectAllNonL0">
                {{ allSelectableSelected ? '取消全选' : `全选待开通 (${selectableToolsCount})` }}
              </MdButton>
              <MdButton
                variant="filled"
                :disabled="selectedToolIdsForApply.size === 0"
                @click="openApplyModal"
              >
                申请开通所选 ({{ selectedToolIdsForApply.size }})
              </MdButton>
            </div>
          </div>

          <div class="tools-list">
            <div v-for="tool in currentDetail.tools" :key="getToolKey(tool)" class="tool-item-card">
              <div class="tool-item-main">
                <button
                  v-if="isToolSelectable(tool)"
                  type="button"
                  role="checkbox"
                  :aria-checked="selectedToolIdsForApply.has(getToolKey(tool))"
                  :class="['tool-select-check', { 'is-checked': selectedToolIdsForApply.has(getToolKey(tool)) }]"
                  @click="toggleToolSelection(tool)"
                >
                  <Check v-if="selectedToolIdsForApply.has(getToolKey(tool))" :size="13" />
                </button>
                <div class="tool-item-body">
                  <div class="tool-item-title-row">
                    <span class="tool-biz-title">{{ getToolBusinessTitle(tool) }}</span>
                    <span class="tool-tech-name mono">{{ tool.name }}</span>
                    <span class="risk-badge" :class="`risk-${(tool.risk_level || 'L0').toLowerCase()}`">
                      {{ tool.risk_level || 'L0' }}
                    </span>
                    <span v-if="isToolGranted(tool)" class="granted-badge">
                      {{ isToolL0(tool) ? '公开可用' : '已获授权' }}
                    </span>
                    <span v-if="tool.requires_credentials" class="cred-req-badge">
                      需专属配置
                    </span>
                  </div>
                  <p class="tool-biz-desc">{{ getToolBusinessDesc(tool) }}</p>
                </div>
                <button
                  type="button"
                  class="schema-toggle-btn"
                  @click="toggleToolSchema(getToolKey(tool))"
                >
                  <span>参数</span>
                  <ChevronUp v-if="expandedTools.has(getToolKey(tool))" :size="14" />
                  <ChevronDown v-else :size="14" />
                </button>
              </div>
              <div v-if="expandedTools.has(getToolKey(tool))" class="tool-schema-human">
                <div
                  v-if="extractSchemaFields(tool.input_schema).length > 0"
                  class="schema-field-list"
                >
                  <div
                    v-for="field in extractSchemaFields(tool.input_schema)"
                    :key="field.name"
                    class="schema-field-row"
                  >
                    <div class="schema-field-head">
                      <span class="schema-field-name mono">{{ field.name }}</span>
                      <span :class="['schema-req-badge', field.required ? 'is-req' : 'is-opt']">
                        {{ field.required ? '必填' : '可选' }}
                      </span>
                      <span class="schema-type-pill">{{ field.type }}</span>
                    </div>
                    <p class="schema-field-desc">{{ field.description }}</p>
                    <div
                      v-if="field.enumValues.length > 0 || field.defaultValue !== undefined"
                      class="schema-field-meta"
                    >
                      <div v-if="field.enumValues.length > 0" class="schema-enum-list">
                        <span class="meta-prefix">可选值：</span>
                        <span v-for="opt in field.enumValues" :key="opt" class="schema-enum-chip">
                          {{ opt }}
                        </span>
                      </div>
                      <span v-if="field.defaultValue !== undefined" class="schema-default-tag">
                        默认值：{{ field.defaultValue }}
                      </span>
                    </div>
                  </div>
                </div>
                <div v-else class="schema-no-params">该工具无需入参</div>

                <details class="raw-schema-details">
                  <summary>查看原始 JSON Schema（开发者）</summary>
                  <pre class="tool-schema-pre"><code>{{ JSON.stringify(tool.input_schema || {}, null, 2) }}</code></pre>
                </details>
              </div>
            </div>
          </div>
        </div>

        <div class="drawer-bottom-actions">
          <MdButton variant="filled" @click="openAccessModalFromDetail">
            <Zap :size="15" />
            <span>一键获取此能力接入配置</span>
          </MdButton>
        </div>
      </div>
    </MdDrawer>

    <!-- 3. 提交权限申请弹窗 -->
    <McpApplyModal
      v-model="applyModalVisible"
      :service-id="applyModalServiceId"
      :detail="applyModalDetail"
      :initial-selected-tool-ids="applyModalInitialToolIds"
      :granted-tool-ids="myGrantedToolIds"
      :access-status="applyModalAccessStatus"
      :existing-binding="currentServiceExistingBinding"
      @submitted="handleApplySubmitted"
    />

    <!-- 4. 我的申请记录抽屉 -->
    <MdDrawer v-model="myRequestsDrawerVisible" title="我的功能权限申请记录" width="600px">
      <div v-if="loadingMyRequests" class="detail-loading-box">
        <RefreshCw :size="24" class="is-spinning" />
        <span>正在加载申请记录...</span>
      </div>
      <div v-else-if="!myRequests.length" class="empty-drawer-box">
        <ListChecks :size="44" />
        <p class="empty-title">暂无权限申请记录</p>
        <p class="empty-desc">在能力详情抽屉中勾选非 L0 工具即可提交开通申请</p>
      </div>
      <div v-else class="my-requests-list">
        <MdCard
          v-for="req in myRequests"
          :key="req.id"
          variant="filled"
          class="req-record-card"
        >
          <div class="req-card-header">
            <div class="req-svc-title">
              <strong>{{ req.service_name || req.service_id }}</strong>
              <span class="req-id-tag mono">{{ req.id }}</span>
            </div>
            <span class="req-status-pill" :class="`status-${req.status}`">
              {{
                req.status === 'approved'
                  ? '已通过'
                  : req.status === 'rejected'
                    ? '已驳回'
                    : '待审批'
              }}
            </span>
          </div>

          <div class="req-tools-box">
            <span class="req-tools-label">申请功能:</span>
            <span v-for="tName in req.tool_names" :key="tName" class="req-tool-tag">
              {{ tName }}
            </span>
          </div>

          <p class="req-reason-text"><strong>申请理由:</strong> {{ req.reason || '无说明' }}</p>

          <div v-if="req.comment" class="req-comment-box">
            <span>审批批注 ({{ req.reviewed_by || '管理员' }}):</span>
            <p>{{ req.comment }}</p>
          </div>

          <div class="req-time-row">
            <span>提交: {{ req.created_at ? req.created_at.slice(0, 19).replace('T', ' ') : '-' }}</span>
            <span v-if="req.reviewed_at">
              审批: {{ req.reviewed_at.slice(0, 19).replace('T', ' ') }}
            </span>
          </div>
        </MdCard>
      </div>
    </MdDrawer>

    <!-- 5. 我的 MCP 资产与凭据管理抽屉 -->
    <MdDrawer v-model="myMcpsDrawerVisible" title="我添加的 MCP 能力" width="640px">
      <div v-if="loadingMyMcps" class="detail-loading-box">
        <RefreshCw :size="24" class="is-spinning" />
        <span>正在加载个人 MCP 资产...</span>
      </div>
      <div v-else-if="!myMcpsList.length" class="empty-drawer-box">
        <Layers :size="44" />
        <p class="empty-title">暂未绑定或申请任何受控 MCP 服务</p>
        <p class="empty-desc">在能力详情中申请非 L0 工具或绑定个人凭据后将在此展示</p>
      </div>
      <div v-else class="my-mcps-container">
        <MdCard
          v-for="item in myMcpsList"
          :key="item.service_id"
          variant="outlined"
          class="my-mcp-item-card"
        >
          <div class="my-mcp-header">
            <div class="my-mcp-title">
              <strong>{{ item.service_name }}</strong>
              <span class="req-id-tag mono">{{ item.service_id }}</span>
            </div>
            <div class="my-mcp-header-right">
              <span
                v-if="item.has_new_tools && (item.ungranted_tool_count ?? 0) > 0"
                class="new-tools-pill"
              >
                +{{ item.ungranted_tool_count }} 项新功能可申请
              </span>
              <span class="mcp-status-pill" :class="`tone-${getMyMcpStatusTone(item)}`">
                {{ getMyMcpStatusLabel(item) }}
              </span>
              <MdSwitch
                :model-value="computeEffectiveEnabled(item)"
                :disabled="
                  togglingServiceIds.has(item.service_id) ||
                  getCapabilitySwitchAction(item) !== 'toggle'
                "
                @update:model-value="(val) => handleToggleServiceEnabled(item.service_id, val)"
              />
            </div>
          </div>

          <div class="my-mcp-tools">
            <span class="sub-label">已获批工具:</span>
            <div v-if="item.approved_tools?.length" class="tool-chip-list">
              <span v-for="tool in item.approved_tools" :key="tool" class="tool-chip granted">
                {{ tool }}
              </span>
            </div>
            <span v-else class="sub-empty">暂无获批工具</span>
          </div>

          <div v-if="item.ungranted_tools?.length" class="my-mcp-tools">
            <div class="new-tools-row-head">
              <span class="sub-label">可申请的新功能:</span>
              <button
                type="button"
                class="apply-new-btn"
                @click="openApplyNewToolsFromMyMcp(item)"
              >
                申请新功能
              </button>
            </div>
            <div class="tool-chip-list">
              <span v-for="tool in item.ungranted_tools" :key="tool" class="tool-chip ungranted">
                {{ tool }}
              </span>
            </div>
          </div>

          <div v-if="item.pending_tools?.length" class="my-mcp-tools">
            <span class="sub-label">待审批工具:</span>
            <div class="tool-chip-list">
              <span v-for="tool in item.pending_tools" :key="tool" class="tool-chip pending">
                {{ tool }}
              </span>
            </div>
          </div>

          <div v-if="item.requires_credentials" class="my-mcp-cred-bar">
            <div class="cred-info">
              <Key :size="14" />
              <span>
                <strong>{{ getCredentialDisplayText(item) }}</strong>
                <span v-if="isServiceUnavailable(item)" class="cred-msg danger">
                  （下游不可用{{ item.downstream_error ? `: ${item.downstream_error}` : '' }}）
                </span>
                <span v-else-if="item.credential_status === 'verified'" class="cred-msg success">
                  （已验证）
                </span>
                <span v-else-if="item.credential_status === 'saved'" class="cred-msg primary">
                  （已保存，待调用验证）
                </span>
                <span v-else-if="item.credential_status === 'invalid'" class="cred-msg danger">
                  （配置失效，请更新）
                </span>
                <span v-else-if="item.credential_status === 'unbound'" class="cred-msg danger">
                  （已解绑，调用已阻断）
                </span>
                <span v-else class="cred-msg warning">（未填写专属配置）</span>
              </span>
            </div>
            <div class="cred-actions">
              <MdButton variant="text" @click="openEditBindingDialog(item)">
                {{
                  item.credential_status === 'missing' || item.credential_status === 'unbound'
                    ? '填写配置'
                    : '修改配置'
                }}
              </MdButton>
              <MdButton
                v-if="
                  item.credential_status === 'saved' ||
                  item.credential_status === 'verified' ||
                  item.credential_status === 'invalid'
                "
                variant="text"
                @click="handleUnbindService(item)"
              >
                解绑
              </MdButton>
            </div>
          </div>
          <div v-else-if="isServiceUnavailable(item)" class="my-mcp-cred-bar">
            <span class="cred-msg danger">
              下游不可用{{ item.downstream_error ? `：${item.downstream_error}` : '：服务暂不可达或已停用' }}
            </span>
          </div>
        </MdCard>
      </div>
    </MdDrawer>

    <!-- 6. 改密弹窗 -->
    <AdaptiveModal
      v-model="editBindingModalVisible"
      title="更新个人业务凭据"
      description="更新业务账号密码后，新凭据将立即加密保存，原下游会话立即失效以确保安全。"
      max-width="460px"
    >
      <div v-if="editingMcpItem" class="edit-binding-content">
        <p class="edit-binding-tip">
          正在为服务 <strong>{{ editingMcpItem.service_name }}</strong> 更新业务账号凭据。
        </p>
        <div class="form-item">
          <label class="form-label">业务用户名 / 账号</label>
          <input
            v-model="editBindingForm.username"
            type="text"
            placeholder="请输入业务用户名"
            class="form-input"
          />
        </div>
        <div class="form-item">
          <label class="form-label">新密码</label>
          <input
            v-model="editBindingForm.password"
            type="password"
            placeholder="请输入新密码（留空则不修改密码）"
            class="form-input mono"
          />
        </div>
      </div>
      <template #actions>
        <div class="modal-footer-actions">
          <MdButton variant="text" @click="editBindingModalVisible = false">取消</MdButton>
          <MdButton
            variant="filled"
            :disabled="submittingEditBinding || !editBindingForm.username.trim()"
            @click="submitEditBinding"
          >
            {{ submittingEditBinding ? '正在保存...' : '确认保存' }}
          </MdButton>
        </div>
      </template>
    </AdaptiveModal>

    <!-- 7. 接入指引弹窗 -->
    <AdaptiveModal v-model="guideModalVisible" title="MCP 能力接入指引" max-width="660px">
      <div class="guide-modal-body">
        <div class="guide-step-card">
          <div class="guide-step-title">
            <span class="guide-step-badge">1</span>
            <strong>先检查现有配置</strong>
          </div>
          <p class="guide-step-desc">
            打开 DSH「设置 → 打开配置文件」，查看 <code>cordis.patch.yml</code> 中是否已有
            <code>mcp-rgone-hub</code>（<code>- insert:</code> 块）。若已配置，可直接跳过下方步骤。
          </p>
        </div>

        <div class="guide-step-card">
          <div class="guide-step-title">
            <span class="guide-step-badge">2</span>
            <strong>若缺失，任选以下一种方式接入</strong>
          </div>

          <div class="guide-option-box">
            <div class="guide-option-head">
              <div>
                <strong>方式 A（推荐）：前往「快速上手」下载最新完整补丁</strong>
                <p class="guide-step-desc">登录后下载最新 <code>cordis.patch.yml</code> 覆盖原文件即可。</p>
              </div>
              <MdButton variant="tonal" @click="goToHomePatch">
                <span>前往快速上手</span>
                <ArrowRight :size="14" />
              </MdButton>
            </div>
          </div>

          <div class="guide-option-box">
            <div class="guide-option-head">
              <div>
                <strong>方式 B：保留现有配置，增量追加个人 MCP 配置块</strong>
                <p class="guide-step-desc">
                  复制下方含个人专属 Token 的配置块，粘贴到 <code>cordis.patch.yml</code> 末尾并保存。
                </p>
              </div>
              <MdButton
                v-if="isLoggedIn && mcpPatchSnippet"
                variant="filled"
                @click="copyText(mcpPatchSnippet, 'MCP 配置块')"
              >
                <Copy :size="14" />
                <span>一键复制 MCP 配置块</span>
              </MdButton>
              <MdButton
                v-else-if="!isLoggedIn"
                variant="filled"
                @click="openEmployeeLogin"
              >
                <Key :size="14" />
                <span>工号登录以生成个人配置块</span>
              </MdButton>
            </div>
            <pre v-if="isLoggedIn && mcpPatchSnippet" class="guide-code-pre"><code>{{ mcpPatchSnippet }}</code></pre>
            <div v-else-if="isLoggedIn" class="guide-token-hint">
              {{ engineUnavailable ? '能力引擎暂不可用，请稍后重试' : '正在读取个人 MCP 凭证，或请稍后重试…' }}
            </div>
          </div>
        </div>

        <div class="guide-footer-tip">
          <Info :size="15" />
          <span>配置完成后重启 DSH 即可在对话中调用已开通的 MCP 工具，后续可在工作台或能力中心按需启停。</span>
        </div>
      </div>
      <template #actions>
        <div class="modal-footer-actions">
          <MdButton variant="filled" @click="guideModalVisible = false">我知道了</MdButton>
        </div>
      </template>
    </AdaptiveModal>
  </div>
</template>

<style scoped>
.capabilities-page {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.portal-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

.toolbar-search {
  position: relative;
  flex: 1;
  min-width: 260px;
  max-width: 440px;
  display: flex;
  align-items: center;
}

.search-icon {
  position: absolute;
  left: 14px;
  color: var(--md-sys-color-on-surface-variant);
  pointer-events: none;
}

.search-input {
  width: 100%;
  height: 40px;
  padding: 0 36px 0 40px;
  border-radius: var(--md-sys-shape-corner-full);
  border: 1px solid var(--md-sys-color-outline-variant);
  background-color: var(--md-sys-color-surface-container-low);
  color: var(--md-sys-color-on-surface);
  font-size: 14px;
  outline: none;
  transition: border-color 0.2s, background-color 0.2s;
}

.search-input:focus {
  border-color: var(--md-sys-color-primary);
  background-color: var(--md-sys-color-surface-container-lowest);
}

.search-clear-btn {
  position: absolute;
  right: 10px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: var(--md-sys-shape-corner-full);
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
}

.toolbar-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.count-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  min-width: 18px;
  height: 18px;
  margin-inline-start: 8px;
  padding: 0 5px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-primary);
  color: var(--md-sys-color-on-primary);
  font-size: 11px;
  font-weight: 700;
  line-height: 1;
}

.engine-down-card {
  margin-top: 8px;
}

.engine-down-content {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
}

.engine-down-icon {
  width: 52px;
  height: 52px;
  border-radius: var(--md-sys-shape-corner-medium);
  display: flex;
  align-items: center;
  justify-content: center;
  background-color: var(--sys-status-danger-bg);
  color: var(--sys-status-danger-text);
  flex-shrink: 0;
}

.engine-down-text {
  flex: 1;
  min-width: 220px;
}

.engine-down-text h2 {
  font-size: 16px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
  margin: 0 0 4px;
}

.engine-down-text p {
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
  margin: 0;
}

.capabilities-compact-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px 20px;
  padding: 14px 20px;
  border-radius: var(--md-sys-shape-corner-large);
  background-color: var(--md-sys-color-surface-container-low);
  border: 1px solid var(--md-sys-color-outline-variant);
}

.compact-header-main {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 6px 14px;
}

.compact-header-title {
  margin: 0;
  font-size: 20px;
  font-weight: 700;
  color: var(--md-sys-color-on-surface);
}

.compact-header-desc {
  margin: 0;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.compact-header-stats {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.compact-stat-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface-variant);
  font-size: 12px;
}

.compact-stat-pill strong {
  color: var(--md-sys-color-on-surface);
  font-weight: 600;
}

.patch-action-link {
  display: inline-flex;
  text-decoration: none;
  margin-top: 8px;
}

.portal-hero-card {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.hero-header {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.hero-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  width: fit-content;
  padding: 4px 12px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-surface-container-lowest);
  color: var(--md-sys-color-primary);
  font-size: 12px;
  font-weight: 600;
}

.hero-title {
  margin: 0;
  font-size: 24px;
  font-weight: 700;
  color: var(--md-sys-color-on-surface);
  letter-spacing: -0.02em;
}

.hero-desc {
  margin: 0;
  font-size: 14px;
  color: var(--md-sys-color-on-surface-variant);
  max-width: 780px;
}

.stats-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}

@media (max-width: 960px) {
  .stats-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

.stat-inner {
  display: flex;
  align-items: center;
  gap: 12px;
}

.stat-icon-wrapper {
  width: 42px;
  height: 42px;
  border-radius: var(--md-sys-shape-corner-medium);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.tone-primary {
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
}

.tone-secondary {
  background-color: var(--md-sys-color-secondary-container);
  color: var(--md-sys-color-on-secondary-container);
}

.tone-success {
  background-color: var(--sys-status-success-bg);
  color: var(--sys-status-success-text);
}

.stat-content {
  display: flex;
  flex-direction: column;
}

.stat-value {
  font-size: 22px;
  font-weight: 700;
  color: var(--md-sys-color-on-surface);
  line-height: 1.2;
}

.stat-label {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.trend-stat-card {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 8px;
}

.trend-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.trend-total {
  font-size: 11px;
  font-weight: 600;
  color: var(--md-sys-color-primary);
}

.mini-trend-bar-chart {
  display: flex;
  align-items: flex-end;
  gap: 6px;
  height: 42px;
}

.mini-bar-col {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  height: 100%;
}

.mini-bar-track {
  flex: 1;
  width: 100%;
  display: flex;
  align-items: flex-end;
  justify-content: center;
}

.mini-bar-fill {
  width: 100%;
  max-width: 10px;
  border-radius: 3px 3px 0 0;
  background-color: var(--md-sys-color-primary);
  opacity: 0.85;
}

.mini-bar-day {
  font-size: 10px;
  color: var(--md-sys-color-on-surface-variant);
}

.onechat-sync-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px 16px;
  padding: 10px 14px;
  margin-bottom: 12px;
  border-radius: 12px;
  background-color: var(--md-sys-color-surface-container-low);
  border: 1px solid var(--md-sys-color-outline-variant);
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.onechat-sync-text {
  display: flex;
  align-items: center;
  gap: 8px;
  line-height: 1.5;
}

.onechat-sync-icon {
  color: var(--md-sys-color-primary);
  flex-shrink: 0;
}

.onechat-sync-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 12px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: color-mix(in srgb, var(--md-sys-color-primary) 12%, var(--md-sys-color-primary-container));
  color: var(--md-sys-color-primary);
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
}

.onechat-sync-btn:hover {
  background-color: color-mix(in srgb, var(--md-sys-color-primary) 20%, var(--md-sys-color-primary-container));
}

.discovery-filter-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.category-tabs {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.category-tab-btn,
.sort-opt-btn {
  padding: 6px 14px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 13px;
  font-weight: 500;
  color: var(--md-sys-color-on-surface-variant);
  background-color: var(--md-sys-color-surface-container-low);
  cursor: pointer;
  transition: background-color 0.2s, color 0.2s;
}

.category-tab-btn.is-active,
.sort-opt-btn.is-active {
  background-color: var(--md-sys-color-primary);
  color: var(--md-sys-color-on-primary);
  font-weight: 600;
}

.sort-selector {
  display: flex;
  align-items: center;
  gap: 8px;
}

.sort-label {
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.sort-options {
  display: flex;
  gap: 6px;
}

.cards-skeleton-grid,
.capabilities-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}

@media (max-width: 1120px) {
  .cards-skeleton-grid,
  .capabilities-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 720px) {
  .cards-skeleton-grid,
  .capabilities-grid {
    grid-template-columns: 1fr;
  }
}

.skeleton-card {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.skeleton-line {
  height: 14px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-surface-container-high);
}

.skeleton-line.short {
  width: 45%;
}

.skeleton-line.medium {
  width: 70%;
}

.skeleton-line.long {
  width: 100%;
}

.empty-portal-state .empty-inner {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 10px;
  padding: 24px 0;
  color: var(--md-sys-color-on-surface-variant);
}

.empty-portal-state h3 {
  margin: 0;
  color: var(--md-sys-color-on-surface);
  font-size: 16px;
}

.empty-portal-state p {
  margin: 0;
  font-size: 13px;
}

.cap-card :deep(.m3-card__content) {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 12px;
}

.cap-card__header {
  display: flex;
  align-items: flex-start;
  gap: 12px;
}

.cap-card__avatar,
.detail-avatar {
  width: 44px;
  height: 44px;
  border-radius: var(--md-sys-shape-corner-medium);
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.cap-card__title-area {
  flex: 1;
  min-width: 0;
}

.cap-card__name-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.cap-name {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.status-indicator {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  flex-shrink: 0;
}

.status-indicator.is-active {
  background-color: var(--sys-status-success-text);
}

.status-indicator.is-degraded {
  background-color: var(--sys-status-warning-text);
}

.cap-card__tags,
.detail-tags-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 6px;
}

.category-pill,
.auth-pill,
.version-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 11px;
  font-weight: 500;
}

.category-pill {
  background-color: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface-variant);
}

.auth-pill {
  background-color: var(--md-sys-color-secondary-container);
  color: var(--md-sys-color-on-secondary-container);
}

.version-pill {
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface-variant);
}

.cap-card__desc {
  margin: 0;
  font-size: 13px;
  line-height: 1.55;
  color: var(--md-sys-color-on-surface-variant);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  min-height: 40px;
}

.cap-card__metrics {
  display: flex;
  align-items: center;
  gap: 6px 16px;
  flex-wrap: wrap;
  padding-top: 10px;
  border-top: 1px solid var(--md-sys-color-outline-variant);
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.metric-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.cap-card__footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: auto;
}

.access-status-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  line-height: 1.4;
}

.access-status-pill.tone-warning {
  background-color: #fef3c7;
  color: #92400e;
}

.access-status-pill.tone-primary {
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
}

.access-status-pill.tone-danger {
  background-color: var(--md-sys-color-error-container);
  color: var(--md-sys-color-on-error-container);
}

.access-status-pill.tone-success {
  background-color: #dcfce7;
  color: #166534;
}

.access-panel,
.apply-modal-body,
.edit-binding-content,
.access-panel,
.apply-modal-body,
.edit-binding-content {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.guide-modal-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.guide-step-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 14px;
  border-radius: var(--md-sys-shape-corner-medium);
  background-color: var(--md-sys-color-surface-container-low);
  border: 1px solid var(--md-sys-color-outline-variant);
}

.guide-step-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  color: var(--md-sys-color-on-surface);
}

.guide-step-badge {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background-color: var(--md-sys-color-primary);
  color: var(--md-sys-color-on-primary);
  font-size: 12px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.guide-step-desc {
  margin: 0;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
  line-height: 1.5;
}

.guide-option-box {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-surface-container-lowest);
  border: 1px solid var(--md-sys-color-outline-variant);
}

.guide-option-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.guide-option-head strong {
  display: block;
  font-size: 13px;
  color: var(--md-sys-color-on-surface);
  margin-bottom: 4px;
}

.guide-code-pre {
  margin: 0;
  padding: 10px 12px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-surface-container-low);
  color: var(--md-sys-color-on-surface);
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12px;
  line-height: 1.5;
  overflow-x: auto;
  white-space: pre;
}

.guide-token-hint {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.guide-footer-tip {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-surface-variant);
  font-size: 12px;
  line-height: 1.45;
}

.aggregation-banner,
.user-binding-banner,
.auth-notice-card,
.credential-tip,
.credential-bound-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  border-radius: var(--md-sys-shape-corner-medium);
  font-size: 13px;
}

.aggregation-banner {
  background-color: var(--md-sys-color-surface-container-low);
  color: var(--md-sys-color-on-surface-variant);
}

.banner-title {
  margin: 0 0 2px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.banner-text {
  margin: 0;
  line-height: 1.45;
}

.user-binding-banner.is-logged-in {
  background-color: var(--sys-status-success-bg);
  color: var(--sys-status-success-text);
}

.user-binding-banner.is-guest {
  background-color: var(--sys-status-warning-bg);
  color: var(--sys-status-warning-text);
  justify-content: space-between;
}

.access-tabs {
  display: flex;
  gap: 8px;
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
  padding-bottom: 10px;
}

.access-tab-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 14px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 13px;
  font-weight: 500;
  color: var(--md-sys-color-on-surface-variant);
  background-color: var(--md-sys-color-surface-container-low);
  cursor: pointer;
}

.access-tab-btn.is-active {
  background-color: var(--md-sys-color-primary);
  color: var(--md-sys-color-on-primary);
}

.field-copy-group {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.field-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.field-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface-variant);
}

.field-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 12px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-surface-container-low);
  border: 1px solid var(--md-sys-color-outline-variant);
}

.field-box.highlight-box {
  border-color: var(--md-sys-color-primary);
}

.field-val {
  font-size: 13px;
  color: var(--md-sys-color-on-surface);
}

.break-all {
  word-break: break-all;
}

.code-block-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface-variant);
}

.code-preview,
.natural-prompt-box,
.tool-schema-pre {
  margin: 0;
  padding: 12px 14px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface);
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12px;
  line-height: 1.55;
  overflow-x: auto;
  white-space: pre-wrap;
}

.auth-notice-card {
  justify-content: space-between;
  background-color: var(--md-sys-color-surface-container-low);
}

.auth-notice-left {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.auth-notice-title {
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
  margin-bottom: 2px;
}

.auth-notice-desc {
  margin: 0;
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.modal-footer-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}

.detail-loading-box,
.empty-drawer-box {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 48px 20px;
  text-align: center;
  color: var(--md-sys-color-on-surface-variant);
}

.empty-title {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.empty-desc {
  margin: 0;
  font-size: 13px;
}

.is-spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

.detail-drawer-body {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.detail-tabs {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-surface-container-low);
  border: 1px solid var(--md-sys-color-outline-variant);
  align-self: flex-start;
}

.detail-tab-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  appearance: none;
  border: none;
  background: transparent;
  padding: 6px 14px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 13px;
  font-weight: 500;
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.detail-tab-new-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 1px 7px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: #FEE2E2;
  color: #DC2626;
  border: 1px solid #FCA5A5;
  font-size: 11px;
  font-weight: 600;
  line-height: 1.35;
}

.detail-tab-new-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background-color: #EF4444;
  flex-shrink: 0;
}

.detail-tab-btn.is-active {
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
  font-weight: 600;
}

.detail-title-row {
  display: flex;
  align-items: center;
  gap: 12px;
}

.detail-title {
  margin: 0;
  font-size: 18px;
  font-weight: 700;
  color: var(--md-sys-color-on-surface);
}

.detail-desc {
  margin: 12px 0;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
  line-height: 1.5;
}

.detail-stats-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
}

.detail-stat-box {
  padding: 10px 12px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-surface-container-lowest);
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.stat-num {
  font-size: 18px;
  font-weight: 700;
  color: var(--md-sys-color-on-surface);
}

.stat-sub {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.section-title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 0 10px;
  font-size: 15px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.three-steps {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
}

.three-steps.single-col {
  grid-template-columns: 1fr;
}

.step-card {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 12px;
  border-radius: var(--md-sys-shape-corner-medium);
  background-color: var(--md-sys-color-surface-container-low);
}

.step-num {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background-color: var(--md-sys-color-primary);
  color: var(--md-sys-color-on-primary);
  font-size: 12px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.step-body {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.step-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.step-text {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
  line-height: 1.45;
}

.examples-list,
.tools-list,
.my-requests-list,
.my-mcps-container {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.example-pill-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 12px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-surface-container-low);
  font-size: 13px;
  color: var(--md-sys-color-on-surface);
}

.tools-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.tools-header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.tool-item-card {
  padding: 12px;
  border-radius: var(--md-sys-shape-corner-medium);
  background-color: var(--md-sys-color-surface-container-low);
  border: 1px solid var(--md-sys-color-outline-variant);
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.tool-item-main {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.tool-select-check {
  margin-top: 2px;
  width: 18px;
  height: 18px;
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  border-radius: var(--md-sys-shape-corner-extra-small);
  border: 1.5px solid var(--md-sys-color-outline);
  background: var(--md-sys-color-surface);
  color: var(--md-sys-color-on-primary);
  cursor: pointer;
  transition: background-color 0.15s ease, border-color 0.15s ease;
}

.tool-select-check:hover {
  border-color: var(--md-sys-color-primary);
}

.tool-select-check.is-checked {
  background: var(--md-sys-color-primary);
  border-color: var(--md-sys-color-primary);
}

.tool-item-body {
  flex: 1;
  min-width: 0;
}

.tool-item-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.tool-biz-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.tool-tech-name {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.risk-badge,
.granted-badge,
.mcp-status-pill,
.req-status-pill {
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 11px;
  font-weight: 600;
}

.risk-l0,
.granted-badge,
.tone-success,
.req-status-pill.status-approved,
.tool-chip.granted {
  background-color: var(--sys-status-success-bg);
  color: var(--sys-status-success-text);
}

.risk-l1,
.tone-primary {
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
}

.risk-l2,
.tone-warning,
.req-status-pill.status-pending,
.tool-chip.pending {
  background-color: var(--sys-status-warning-bg);
  color: var(--sys-status-warning-text);
}

.new-tools-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: #FEF3C7;
  color: #B45309;
  border: 1px solid #F59E0B;
  font-size: 11px;
  font-weight: 600;
}

.new-tools-pill--clickable {
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.new-tools-pill--clickable:hover {
  background-color: #FDE68A;
}

.my-mcp-item-card {
  background-color: var(--md-sys-color-surface-container-lowest);
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04);
}

.new-tools-row-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.tool-chip.ungranted {
  background-color: #FFFBEB;
  color: #B45309;
  border: 1px dashed #F59E0B;
}

.apply-new-btn {
  padding: 2px 10px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: #FEF3C7;
  color: #B45309;
  border: 1px solid #F59E0B;
  font-size: 11.5px;
  font-weight: 600;
  cursor: pointer;
}

.apply-new-btn:hover {
  background-color: #FDE68A;
}

.risk-l3,
.tone-danger,
.req-status-pill.status-rejected {
  background-color: var(--sys-status-danger-bg);
  color: var(--sys-status-danger-text);
}

.tone-neutral {
  background-color: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface-variant);
}

.tool-biz-desc {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
  line-height: 1.45;
}

.schema-toggle-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 8px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface-variant);
  font-size: 12px;
  cursor: pointer;
}

.cap-card__name-group {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  flex: 1;
}

.copy-action-btn {
  flex-shrink: 0;
  white-space: nowrap;
}

.cred-req-badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 7px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 11px;
  font-weight: 500;
  background-color: var(--md-sys-color-secondary-container);
  color: var(--md-sys-color-on-secondary-container);
}

.tool-schema-human {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-top: 8px;
  border-top: 1px dashed var(--md-sys-color-outline-variant);
}

.schema-field-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.schema-field-row {
  padding: 8px 10px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-surface-container);
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.schema-field-head {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.schema-field-name {
  font-size: 12px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.schema-req-badge {
  padding: 1px 6px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 10px;
  font-weight: 600;
}

.schema-req-badge.is-req {
  background-color: var(--sys-status-danger-bg);
  color: var(--sys-status-danger-text);
}

.schema-req-badge.is-opt {
  background-color: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface-variant);
}

.schema-type-pill {
  font-size: 11px;
  color: var(--md-sys-color-on-surface-variant);
}

.schema-field-desc {
  margin: 0;
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
  line-height: 1.45;
}

.schema-field-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  font-size: 11px;
  color: var(--md-sys-color-on-surface-variant);
}

.schema-enum-list {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}

.schema-enum-chip {
  padding: 1px 7px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-surface-container-lowest);
  border: 1px solid var(--md-sys-color-outline-variant);
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 11px;
  color: var(--md-sys-color-on-surface);
}

.schema-default-tag {
  font-size: 11px;
  color: var(--md-sys-color-on-surface-variant);
}

.schema-no-params {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
  padding: 4px 2px;
}

.raw-schema-details summary {
  cursor: pointer;
  font-size: 11px;
  color: var(--md-sys-color-on-surface-variant);
  user-select: none;
  margin-bottom: 6px;
}

.credential-section-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.drawer-bottom-actions {
  display: flex;
  justify-content: flex-end;
}

.selected-tools-summary {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.summary-label,
.form-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.required-mark {
  color: var(--md-sys-color-error);
}

.selected-tools-tags,
.tool-chip-list,
.req-tools-box {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.selected-tool-chip,
.req-tool-tag,
.tool-chip {
  padding: 3px 10px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 12px;
  background-color: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface);
}

.credential-section {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.credential-tip {
  background-color: var(--md-sys-color-surface-container-low);
  color: var(--md-sys-color-on-surface-variant);
}

.credential-bound-card {
  background-color: var(--sys-status-success-bg);
  color: var(--sys-status-success-text);
  justify-content: space-between;
}

.credential-inputs-grid {
  display: grid;
  gap: 10px;
}

.form-item,
.credential-input-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.form-input,
.form-textarea {
  width: 100%;
  padding: 9px 12px;
  border-radius: var(--md-sys-shape-corner-small);
  border: 1px solid var(--md-sys-color-outline-variant);
  background-color: var(--md-sys-color-surface-container-lowest);
  color: var(--md-sys-color-on-surface);
  font-size: 13px;
  outline: none;
  box-sizing: border-box;
}

.form-input:focus,
.form-textarea:focus {
  border-color: var(--md-sys-color-primary);
}

.req-card-header,
.my-mcp-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.req-svc-title,
.my-mcp-title {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.req-id-tag {
  font-size: 11px;
  padding: 2px 6px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-surface-container-lowest);
  color: var(--md-sys-color-on-surface-variant);
}

.req-tools-label,
.sub-label,
.sub-empty {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.req-reason-text {
  margin: 8px 0 0;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.req-comment-box {
  margin-top: 8px;
  padding: 8px 10px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-surface-container-lowest);
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.req-comment-box p {
  margin: 4px 0 0;
}

.req-time-row {
  display: flex;
  gap: 14px;
  margin-top: 8px;
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.my-mcp-tools {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 10px;
}

.my-mcp-cred-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px dashed var(--md-sys-color-outline-variant);
  font-size: 12px;
}

.cred-info {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--md-sys-color-on-surface-variant);
}

.cred-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}

.cred-msg.success {
  color: var(--sys-status-success-text);
}

.cred-msg.primary {
  color: var(--md-sys-color-primary);
}

.cred-msg.warning {
  color: var(--sys-status-warning-text);
}

.cred-msg.danger {
  color: var(--sys-status-danger-text);
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}

.cap-switch-inline {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
}

.assembly-label {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.compact-switch-box {
  display: inline-flex;
  align-items: center;
  width: 38px;
  height: 24px;
  justify-content: flex-end;
}

.compact-switch-box :deep(.m3-switch) {
  transform: scale(0.74);
  transform-origin: right center;
}

.my-mcp-header-right {
  display: flex;
  align-items: center;
  gap: 10px;
}
</style>
