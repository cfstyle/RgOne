<script setup lang="ts">
import { computed, onScopeDispose, ref, watch } from 'vue'
import { BookOpen, Compass, Plug } from 'lucide-vue-next'
import { useRouter } from 'vue-router'
import {
  getMcpErrorMessage,
  getPortalCapabilities,
  getPortalCapabilityDetail,
  getPortalMyGrants,
  getPortalMyMcps,
  togglePortalServiceEnabled,
  updatePortalServiceBinding,
} from '@/api/mcp'
import { AdaptiveModal, MdButton, MdInput, MdSwitch } from '@/components/m3'
import McpApplyModal from '@/components/mcp/McpApplyModal.vue'
import McpQuickstartGuide from '@/components/mcp/McpQuickstartGuide.vue'
import { useToast } from '@/composables/useToast'
import { useAuthStore } from '@/stores/auth'
import type { CredentialFieldSchema, PortalCapabilityCard, PortalCapabilityDetail, UserMcpDetail } from '@/types/mcp'
import {
  computeEffectiveEnabled,
  getCapabilityAccessBadge,
  getCapabilitySwitchAction,
  isServiceUnavailable,
} from '@/views/portal/mcpStatus'

interface WorkbenchMcpItem extends UserMcpDetail {
  description?: string
}

type FilterMode = 'all' | 'enabled' | 'pending_apply'

const props = defineProps<{ embed?: boolean }>()
const router = useRouter()
const auth = useAuthStore()
const toast = useToast()

const services = ref<WorkbenchMcpItem[]>([])
const grantedToolIds = ref<Set<string>>(new Set())
const filterMode = ref<FilterMode>('all')
const loading = ref(false)
const unavailable = ref(false)
const pending = ref(false)
const actionError = ref('')

// 凭据配置弹窗
const editing = ref<WorkbenchMcpItem>()
const fields = ref<CredentialFieldSchema[]>([])
const instructions = ref('')
const form = ref<Record<string, string>>({})

// 原地权限申请弹窗
const applyModalVisible = ref(false)
const applyServiceId = ref('')
const applyAccessStatus = ref('')
const applyExistingBinding = ref<UserMcpDetail | null>(null)
const applyInitialToolIds = ref<string[]>([])

// 快速上手用法弹窗
const guideModalVisible = ref(false)
const guideLoading = ref(false)
const guideError = ref('')
const guideServiceName = ref('')
const guideDetail = ref<PortalCapabilityDetail | null>(null)

let session = new AbortController()
let lastGrantFingerprint: string | null = null

const accountFields: CredentialFieldSchema[] = [
  { field_name: 'username', label: '业务用户名', field_type: 'text', secret: false, required: true },
  { field_name: 'password', label: '业务密码', field_type: 'password', secret: true, required: true },
]

const configured = (item: WorkbenchMcpItem) => ['saved', 'verified', 'active'].includes(item.credential_status)
const configAction = (item: WorkbenchMcpItem) => configured(item) ? '修改配置' : '填写配置'

function isServiceRunning(item: WorkbenchMcpItem): boolean {
  return computeEffectiveEnabled(item) && !isServiceUnavailable(item)
}

function statusPill(item: WorkbenchMcpItem): { label: string; tone: 'success' | 'warning' | 'neutral' | 'primary' | 'danger' } {
  const badge = getCapabilityAccessBadge(item)
  if (badge && getCapabilitySwitchAction(item) !== 'toggle') {
    return badge
  }
  if (!item.requires_credentials) {
    return badge ?? { label: '无需配置', tone: 'neutral' }
  }
  if (configured(item)) return { label: '已配置', tone: 'success' }
  return { label: '待填写', tone: 'warning' }
}

function credentialSummaryText(item: WorkbenchMcpItem): string {
  const summary = item.credential_summary
  if (!item.requires_credentials || getCapabilitySwitchAction(item) !== 'toggle') return ''
  if (summary?.display_label && summary?.display_value) return `${summary.display_label}：${summary.display_value}`
  if (summary?.username) return `账号：${summary.username}`
  return ''
}

