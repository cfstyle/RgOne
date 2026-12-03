<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { CheckCircle2, RefreshCw } from 'lucide-vue-next'
import { createPortalPermissionRequest, getMcpErrorMessage, getPortalCapabilityDetail } from '@/api/mcp'
import { AdaptiveModal, MdButton } from '@/components/m3'
import { useToast } from '@/composables/useToast'
import { useAuthStore } from '@/stores/auth'
import type {
  PortalCapabilityDetail,
  PortalToolItem,
  UserMcpDetail,
} from '@/types/mcp'
import {
  buildPermissionRequestPayload,
  selectedToolsRequireCredentials,
  validateCredentialFormForSelectedTools,
} from '@/views/portal/mcpStatus'

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    serviceId?: string
    detail?: PortalCapabilityDetail | null
    initialSelectedToolIds?: string[]
    grantedToolIds?: Set<string>
    accessStatus?: string
    existingBinding?: UserMcpDetail | null
    isolateUnauthorized?: boolean
  }>(),
  {
    serviceId: '',
    detail: null,
    initialSelectedToolIds: () => [],
    grantedToolIds: () => new Set<string>(),
    accessStatus: '',
    existingBinding: null,
    isolateUnauthorized: false,
  }
)

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  submitted: [serviceId: string]
}>()

const auth = useAuthStore()
const toast = useToast()

const loading = ref(false)
const submitting = ref(false)
const resolvedDetail = ref<PortalCapabilityDetail | null>(null)
const selectedToolIds = ref<Set<string>>(new Set())
const reason = ref('')
const credentialForm = ref<Record<string, string>>({})
const showCustomCred = ref(false)

const currentUserId = computed(() => auth.empNo || '')
const currentUserName = computed(() => auth.empName || auth.empNo || '')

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
    (Boolean(tid) && props.grantedToolIds.has(tid)) ||
    (Boolean(tool.namespace_name) && props.grantedToolIds.has(tool.namespace_name))
  )
}

const selectedToolsSummary = computed(() => {
  if (!resolvedDetail.value) return []
  return resolvedDetail.value.tools
    .filter((tool) => selectedToolIds.value.has(getToolKey(tool)))
    .map((tool) => ({
      id: getToolKey(tool),
      name: tool.name || tool.namespace_name || '',
      risk: tool.risk_level,
    }))
})

const selectedRequiresCredentials = computed(() =>
  selectedToolsRequireCredentials(resolvedDetail.value, selectedToolIds.value)
)

function resetForm() {
  reason.value = ''
  credentialForm.value = {}
  showCustomCred.value = false
}

async function initModal() {
  resetForm()
  const targetId = props.serviceId || props.detail?.id || ''
  if (!targetId) {
    emit('update:modelValue', false)
    return
  }

  loading.value = true
  try {
    const detail =
      props.detail && props.detail.id === targetId
        ? props.detail
        : await getPortalCapabilityDetail(targetId, undefined, props.isolateUnauthorized)
    if (!props.modelValue) return
    resolvedDetail.value = detail

    const tools = detail.tools || []
    let nextSelected: Set<string>
    if (props.initialSelectedToolIds.length > 0) {
      nextSelected = new Set(props.initialSelectedToolIds)
    } else {
      nextSelected = new Set<string>()
      for (const tool of tools) {
        if (!isToolL0(tool) && !isToolGranted(tool)) {
          nextSelected.add(getToolKey(tool))
        }
      }
      if (
        nextSelected.size === 0 &&
        (props.accessStatus === 'unapplied' || props.accessStatus === 'rejected')
      ) {
        for (const tool of tools) {
          if (!isToolL0(tool)) {
            nextSelected.add(getToolKey(tool))
          }
        }
      }
    }

    if (nextSelected.size === 0) {
      toast.info('该能力当前无待申请的高风险工具')
      emit('update:modelValue', false)
      return
    }
    selectedToolIds.value = nextSelected
  } catch (err: unknown) {
    toast.error(getMcpErrorMessage(err, '获取能力详情失败，请稍后重试'))
    emit('update:modelValue', false)
  } finally {
    loading.value = false
  }
}

watch(
  () => props.modelValue,
  (visible) => {
    if (visible) {
      void initModal()
    } else {
      resolvedDetail.value = null
      selectedToolIds.value = new Set()
      resetForm()
    }
  }
)

function close() {
  if (submitting.value) return
  emit('update:modelValue', false)
}

