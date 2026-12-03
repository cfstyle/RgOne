<script setup lang="ts">
import { onScopeDispose, ref, watch } from 'vue'
import { Compass, Plug } from 'lucide-vue-next'
import { useRouter } from 'vue-router'
import {
  getPortalCapabilityDetail, getPortalMyMcps, togglePortalServiceEnabled, updatePortalServiceBinding,
} from '@/api/mcp'
import { AdaptiveModal, MdButton, MdInput, MdSwitch } from '@/components/m3'
import { useToast } from '@/composables/useToast'
import { useAuthStore } from '@/stores/auth'
import type { CredentialFieldSchema, UserMcpDetail } from '@/types/mcp'

const props = defineProps<{ embed?: boolean }>()
const router = useRouter()
const auth = useAuthStore()
const toast = useToast()
const services = ref<UserMcpDetail[]>([])
const loading = ref(false)
const unavailable = ref(false)
const pending = ref(false)
const actionError = ref('')
const editing = ref<UserMcpDetail>()
const fields = ref<CredentialFieldSchema[]>([])
const instructions = ref('')
const form = ref<Record<string, string>>({})
let session = new AbortController()

const accountFields: CredentialFieldSchema[] = [
  { field_name: 'username', label: '业务用户名', field_type: 'text', secret: false, required: true },
  { field_name: 'password', label: '业务密码', field_type: 'password', secret: true, required: true },
]

const configured = (item: UserMcpDetail) => ['saved', 'verified', 'active'].includes(item.credential_status)
const configAction = (item: UserMcpDetail) => configured(item) ? '修改配置' : '填写配置'

function isServiceRunning(item: UserMcpDetail): boolean {
  return item.user_enabled !== false && item.downstream_status !== 'unavailable' && item.service_status !== 'inactive'
}

function statusPill(item: UserMcpDetail): { label: string; tone: 'success' | 'warning' | 'neutral' } {
  if (!item.requires_credentials) return { label: '无需配置', tone: 'neutral' }
  if (configured(item)) return { label: '已配置', tone: 'success' }
  return { label: '待填写', tone: 'warning' }
}

function credentialSummaryText(item: UserMcpDetail): string {
  const summary = item.credential_summary
  if (!item.requires_credentials) return ''
  if (summary?.display_label && summary?.display_value) return `${summary.display_label}：${summary.display_value}`
  if (summary?.username) return `账号：${summary.username}`
  return ''
}

async function load(signal = session.signal) {
  loading.value = true
  unavailable.value = false
  try {
    const items = await getPortalMyMcps(false, signal, true)
    if (!Array.isArray(items) || items.some(item => !item || typeof item.service_id !== 'string' || typeof item.service_name !== 'string')) {
      throw new Error('MCP 服务数据格式异常')
    }
    if (!signal.aborted) services.value = items
  } catch {
    if (!signal.aborted) unavailable.value = true
  } finally {
    if (!signal.aborted) loading.value = false
  }
}

watch(() => auth.empToken, token => {
  session.abort()
  session = new AbortController()
  services.value = []
  loading.value = false
  unavailable.value = false
  pending.value = false
  closeBinding()
  if (token) void load()
}, { immediate: true })

onScopeDispose(() => session.abort())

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

async function toggle(item: UserMcpDetail, enabled: boolean) {
  if (pending.value) return
  const { signal } = session
  pending.value = true
  actionError.value = ''
  try {
    const result = await togglePortalServiceEnabled(item.service_id, enabled, { signal, isolateUnauthorized: true })
    if (!signal.aborted) {
      if (typeof result?.user_enabled !== 'boolean') throw new Error('MCP 服务状态格式异常')
      services.value = services.value.map(service => service.service_id === item.service_id
        ? { ...service, user_enabled: result.user_enabled } : service)
      toast.success(
        `已${result.user_enabled ? '开启' : '关闭'}「${item.service_name}」，服务端立即生效；刷新 DSH 对话工具列表请重启客户端`
      )
    }
  } catch {
    if (!signal.aborted) actionError.value = '暂时无法更新 MCP 服务状态，请重试'
  } finally {
    if (!signal.aborted) pending.value = false
  }
}

async function openBinding(item: UserMcpDetail) {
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
      <h2>我的 MCP 快捷装配</h2>
      <MdButton variant="outlined" class="mcp-workbench__discover-btn" @click="discover">
        <template #icon><Compass :size="14" /></template>
        前往能力中心发现更多
      </MdButton>
    </header>
    <p v-if="unavailable" class="mcp-workbench__hint" role="status">
      MCP 能力暂不可用 <MdButton variant="text" :disabled="loading || pending" @click="load()">重试</MdButton>
    </p>
    <p v-else-if="loading && !services.length" class="mcp-workbench__hint" role="status">正在加载 MCP 服务…</p>
    <p v-else-if="!services.length" class="mcp-workbench__hint">暂无已开通的 MCP 服务。</p>
    <p v-if="actionError && !editing" class="mcp-workbench__error" role="alert">{{ actionError }}</p>

    <div v-if="!unavailable && services.length" class="mcp-workbench__grid">
      <article v-for="service in services" :key="service.service_id" class="mcp-card">
        <div class="mcp-card__left">
          <span :class="['mcp-card__icon-box', { 'is-active': service.user_enabled !== false }]">
            <Plug :size="17" aria-hidden="true" />
          </span>
          <div class="mcp-card__info">
            <div class="mcp-card__title-row">
              <strong class="mcp-card__name">{{ service.service_name }}</strong>
              <span
                :class="['mcp-card__dot', { 'is-running': isServiceRunning(service) }]"
                :aria-label="isServiceRunning(service) ? '运行中' : '未启用'"
              />
            </div>
            <div class="mcp-card__meta-row">
              <span :class="['mcp-card__pill', `mcp-card__pill--${statusPill(service).tone}`]">
                {{ statusPill(service).label }}
              </span>
              <span v-if="credentialSummaryText(service)" class="mcp-card__summary">
                {{ credentialSummaryText(service) }}
              </span>
            </div>
          </div>
        </div>

        <div class="mcp-card__ops">
          <MdButton
            v-if="service.requires_credentials"
            variant="tonal"
            class="mcp-card__cfg-btn"
            :disabled="pending || loading"
            :aria-label="`${configAction(service)} ${service.service_name}`"
            @click="openBinding(service)"
          >
            {{ configAction(service) }}
          </MdButton>
          <MdSwitch
            :model-value="service.user_enabled !== false"
            :disabled="pending || loading"
            :aria-label="`启用 ${service.service_name}`"
            @update:model-value="enabled => toggle(service, enabled)"
          />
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

.mcp-workbench h2 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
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

.mcp-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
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

.mcp-card__left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex: 1 1 0;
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

.mcp-card__info {
  display: grid;
  gap: 4px;
  min-width: 0;
}

.mcp-card__title-row {
  display: flex;
  align-items: center;
  gap: 6px;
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

.mcp-card__meta-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  min-width: 0;
}

.mcp-card__pill {
  display: inline-flex;
  align-items: center;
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

.mcp-card__pill--neutral {
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface-variant);
}

.mcp-card__summary {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mcp-card__ops {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.mcp-card__cfg-btn {
  height: 30px;
  padding: 0 11px;
  font-size: 12px;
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
</style>