function mergeCapabilitiesAndMyMcps(
  caps: PortalCapabilityCard[],
  myMcps: UserMcpDetail[]
): WorkbenchMcpItem[] {
  const myMap = new Map<string, UserMcpDetail>()
  for (const item of myMcps) {
    if (item?.service_id) myMap.set(item.service_id, item)
  }

  const merged: WorkbenchMcpItem[] = []
  const seen = new Set<string>()

  for (const cap of caps) {
    seen.add(cap.id)
    const my = myMap.get(cap.id)
    const mergedUngrantedTools =
      (my?.ungranted_tools?.length ? my.ungranted_tools : cap.ungranted_tools) ?? []
    const mergedUngrantedToolIds =
      (my?.ungranted_tool_ids?.length ? my.ungranted_tool_ids : cap.ungranted_tool_ids) ?? []
    const mergedUngrantedCount = Math.max(
      my?.ungranted_tool_count ?? 0,
      cap.ungranted_tool_count ?? 0,
      mergedUngrantedToolIds.length
    )
    const mergedHasNewTools =
      Boolean(my?.has_new_tools || cap.has_new_tools) && mergedUngrantedCount > 0

    merged.push({
      service_id: cap.id,
      service_name: my?.service_name || cap.name,
      category: my?.category || cap.category,
      description: cap.description,
      endpoint_url: my?.endpoint_url || '',
      requires_credentials: my ? my.requires_credentials : Boolean(cap.credential_schema?.enabled),
      credential_status: my?.credential_status || 'not_required',
      service_status: my?.service_status ?? cap.status,
      downstream_status: my?.downstream_status,
      downstream_error: my?.downstream_error,
      credential_summary: my?.credential_summary ?? {},
      credential_version: my?.credential_version ?? 0,
      approved_tools: my?.approved_tools ?? [],
      pending_tools: my?.pending_tools ?? [],
      ungranted_tools: mergedUngrantedTools,
      ungranted_tool_ids: mergedUngrantedToolIds,
      ungranted_tool_count: mergedUngrantedCount,
      has_new_tools: mergedHasNewTools,
      risk_level: cap.risk_level ?? my?.risk_level,
      access_status: cap.access_status ?? my?.access_status,
      user_enabled: my?.user_enabled ?? cap.user_enabled,
      effective_enabled: my?.effective_enabled ?? cap.effective_enabled,
    })
  }

  for (const my of myMcps) {
    if (!seen.has(my.service_id)) {
      merged.push({ ...my })
    }
  }

  return merged.sort((a, b) => {
    const ea = computeEffectiveEnabled(a) ? 1 : 0
    const eb = computeEffectiveEnabled(b) ? 1 : 0
    if (ea !== eb) return eb - ea
    return a.service_name.localeCompare(b.service_name, 'zh-CN')
  })
}

const filteredServices = computed(() => {
  if (filterMode.value === 'enabled') {
    return services.value.filter(item => computeEffectiveEnabled(item))
  }
  if (filterMode.value === 'pending_apply') {
    return services.value.filter(item => getCapabilitySwitchAction(item) !== 'toggle')
  }
  return services.value
})

const filterCounts = computed(() => ({
  all: services.value.length,
  enabled: services.value.filter(item => computeEffectiveEnabled(item)).length,
  pending_apply: services.value.filter(item => getCapabilitySwitchAction(item) !== 'toggle').length,
}))

async function load(signal = session.signal) {
  loading.value = true
  unavailable.value = false
  try {
    const userId = auth.empNo || ''
    const [caps, myMcps, grants] = await Promise.all([
      getPortalCapabilities({}, signal, true),
      getPortalMyMcps(false, signal, true).catch(() => [] as UserMcpDetail[]),
      userId ? getPortalMyGrants(userId, signal).catch(() => null) : Promise.resolve(null),
    ])
    if (!Array.isArray(caps)) {
      throw new Error('MCP 服务数据格式异常')
    }
    if (!signal.aborted) {
      services.value = mergeCapabilitiesAndMyMcps(caps, Array.isArray(myMcps) ? myMcps : [])
      grantedToolIds.value = new Set(grants?.granted_tool_ids || [])
      if (grants !== null && Array.isArray(grants.granted_tool_ids)) {
        const nextFingerprint = [...new Set(grants.granted_tool_ids)].sort().join('|')
        const changed = lastGrantFingerprint !== null && lastGrantFingerprint !== nextFingerprint
        lastGrantFingerprint = nextFingerprint
        if (changed && props.embed) {
          notifyHostMcpToolsChanged()
        }
      }
    }
  } catch {
    if (!signal.aborted) unavailable.value = true
  } finally {
    if (!signal.aborted) loading.value = false
  }
}