async function handleSubmit() {
  if (!resolvedDetail.value || submitting.value) return
  if (!reason.value.trim()) {
    toast.warning('请填写业务申请说明')
    return
  }
  const hasExisting = Boolean(props.existingBinding)
  const credCheck = validateCredentialFormForSelectedTools(
    resolvedDetail.value,
    selectedToolIds.value,
    hasExisting,
    showCustomCred.value,
    credentialForm.value
  )
  if (!credCheck.valid) {
    toast.warning(`请填写必填业务凭据: ${credCheck.missingFieldLabel}`)
    return
  }

  const payload = buildPermissionRequestPayload({
    userId: currentUserId.value,
    userName: currentUserName.value,
    detail: resolvedDetail.value,
    selectedToolIds: selectedToolIds.value,
    reason: reason.value,
    hasExistingBinding: hasExisting,
    showCustomCredInApply: showCustomCred.value,
    credentialForm: credentialForm.value,
  })

  submitting.value = true
  try {
    await createPortalPermissionRequest(payload)
    toast.success('权限申请已提交，待管理员审批通过后即可使用')
    const submittedId = resolvedDetail.value.id
    emit('update:modelValue', false)
    emit('submitted', submittedId)
  } catch (err: unknown) {
    toast.error(getMcpErrorMessage(err, '提交申请失败，请稍后重试'))
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <AdaptiveModal
    :model-value="modelValue"
    title="申请开通敏感业务工具"
    description="审批通过后，Hub 会按当前权限提供工具。请在客户端重新加载工具列表。"
    max-width="580px"
    @update:model-value="close"
  >
    <div v-if="loading" class="apply-loading">
      <RefreshCw :size="20" class="is-spinning" />
      <span>正在加载能力详情...</span>
    </div>
    <div v-else-if="resolvedDetail" class="apply-modal-body">
      <div class="selected-tools-summary">
        <span class="summary-label">待开通工具 ({{ selectedToolsSummary.length }})</span>
        <div class="selected-tools-tags">
          <span v-for="t in selectedToolsSummary" :key="t.id" class="selected-tool-chip">
            {{ t.name }} ({{ t.risk }})
          </span>
        </div>
      </div>

      <div
        v-if="selectedRequiresCredentials && resolvedDetail.credential_schema"
        class="credential-section"
      >
        <div class="credential-section-title">填写专属配置（加密托管）</div>
        <div class="credential-tip">
          {{
            resolvedDetail.credential_schema.instructions ||
            '此服务要求填写专属业务配置，所有已获批工具将共用此加密配置。'
          }}
        </div>

        <div v-if="existingBinding" class="credential-bound-card">
          <CheckCircle2 :size="16" />
          <span>
            已填写专属配置:
            <strong>{{
              existingBinding.credential_summary?.display_value ||
              existingBinding.credential_summary?.username ||
              '已保存'
            }}</strong>
            （本次申请将自动复用）
          </span>
          <MdButton variant="text" @click="showCustomCred = !showCustomCred">
            {{ showCustomCred ? '收起修改' : '修改配置' }}
          </MdButton>
        </div>

        <div
          v-if="!existingBinding || showCustomCred"
          class="credential-inputs-grid"
        >
          <div
            v-for="field in resolvedDetail.credential_schema.fields"
            :key="field.field_name"
            class="credential-input-item"
          >
            <label class="form-label">
              {{ field.label }}
              <span v-if="field.required" class="required-mark">*</span>
            </label>
            <input
              v-model="credentialForm[field.field_name]"
              :type="field.field_type === 'password' ? 'password' : 'text'"
              :placeholder="field.placeholder || field.description || `请输入${field.label}`"
              class="form-input"
              :class="{ mono: field.field_type === 'password' }"
            />
          </div>
        </div>
      </div>

      <div
        v-else-if="resolvedDetail.id === 'db-query'"
        class="credential-section"
      >
        <div class="credential-section-title">数据源统一纳管说明</div>
        <div class="credential-tip">
          数据源由管理员统一纳管并控制只读/表级权限，无需个人填写连接串；审批通过后即可在助手中直接查询已授权数据源。
        </div>
      </div>

      <div class="form-item">
        <label class="form-label">
          申请原因 / 业务场景说明 <span class="required-mark">*</span>
        </label>
        <textarea
          v-model="reason"
          rows="3"
          placeholder="请简述日常业务场景及申请理由"
          class="form-textarea"
        ></textarea>
      </div>
    </div>
    <template #actions>
      <div class="modal-footer-actions">
        <MdButton variant="text" :disabled="submitting" @click="close">取消</MdButton>
        <MdButton
          variant="filled"
          :disabled="loading || submitting || !reason.trim()"
          @click="handleSubmit"
        >
          {{ submitting ? '正在提交...' : '确认提交申请' }}
        </MdButton>
      </div>
    </template>
  </AdaptiveModal>
</template>

<style scoped>
.apply-loading {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 28px 0;
  color: var(--md-sys-color-on-surface-variant);
  font-size: 13px;
}

.is-spinning {
  animation: mcp-apply-spin 1s linear infinite;
}

@keyframes mcp-apply-spin {
  to {
    transform: rotate(360deg);
  }
}

.apply-modal-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.selected-tools-summary {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  border-radius: 10px;
  background-color: var(--md-sys-color-surface-container-low);
  border: 1px solid var(--md-sys-color-outline-variant);
}

.summary-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface-variant);
}

.selected-tools-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.selected-tool-chip {
  display: inline-flex;
  align-items: center;
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 12px;
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
}

.credential-section {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  border-radius: 10px;
  background-color: var(--md-sys-color-surface-container-low);
  border: 1px solid var(--md-sys-color-outline-variant);
}

.credential-section-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.credential-tip {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
  line-height: 1.5;
}

.credential-bound-card {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 8px;
  background-color: var(--sys-status-success-bg);
  color: var(--sys-status-success-text);
  font-size: 12px;
}

.credential-inputs-grid {
  display: grid;
  gap: 10px;
}

.credential-input-item,
.form-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.form-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.required-mark {
  color: var(--md-sys-color-error);
}

.form-input,
.form-textarea {
  width: 100%;
  box-sizing: border-box;
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid var(--md-sys-color-outline);
  background-color: var(--md-sys-color-surface);
  color: var(--md-sys-color-on-surface);
  font: inherit;
  font-size: 13px;
}

.form-input.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}

.modal-footer-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
