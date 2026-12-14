<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { AdaptiveModal, MdButton, MdInput, MdSelect, useToast, type SelectOption } from '@/components/m3'
import { updateShare, type ShareAccessScope, type ShareSummary } from '@/api/shares'

const props = defineProps<{
  item: ShareSummary | null
}>()

const emit = defineEmits<{
  close: []
  saved: []
}>()

const toast = useToast()
const saving = ref(false)
const form = reactive<{
  title: string
  description: string
  access_scope: ShareAccessScope
  expiryPreset: 'keep' | 'never' | '7d' | '30d'
}>({
  title: '',
  description: '',
  access_scope: 'intranet',
  expiryPreset: 'never',
})

const scopeOptions: SelectOption[] = [
  { label: '行内免登只读', value: 'intranet' },
  { label: '仅限登录员工', value: 'login' },
]

const expiryOptions: SelectOption[] = [
  { label: '保持当前设置', value: 'keep' },
  { label: '永久有效', value: 'never' },
  { label: '设为 7 天后过期', value: '7d' },
  { label: '设为 30 天后过期', value: '30d' },
]

watch(
  () => props.item,
  val => {
    if (val) {
      form.title = val.title
      form.description = val.description
      form.access_scope = val.access_scope
      form.expiryPreset = val.expires_at ? 'keep' : 'never'
    }
  },
  { immediate: true }
)

async function saveEdit() {
  if (!props.item) return
  const cleanTitle = form.title.trim()
  if (!cleanTitle) {
    toast.warning('标题不能为空')
    return
  }
  saving.value = true
  try {
    const payload: Parameters<typeof updateShare>[1] = {
      title: cleanTitle,
      description: form.description.trim(),
      access_scope: form.access_scope,
    }
    if (form.expiryPreset === 'never') {
      payload.expires_at = null
    } else if (form.expiryPreset === '7d' || form.expiryPreset === '30d') {
      const days = form.expiryPreset === '7d' ? 7 : 30
      payload.expires_at = new Date(Date.now() + days * 86_400_000).toISOString()
    }
    await updateShare(props.item.short_code, payload)
    toast.success('分享设置已更新')
    emit('saved')
    emit('close')
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : '更新失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <AdaptiveModal
    :model-value="Boolean(item)"
    title="编辑分享设置"
    max-width="480px"
    @update:model-value="val => !val && !saving && emit('close')"
  >
    <div class="edit-form">
      <label class="edit-field">
        <span>分享标题 *</span>
        <MdInput v-model="form.title" size="sm" :maxlength="128" />
      </label>
      <label class="edit-field">
        <span>简要说明</span>
        <textarea v-model="form.description" class="edit-textarea" rows="3" maxlength="500" />
      </label>
      <div class="edit-field">
        <span>访问权限</span>
        <MdSelect v-model="form.access_scope" :options="scopeOptions" />
      </div>
      <div class="edit-field">
        <span>有效期</span>
        <MdSelect v-model="form.expiryPreset" :options="expiryOptions" />
      </div>
    </div>
    <template #actions>
      <MdButton variant="text" :disabled="saving" @click="emit('close')">取消</MdButton>
      <MdButton :disabled="saving" @click="saveEdit">
        {{ saving ? '保存中…' : '保存修改' }}
      </MdButton>
    </template>
  </AdaptiveModal>
</template>

<style scoped>
.edit-form {
  display: grid;
  gap: 12px;
}

.edit-field {
  display: grid;
  gap: 6px;
  font-size: 12.5px;
  font-weight: 600;
}

.edit-textarea {
  width: 100%;
  padding: 8px 10px;
  border-radius: 10px;
  border: 1px solid var(--md-sys-color-outline);
  background: var(--md-sys-color-surface);
  color: var(--md-sys-color-on-surface);
  font: inherit;
  font-size: 13px;
}
</style>