watch(() => auth.empToken, token => {
  session.abort()
  session = new AbortController()
  lastGrantFingerprint = null
  services.value = []
  grantedToolIds.value = new Set()
  loading.value = false
  unavailable.value = false
  pending.value = false
  closeBinding()
  applyModalVisible.value = false
  if (token) void load()
}, { immediate: true })

function notifyHostMcpToolsChanged(serviceId = '', enabled?: boolean) {
  if (!props.embed || typeof window === 'undefined' || !window.parent || window.parent === window) {
    return false
  }
  window.parent.postMessage(
    {
      type: 'RGONE_MCP_TOOLS_CHANGED',
      serverName: 'rgone-hub',
      ...(serviceId ? { serviceId } : {}),
      ...(typeof enabled === 'boolean' ? { enabled } : {}),
    },
    '*'
  )
  return true
}

function handleHostSyncMessage(event: MessageEvent) {
  if (!props.embed || event.source !== window.parent) return
  const msg = event.data
  if (!msg || msg.type !== 'RGONE_MCP_TOOLS_SYNCED') return
  if (msg.ok) {
    toast.success('DSH 工具列表已自动刷新，下一轮对话直接生效')
  } else if (msg.reason === 'manager_unavailable') {
    toast.info('当前客户端未启用 mcp-manager 托管，请更新补丁或重启 DSH 生效')
  } else {
    toast.info('自动同步 DSH 工具列表失败，请稍后重试或重启客户端')
  }
}

if (typeof window !== 'undefined') {
  window.addEventListener('message', handleHostSyncMessage)
}

onScopeDispose(() => {
  if (typeof window !== 'undefined') {
    window.removeEventListener('message', handleHostSyncMessage)
  }
  session.abort()
})

defineExpose({
  refresh: () => (auth.empToken ? load(session.signal) : Promise.resolve()),
})

function closeBinding() {
  editing.value = undefined
  fields.value = []
  form.value = {}
  instructions.value = ''
  actionError.value = ''
}

async function discover() {
  try {
    if (props.embed) {
      window.open(`${window.location.origin}/capabilities`, '_blank', 'noopener,noreferrer')
      return
    }
    await router.push('/capabilities')
  } catch {
    actionError.value = '无法打开能力中心，请重试'
  }
}

function openApply(item: WorkbenchMcpItem) {
  if (getCapabilitySwitchAction(item) === 'locked_pending') {
    toast.info('该能力权限申请正在审批中，请耐心等待')
    return
  }
  applyServiceId.value = item.service_id
  applyAccessStatus.value = item.access_status || ''
  applyExistingBinding.value = configured(item) ? item : null
  applyInitialToolIds.value = []
  applyModalVisible.value = true
}

function openApplyNewTools(item: WorkbenchMcpItem) {
  applyServiceId.value = item.service_id
  applyAccessStatus.value = item.access_status || ''
  applyExistingBinding.value = configured(item) ? item : null
  applyInitialToolIds.value = [...(item.ungranted_tool_ids || [])]
  applyModalVisible.value = true
}

function handleSwitchChange(item: WorkbenchMcpItem, enabled: boolean) {
  if (enabled === false) {
    void toggle(item, false)
    return
  }
  const action = getCapabilitySwitchAction(item)
  if (action === 'locked_pending') return
  if (action === 'apply') {
    openApply(item)
    return
  }
  void toggle(item, enabled)
}

async function handleApplySubmitted() {
  await load(session.signal)
}

