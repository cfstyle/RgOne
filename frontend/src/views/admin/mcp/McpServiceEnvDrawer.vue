<script setup lang="ts">
import { computed, onScopeDispose, ref, watch } from 'vue'
import { MdButton, MdCard, MdDrawer } from '@/components/m3'
import { getMcpErrorMessage, getServiceEnvConfig, restartManagedService, updateServiceEnvConfig } from '@/api/mcp'
import { useToast } from '@/composables/useToast'
import type { McpService, ServiceEnvConfigResponse } from '@/types/mcp'
import McpEnvFields from './McpEnvFields.vue'

const props = defineProps<{ service: McpService | null }>()
const emit = defineEmits<{ close: []; changed: [] }>()
const toast = useToast()
const config = ref<ServiceEnvConfigResponse | null>(null)
const draft = ref<Record<string, string>>({})
const deleted = ref(new Set<string>())
const loading = ref(false)
const busy = ref(false)
const error = ref('')
let controller: AbortController | undefined

const pendingItems = computed(() => {
  const current = config.value
  if (!current) return []
  const items = new Map(current.items.map(item => [item.key, item]))
  return current.env_schema.flatMap(field => {
    const value = draft.value[field.key]
    const item = items.get(field.key)
    const secret = field.secret || field.type === 'password' || item?.is_secret
    if (value === undefined || deleted.value.has(field.key) ||
      (secret ? value === '' : value === (item?.value ?? field.default))) return []
    return [{ key: field.key, value }]
  })
})
const dirty = computed(() => pendingItems.value.length + deleted.value.size > 0)

function applyConfig(value: ServiceEnvConfigResponse, serviceId: string) {
  if (value?.service_id !== serviceId || !Array.isArray(value.env_schema) || !Array.isArray(value.items)) {
    throw new Error('服务环境配置格式无效')
  }
  config.value = value
  draft.value = {}
  deleted.value = new Set()
}

async function load(serviceId: string, signal: AbortSignal) {
  loading.value = true
  error.value = ''
  try {
    const value = await getServiceEnvConfig(serviceId, signal)
    if (!signal.aborted) applyConfig(value, serviceId)
  } catch (err: unknown) {
    if (!signal.aborted) error.value = getMcpErrorMessage(err, '无法加载环境变量配置')
  } finally {
    if (!signal.aborted) loading.value = false
  }
}

watch(() => props.service?.id, serviceId => {
  controller?.abort()
  controller = undefined
  config.value = null
  draft.value = {}
  deleted.value = new Set()
  error.value = ''
  loading.value = false
  busy.value = false
  if (serviceId) {
    controller = new AbortController()
    void load(serviceId, controller.signal)
  }
}, { immediate: true })
onScopeDispose(() => controller?.abort())

function toggleDelete(key: string) {
  if (deleted.value.has(key)) {
    deleted.value.delete(key)
  } else {
    delete draft.value[key]
    deleted.value.add(key)
  }
}

async function save(restartAfterSave: boolean) {
  const service = props.service
  const signal = controller?.signal
  if (!service || !signal || !dirty.value || busy.value) return
  for (const item of pendingItems.value) {
    const field = config.value?.env_schema.find(f => f.key === item.key)
    if (field?.type === 'json' && item.value.trim()) {
      try {
        JSON.parse(item.value)
      } catch (parseErr: unknown) {
        error.value = `${field.label}（${field.key}）JSON 语法无效：${parseErr instanceof Error ? parseErr.message : '解析失败'}`
        return
      }
    }
  }
  busy.value = true
  error.value = ''
  try {
    const value = await updateServiceEnvConfig(service.id, {
      items: pendingItems.value, delete_keys: [...deleted.value], restart_after_save: restartAfterSave,
    }, signal)
    if (signal.aborted) return
    applyConfig(value, service.id)
    emit('changed')
    if (value.restart && !value.restart.success) error.value = value.restart.message
    else toast.success(value.restart?.success ? '配置已保存并生效' : '环境变量配置已保存')
  } catch (err: unknown) {
    if (!signal.aborted) error.value = getMcpErrorMessage(err, '保存环境变量配置失败')
  } finally {
    if (!signal.aborted) busy.value = false
  }
}

