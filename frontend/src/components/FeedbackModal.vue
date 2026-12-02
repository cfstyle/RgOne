<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { AdaptiveModal, MdButton, MdInput, MdSelect, useToast, type SelectOption } from '@/components/m3'
import { api, type FeedbackCategory } from '@/api'

const props = defineProps<{
  modelValue: boolean
  pageContext?: string
}>()

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
}>()

const route = useRoute()
const toast = useToast()

const categoryOptions: SelectOption[] = [
  { label: '功能建议', value: 'suggestion' },
  { label: '问题反馈', value: 'bug' },
  { label: '新能力许愿', value: 'wish' },
]

const category = ref<FeedbackCategory>('suggestion')
const content = ref('')
const submitting = ref(false)
const errorMsg = ref('')

const resolvedContext = computed(() => {
  if (props.pageContext?.trim()) return props.pageContext.trim()
  return route.fullPath || '/'
})

watch(
  () => props.modelValue,
  open => {
    if (open) {
      errorMsg.value = ''
    }
  }
)

function closeModal() {
  if (submitting.value) return
  emit('update:modelValue', false)
}

async function handleSubmit() {
  const trimmed = content.value.trim()
  if (!trimmed) {
    errorMsg.value = '请填写具体建议或问题描述'
    return
  }
  submitting.value = true
  errorMsg.value = ''
  try {
    await api.submitFeedback({
      category: category.value,
      content: trimmed,
      page_context: resolvedContext.value,
    })
    content.value = ''
    category.value = 'suggestion'
    emit('update:modelValue', false)
    toast.success('感谢反馈！我们已收到并将持续跟进优化')
  } catch (err: unknown) {
    errorMsg.value = err instanceof Error ? err.message : '提交失败，请稍后重试'
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <AdaptiveModal
    :model-value="modelValue"
    title="意见与需求反馈"
    description="欢迎反馈使用体验、问题或希望新增的 AI 能力"
    max-width="500px"
    @update:model-value="val => !submitting && emit('update:modelValue', val)"
  >
    <form id="rgone-feedback-form" class="feedback-form" @submit.prevent="handleSubmit">
      <div class="feedback-field">
        <span id="feedback-category-label" class="feedback-label">反馈类型</span>
        <MdSelect
          v-model="category"
          :options="categoryOptions"
          :disabled="submitting"
          aria-labelledby="feedback-category-label"
        />
      </div>

      <div class="feedback-field">
        <span class="feedback-label">来源页面</span>
        <MdInput :model-value="resolvedContext" size="sm" readonly />
      </div>

      <label class="feedback-field">
        <span class="feedback-label">详细描述 *</span>
        <textarea
          v-model="content"
          class="feedback-textarea"
          rows="5"
          maxlength="2000"
          :disabled="submitting"
          placeholder="请描述遇到的问题、改进建议，或希望接入的新能力/数据源…"
        />
        <span class="feedback-counter tabular-nums">{{ content.length }} / 2000</span>
      </label>

      <p v-if="errorMsg" class="feedback-error" role="alert">{{ errorMsg }}</p>
    </form>

    <template #actions>
      <MdButton variant="text" :disabled="submitting" @click="closeModal">取消</MdButton>
      <MdButton type="submit" form="rgone-feedback-form" :disabled="submitting">
        {{ submitting ? '提交中…' : '提交反馈' }}
      </MdButton>
    </template>
  </AdaptiveModal>
</template>

<style scoped>
.feedback-form {
  display: grid;
  gap: 14px;
}

.feedback-field {
  display: grid;
  gap: 6px;
}

.feedback-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.feedback-textarea {
  width: 100%;
  padding: 10px 12px;
  border-radius: var(--md-sys-shape-corner-small);
  border: 1px solid var(--md-sys-color-outline-variant);
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface);
  font-family: inherit;
  font-size: 13px;
  line-height: 1.55;
  resize: vertical;
  outline: none;
  transition: border-color 0.18s;
}

.feedback-textarea:focus {
  border-color: var(--md-sys-color-primary);
}

.feedback-counter {
  justify-self: end;
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.feedback-error {
  margin: 0;
  font-size: 12px;
  color: var(--md-sys-color-error);
}
</style>