async function openGuide(item: WorkbenchMcpItem) {
  guideServiceName.value = item.service_name
  guideDetail.value = null
  guideError.value = ''
  guideModalVisible.value = true
  guideLoading.value = true
  const { signal } = session
  try {
    const detail = await getPortalCapabilityDetail(item.service_id, signal, true)
    if (!signal.aborted) {
      guideDetail.value = detail
    }
  } catch {
    if (!signal.aborted) {
      guideError.value = '暂时无法读取该能力的快速上手教程，请稍后重试'
    }
  } finally {
    if (!signal.aborted) {
      guideLoading.value = false
    }
  }
}

async function toggle(item: WorkbenchMcpItem, enabled: boolean) {
  if (pending.value) return
  const { signal } = session
  pending.value = true
  actionError.value = ''
  try {
    const result = await togglePortalServiceEnabled(item.service_id, enabled, { signal, isolateUnauthorized: true })
    if (!signal.aborted) {
      if (typeof result?.user_enabled !== 'boolean') throw new Error('MCP 服务状态格式异常')
      services.value = services.value.map((svc) =>
        svc.service_id === item.service_id
          ? {
              ...svc,
              user_enabled: result.user_enabled,
              effective_enabled:
                typeof result.effective_enabled === 'boolean'
                  ? result.effective_enabled
                  : result.user_enabled,
            }
          : svc
      )
      if (notifyHostMcpToolsChanged(item.service_id, result.user_enabled)) {
        toast.success(`已${result.user_enabled ? '开启' : '关闭'}「${item.service_name}」，正在自动同步 DSH 工具列表…`)
      } else {
        toast.success(
          result.user_enabled
            ? `已开启「${item.service_name}」，在 OneChat 新建对话或稍等片刻即可使用`
            : `已关闭「${item.service_name}」，后续对话将不再调用该能力`
        )
      }
      void load(signal)
    }
  } catch (err: unknown) {
    if (!signal.aborted) {
      const msg = getMcpErrorMessage(err, '更新 MCP 服务状态失败')
      actionError.value = msg
      toast.error(msg)
    }
  } finally {
    if (!signal.aborted) pending.value = false
  }
}

async function openBinding(item: WorkbenchMcpItem) {
  if (pending.value) return
  closeBinding()
  const { signal } = session
  pending.value = true
  try {
    const detail = await getPortalCapabilityDetail(item.service_id, signal, true)
    if (signal.aborted) return
    const schema = detail?.credential_schema
    fields.value = schema?.enabled && Array.isArray(schema.fields) && schema.fields.length
      ? schema.fields.filter(field => field && typeof field.field_name === 'string' && typeof field.label === 'string')
      : accountFields
    if (!fields.value.length) throw new Error('MCP 配置格式异常')
    instructions.value = typeof schema?.instructions === 'string' ? schema.instructions : ''
    form.value = Object.fromEntries(fields.value.map(field => {
      const saved = item.credential_summary?.[field.field_name]
      return [field.field_name, field.secret || field.field_type === 'password' || typeof saved !== 'string' ? '' : saved]
    }))
    editing.value = item
  } catch {
    if (!signal.aborted) actionError.value = '暂时无法读取 MCP 配置，请重试'
  } finally {
    if (!signal.aborted) pending.value = false
  }
}

async function saveBinding() {
  const item = editing.value
  if (!item || pending.value) return
  const { signal } = session
  const credentials: Record<string, string> = Object.create(null)
  for (const field of fields.value) {
    const secret = field.secret || field.field_type === 'password'
    const entered = form.value[field.field_name] ?? ''
    const value = secret ? entered : entered.trim()
    if (field.required && !value && !(secret && configured(item))) {
      actionError.value = `请填写${field.label}`
      return
    }
    if (value) credentials[field.field_name] = value
  }
  pending.value = true
  actionError.value = ''
  try {
    await updatePortalServiceBinding(item.service_id, credentials, { signal, isolateUnauthorized: true })
    if (signal.aborted) return
    closeBinding()
    await load(signal)
  } catch {
    if (!signal.aborted) actionError.value = '暂时无法保存 MCP 配置，请核对参数后重试'
  } finally {
    if (!signal.aborted) pending.value = false
  }
}
</script>