async function restart() {
  const service = props.service
  const signal = controller?.signal
  if (!service || !signal || busy.value || dirty.value) return
  busy.value = true
  error.value = ''
  try {
    const result = await restartManagedService(service.id, signal)
    if (signal.aborted) return
    emit('changed')
    const value = await getServiceEnvConfig(service.id, signal)
    if (signal.aborted) return
    applyConfig(value, service.id)
    if (result.success) toast.success('服务已重启，运行配置已生效')
    else error.value = result.message
  } catch (err: unknown) {
    if (!signal.aborted) error.value = getMcpErrorMessage(err, '重启服务失败')
  } finally {
    if (!signal.aborted) busy.value = false
  }
}

function retry() {
  if (props.service && controller) void load(props.service.id, controller.signal)
}
</script>

<template>
  <MdDrawer
    :model-value="service !== null"
    :title="service ? `${service.name} · 环境变量` : '服务级环境变量'"
    width="620px"
    :show-close="!busy"
    :close-on-esc="!busy"
    :close-on-click-overlay="!busy"
    @update:model-value="value => { if (!value && !busy) emit('close') }"
  >
    <div class="env-drawer">
      <p v-if="loading" role="status">正在读取服务配置…</p>
      <div v-if="error && !config" class="env-drawer-error" role="alert">
        {{ error }}
        <MdButton v-if="!config && !loading" variant="text" @click="retry">重试</MdButton>
      </div>
      <template v-if="config">
        <MdCard :variant="config.needs_restart ? 'tonal' : 'filled'">
          <p v-if="config.needs_restart">配置已保存，重启后生效。</p>
          <p class="tabular-nums">
            已保存版本 {{ config.env_config_version }} · 已生效版本 {{ config.applied_env_config_version }}
          </p>
        </MdCard>
        <MdCard v-if="service?.id === 'rgone-portal'" variant="tonal">
          <p class="font-medium">配置指引：案例广场投稿对接</p>
          <p class="text-sm">
            1. <strong>RGONE_INTERNAL_SECRET</strong> 必须与 RgOne 根目录 <code>.env</code> 中的
            <code>CAPABILITY_HUB_INTERNAL_SECRET</code> 完全一致。<br />
            2. 同机共享网络下 <strong>RGONE_BASE_URL</strong> 保持 <code>http://backend:8000</code>；跨机部署填写
            <code>http://宿主机IP:8000</code>。填写后请点击「保存并重启」。
          </p>
        </MdCard>
        <p v-if="!config.env_schema.length">该插件没有声明可编辑的环境变量。</p>
        <McpEnvFields
          v-else
          :fields="config.env_schema"
          :items="config.items"
          :values="draft"
          :deleted="deleted"
          :busy="busy"
          @edit="(key, value) => draft[key] = value"
          @reset="toggleDelete"
        />
      </template>
    </div>
    <template #footer>
      <p v-if="config && error" class="env-drawer-error" role="alert">{{ error }}</p>
      <div v-if="config" class="env-drawer-actions">
        <MdButton variant="text" :disabled="busy || dirty || service?.status === 'inactive'" @click="restart">
          重启服务
        </MdButton>
        <MdButton variant="tonal" :disabled="busy || !dirty" @click="save(false)">保存</MdButton>
        <MdButton :disabled="busy || !dirty || service?.status === 'inactive'" @click="save(true)">保存并重启</MdButton>
        <span v-if="busy" role="status">处理中…</span>
      </div>
    </template>
  </MdDrawer>
</template>

<style scoped>
.env-drawer { display: grid; gap: 12px; }
.env-drawer-error { color: var(--md-sys-color-error); }
.env-drawer-actions { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 8px; }
</style>