<template>
  <section :class="['mcp-workbench', { 'mcp-workbench--compact': embed }]" aria-label="我的 MCP 快捷装配">
    <header class="mcp-workbench__header">
      <div class="mcp-workbench__title-group">
        <h2>我的 MCP 快捷装配</h2>
        <div class="mcp-workbench__filters" role="tablist" aria-label="筛选 MCP 服务">
          <button
            type="button"
            role="tab"
            :aria-selected="filterMode === 'all'"
            :class="['mcp-filter-pill', { 'is-active': filterMode === 'all' }]"
            @click="filterMode = 'all'"
          >
            全部 ({{ filterCounts.all }})
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="filterMode === 'enabled'"
            :class="['mcp-filter-pill', { 'is-active': filterMode === 'enabled' }]"
            @click="filterMode = 'enabled'"
          >
            已启用 ({{ filterCounts.enabled }})
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="filterMode === 'pending_apply'"
            :class="['mcp-filter-pill', { 'is-active': filterMode === 'pending_apply' }]"
            @click="filterMode = 'pending_apply'"
          >
            待申请 ({{ filterCounts.pending_apply }})
          </button>
        </div>
      </div>
      <MdButton variant="outlined" class="mcp-workbench__discover-btn" @click="discover">
        <template #icon><Compass :size="14" /></template>
        前往能力中心发现更多
      </MdButton>
    </header>

    <p v-if="unavailable" class="mcp-workbench__hint" role="status">
      MCP 能力暂不可用 <MdButton variant="text" :disabled="loading || pending" @click="load()">重试</MdButton>
    </p>
    <p v-else-if="loading && !services.length" class="mcp-workbench__hint" role="status">正在加载 MCP 服务…</p>
    <p v-else-if="!filteredServices.length" class="mcp-workbench__hint">
      {{ services.length ? '当前筛选下暂无 MCP 服务。' : '暂无已发布的 MCP 服务。' }}
    </p>
    <p v-if="actionError && !editing" class="mcp-workbench__error" role="alert">{{ actionError }}</p>

    <div v-if="!unavailable && filteredServices.length" class="mcp-workbench__grid">
      <article v-for="service in filteredServices" :key="service.service_id" class="mcp-card">
        <div class="mcp-card__top">
          <div class="mcp-card__left">
            <span :class="['mcp-card__icon-box', { 'is-active': computeEffectiveEnabled(service) }]">
              <Plug :size="17" aria-hidden="true" />
            </span>
            <div class="mcp-card__title-row">
              <strong class="mcp-card__name" :title="service.service_name">{{ service.service_name }}</strong>
              <span
                :class="['mcp-card__dot', { 'is-running': isServiceRunning(service) }]"
                :aria-label="isServiceRunning(service) ? '运行中' : '未启用'"
              />
            </div>
          </div>
          <div class="mcp-card__switch-wrap">
            <MdSwitch
              :model-value="computeEffectiveEnabled(service)"
              :disabled="pending || loading || getCapabilitySwitchAction(service) === 'locked_pending'"
              :aria-label="`启用 ${service.service_name}`"
              @update:model-value="enabled => handleSwitchChange(service, enabled)"
            />
          </div>
        </div>

        <div class="mcp-card__bottom">
          <div class="mcp-card__meta-row">
            <span :class="['mcp-card__pill', `mcp-card__pill--${statusPill(service).tone}`]">
              {{ statusPill(service).label }}
            </span>
            <button
              v-if="service.has_new_tools && (service.ungranted_tool_count ?? 0) > 0"
              type="button"
              class="mcp-card__new-tools-pill"
              :title="`发现 ${service.ungranted_tool_count} 个新功能可申请`"
              @click="openApplyNewTools(service)"
            >
              <span class="mcp-card__new-dot" aria-hidden="true" />
              <span>+{{ service.ungranted_tool_count }} 新功能</span>
            </button>
            <span
              v-if="credentialSummaryText(service)"
              class="mcp-card__summary"
              :title="credentialSummaryText(service)"
            >
              {{ credentialSummaryText(service) }}
            </span>
          </div>

          <div class="mcp-card__ops">
            <MdButton
              variant="text"
              class="mcp-card__guide-btn"
              :disabled="loading"
              :aria-label="`查看 ${service.service_name} 用法`"
              @click="openGuide(service)"
            >
              <BookOpen :size="13" />
              <span>用法</span>
            </MdButton>
            <MdButton
              v-if="getCapabilitySwitchAction(service) === 'apply'"
              variant="tonal"
              class="mcp-card__cfg-btn"
              :disabled="pending || loading"
              :aria-label="`申请启用 ${service.service_name}`"
              @click="openApply(service)"
            >
              申请启用
            </MdButton>
            <MdButton
              v-else-if="getCapabilitySwitchAction(service) === 'toggle' && service.requires_credentials"
              variant="tonal"
              class="mcp-card__cfg-btn"
              :disabled="pending || loading"
              :aria-label="`${configAction(service)} ${service.service_name}`"
              @click="openBinding(service)"
            >
              {{ configAction(service) }}
            </MdButton>
          </div>
        </div>
      </article>
    </div>

    <AdaptiveModal :model-value="!!editing" :title="editing ? configAction(editing) : '个人配置'"
      @update:model-value="!pending && closeBinding()">
      <form id="workbench-mcp-binding" class="mcp-workbench__form" @submit.prevent="saveBinding">
        <strong>{{ editing?.service_name }}</strong>
        <p v-if="instructions" class="mcp-workbench__hint">{{ instructions }}</p>
        <label v-for="field in fields" :key="field.field_name">
          {{ field.label }}
          <MdInput v-model="form[field.field_name]" :type="field.secret || field.field_type === 'password' ? 'password' : 'text'"
            :placeholder="field.placeholder" :disabled="pending" />
          <small v-if="field.description" class="mcp-workbench__hint">{{ field.description }}</small>
        </label>
        <p v-if="actionError" class="mcp-workbench__error" role="alert">{{ actionError }}</p>
      </form>
      <template #actions>
        <MdButton variant="text" :disabled="pending" @click="closeBinding">取消</MdButton>
        <MdButton type="submit" form="workbench-mcp-binding" :disabled="pending">{{ pending ? '保存中…' : '保存' }}</MdButton>
      </template>
    </AdaptiveModal>

    <McpApplyModal
      v-model="applyModalVisible"
      :service-id="applyServiceId"
      :initial-selected-tool-ids="applyInitialToolIds"
      :granted-tool-ids="grantedToolIds"
      :access-status="applyAccessStatus"
      :existing-binding="applyExistingBinding"
      :isolate-unauthorized="true"
      @submitted="handleApplySubmitted"
    />

    <AdaptiveModal
      v-model="guideModalVisible"
      :title="guideServiceName ? `${guideServiceName} · 快速上手` : '快速上手'"
    >
      <div v-if="guideLoading" class="mcp-guide-state">
        正在加载快速上手教程...
      </div>
      <div v-else-if="guideError" class="mcp-workbench__error" role="alert">
        {{ guideError }}
      </div>
      <McpQuickstartGuide
        v-else
        :quickstart-markdown="guideDetail?.quickstart_markdown"
        :usage-examples="guideDetail?.usage_examples"
        :embed="embed"
        :service-name="guideServiceName"
      />
      <template #actions>
        <MdButton variant="text" @click="guideModalVisible = false">关闭</MdButton>
      </template>
    </AdaptiveModal>
  </section>
</template>

<style scoped>
.mcp-workbench {
  display: grid;
  gap: 12px;
  min-width: 0;
}

.mcp-workbench__header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 12px;
}

.mcp-workbench__title-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
}

.mcp-workbench h2 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.mcp-workbench__filters {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.mcp-filter-pill {
  appearance: none;
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: var(--md-sys-shape-corner-full);
  padding: 3px 10px;
  background-color: transparent;
  color: var(--md-sys-color-on-surface-variant);
  font-size: 11.5px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease, border-color 0.15s ease;
}

.mcp-filter-pill.is-active {
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
  border-color: transparent;
}

.mcp-workbench__discover-btn {
  height: 32px;
  padding: 0 12px;
  font-size: 12px;
}

.mcp-workbench__grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(300px, 100%), 1fr));
  gap: 10px;
}

.mcp-workbench--compact .mcp-workbench__grid {
  grid-template-columns: repeat(auto-fill, minmax(min(260px, 100%), 1fr));
}

.mcp-card {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 16px;
  border-radius: 14px;
  background-color: var(--md-sys-color-surface-container-lowest);
  border: 1px solid var(--md-sys-color-outline-variant);
  transition: border-color 0.18s var(--md-easing-emphasized),
              box-shadow 0.18s var(--md-easing-emphasized);
  min-width: 0;
}

.mcp-card:hover {
  border-color: color-mix(in srgb, var(--md-sys-color-primary) 45%, var(--md-sys-color-outline-variant));
  box-shadow: var(--md-sys-elevation-level1);
}

.mcp-card__top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  min-width: 0;
}

.mcp-card__left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex: 1 1 0;
}

.mcp-card__switch-wrap {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
}

.mcp-card__icon-box {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface-variant);
}

.mcp-card__icon-box.is-active {
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
}

.mcp-card__title-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: 1;
  min-width: 0;
}

.mcp-card__name {
  font-size: 13.5px;
  font-weight: 600;
  line-height: 1.3;
  color: var(--md-sys-color-on-surface);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mcp-card__dot {
  width: 7px;
  height: 7px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-outline);
  flex-shrink: 0;
}

.mcp-card__dot.is-running {
  background-color: var(--sys-status-success-text);
}

.mcp-card__bottom {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}

.mcp-card__meta-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  flex: 1;
  min-width: 0;
}

.mcp-card__pill {
  display: inline-flex;
  align-items: center;
  flex-shrink: 0;
  padding: 2px 7px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 11px;
  font-weight: 500;
  line-height: 1.25;
  white-space: nowrap;
}

.mcp-card__pill--success {
  background-color: var(--sys-status-success-bg);
  color: var(--sys-status-success-text);
}

.mcp-card__pill--warning {
  background-color: var(--sys-status-warning-bg);
  color: var(--sys-status-warning-text);
}

.mcp-card__pill--primary {
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
}

.mcp-card__pill--danger {
  background-color: var(--md-sys-color-error-container);
  color: var(--md-sys-color-on-error-container);
}

.mcp-card__pill--neutral {
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface-variant);
}

.mcp-card__new-tools-pill {
  display: inline-flex;
  align-items: center;
  flex-shrink: 0;
  gap: 5px;
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  border: 1px solid #F59E0B;
  background-color: #FEF3C7;
  color: #B45309;
  font-size: 11px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
}

.mcp-card__new-tools-pill:hover {
  background-color: #FDE68A;
}

.mcp-card__new-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background-color: #D97706;
  flex-shrink: 0;
}

.mcp-card__summary {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
}

.mcp-card__ops {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.mcp-card__cfg-btn {
  height: 28px;
  padding: 0 10px;
  font-size: 12px;
  white-space: nowrap;
}

.mcp-card__guide-btn {
  height: 28px;
  padding: 0 8px;
  font-size: 12px;
  gap: 4px;
  white-space: nowrap;
  color: var(--md-sys-color-primary);
}

.mcp-guide-state {
  padding: 16px 4px;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.mcp-workbench__hint {
  margin: 0;
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.mcp-workbench__error {
  margin: 0;
  font-size: 12px;
  color: var(--md-sys-color-error);
}

.mcp-workbench__form, .mcp-workbench__form label { display: grid; gap: 6px; }
.mcp-workbench__form { gap: 14px; }

@media (max-width: 720px) {
  .mcp-workbench {
    overflow-x: hidden;
    min-width: 0;
    max-width: 100%;
  }

  .mcp-workbench__grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .mcp-card__bottom {
    flex-wrap: wrap;
  }

  .mcp-card__ops {
    flex-wrap: wrap;
    width: 100%;
    justify-content: flex-end;
  }
}
</style>
