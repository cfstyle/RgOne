<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ImageDown, Link2, RotateCcw, Send, Sparkles } from 'lucide-vue-next'
import { AdaptiveModal, MdButton, MdInput, MdSelect, MdSwitch, useToast, type SelectOption } from '@/components/m3'
import {
  buildShareCopyText,
  createShare,
  polishShareDraft,
  submitShareToCase,
  type ShareAccessScope,
  type ShareDraft,
  type ShareSummary,
} from '@/api/shares'
import { useAuthStore } from '@/stores/auth'
import { copyToClipboard } from '@/utils/clipboard'
import { exportElementToLongPng } from '@/utils/shareExport'
import '@/styles/shareCard.css'
import ShareRichContent from './ShareRichContent.vue'

const props = defineProps<{
  modelValue: boolean
  draft: ShareDraft | null
}>()

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  created: [item: ShareSummary]
}>()

const auth = useAuthStore()
const toast = useToast()

const title = ref('')
const description = ref('')
const accessScope = ref<ShareAccessScope>('intranet')
const expiryPreset = ref<'never' | '7d' | '30d'>('never')
const showQuestion = ref(true)
const polishing = ref(false)
const polished = ref(false)
const polishedMarkdown = ref('')
const descriptionEdited = ref(false)
const prePolishTitle = ref('')
const prePolishDescription = ref('')
const submitting = ref(false)
const submittingCase = ref(false)
const exporting = ref(false)
const previewRef = ref<HTMLElement | null>(null)

const scopeOptions: SelectOption[] = [
  { label: '行内免登只读（推荐）', value: 'intranet' },
  { label: '仅限登录员工可见', value: 'login' },
]

const expiryOptions: SelectOption[] = [
  { label: '永久有效', value: 'never' },
  { label: '7 天后过期', value: '7d' },
  { label: '30 天后过期', value: '30d' },
]

function deriveTitle(draft: ShareDraft | null): string {
  if (!draft) return ''
  if (draft.suggested_title?.trim()) return draft.suggested_title.trim().slice(0, 128)
  const qLine = draft.question?.split(/\r?\n/)[0]?.trim()
  if (qLine) return qLine.slice(0, 80)
  const mdLine = draft.markdown?.split(/\r?\n/).find(l => l.trim())?.replace(/^[#*>\s]+/, '').trim()
  if (mdLine) return mdLine.slice(0, 80)
  return draft.charts?.[0]?.title || 'AI 分析成果'
}

watch(
  () => [props.modelValue, props.draft] as const,
  ([open, d]) => {
    if (open && d) {
      title.value = deriveTitle(d)
      description.value = ''
      accessScope.value = 'intranet'
      expiryPreset.value = 'never'
      showQuestion.value = true
      polishing.value = false
      polished.value = false
      polishedMarkdown.value = ''
      descriptionEdited.value = false
      prePolishTitle.value = ''
      prePolishDescription.value = ''
    }
  },
  { immediate: true }
)

const todayLabel = computed(() => new Date().toISOString().slice(0, 10))

function computeExpiresAt(): string | null {
  if (expiryPreset.value === 'never') return null
  const days = expiryPreset.value === '7d' ? 7 : 30
  return new Date(Date.now() + days * 86_400_000).toISOString()
}

const effectiveMarkdown = computed(() => (polished.value ? polishedMarkdown.value : (props.draft?.markdown || '')))
const busy = computed(() => submitting.value || submittingCase.value || exporting.value || polishing.value)

async function createCurrentSnapshot(cleanTitle: string): Promise<ShareSummary> {
  if (!props.draft) throw new Error('分享内容为空')
  return createShare({
    title: cleanTitle,
    description: description.value.trim(),
    payload: {
      question: showQuestion.value ? (props.draft.question || '') : '',
      markdown: effectiveMarkdown.value,
      charts: props.draft.charts || [],
      used_services: props.draft.used_services || [],
    },
    access_scope: accessScope.value,
    expires_at: computeExpiresAt(),
  })
}

async function handlePolish() {
  if (!props.draft || busy.value) return
  const rawMd = (props.draft.markdown || '').trim()
  if (!rawMd) {
    toast.warning('当前没有可供排版总结的正文内容')
    return
  }
  if (!polished.value) {
    prePolishTitle.value = title.value
    prePolishDescription.value = description.value
  }
  polishing.value = true
  try {
    const res = await polishShareDraft({
      question: props.draft.question || '',
      markdown: rawMd,
      title: title.value.trim(),
      chart_ids: (props.draft.charts || []).map(c => c.id),
    })
    polishedMarkdown.value = res.markdown
    polished.value = true
    if (res.title?.trim()) {
      title.value = res.title.trim()
    }
    if (!descriptionEdited.value && res.description?.trim()) {
      description.value = res.description.trim()
    }
    toast.success('已完成 AI 智能排版总结')
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : 'AI 排版总结失败')
  } finally {
    polishing.value = false
  }
}

function handleRestoreOriginal() {
  if (busy.value) return
  polished.value = false
  polishedMarkdown.value = ''
  if (prePolishTitle.value) {
    title.value = prePolishTitle.value
  }
  if (!descriptionEdited.value) {
    description.value = prePolishDescription.value
  }
  toast.info('已还原为原始对话内容')
}

async function handleCreateAndCopy() {
  if (!props.draft || busy.value) return
  const cleanTitle = title.value.trim()
  if (!cleanTitle) {
    toast.warning('请填写分享标题')
    return
  }
  submitting.value = true
  try {
    const created = await createCurrentSnapshot(cleanTitle)
    await copyToClipboard(buildShareCopyText(created.title, created.share_url))
    toast.success(`短链已生成并复制：${created.share_url}`)
    emit('created', created)
    emit('update:modelValue', false)
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : '创建分享失败')
  } finally {
    submitting.value = false
  }
}

async function handleSubmitToCase() {
  if (!props.draft || busy.value) return
  const cleanTitle = title.value.trim()
  if (!cleanTitle) {
    toast.warning('请填写分享标题')
    return
  }
  submittingCase.value = true
  try {
    const created = await createCurrentSnapshot(cleanTitle)
    await submitShareToCase(created.short_code)
    toast.success('已投稿至案例中心，待管理员审核后发布')
    emit('created', created)
    emit('update:modelValue', false)
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : '投稿失败')
  } finally {
    submittingCase.value = false
  }
}

async function handleExportLongPng() {
  if (!previewRef.value) return
  exporting.value = true
  try {
    const safeName = (title.value.trim() || 'ai-share').replace(/[<>:"/\\|?*]/g, '_').slice(0, 64)
    const outcome = await exportElementToLongPng(previewRef.value, {
      filename: `${safeName}.png`,
      copyToClipboardFirst: true,
    })
    toast.success(outcome === 'copied' ? '高清长图已复制到剪贴板' : '已自动下载高清长图 PNG')
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : '长图导出失败')
  } finally {
    exporting.value = false
  }
}
</script>

<template>
  <AdaptiveModal
    :model-value="modelValue"
    title="分享 AI 分析成果"
    description="一键生成行内可交互短链或 2 倍高清长图，让同事直达分析结论"
    max-width="1080px"
    @update:model-value="val => !busy && emit('update:modelValue', val)"
  >
    <div v-if="draft" class="composer-grid">
      <div class="composer-form">
        <label class="field-block">
          <span class="field-label">分享标题 *</span>
          <MdInput v-model="title" size="sm" :maxlength="128" placeholder="请输入简洁醒目的标题" />
        </label>

        <label class="field-block">
          <span class="field-label">简要说明（选填）</span>
          <textarea
            v-model="description"
            class="desc-textarea"
            rows="3"
            maxlength="500"
            placeholder="补充分析背景、口径说明或结论导读…"
            @input="descriptionEdited = true"
          />
        </label>

        <div class="polish-bar">
          <MdButton
            variant="tonal"
            size="sm"
            :disabled="busy || !(draft.markdown || '').trim()"
            @click="handlePolish"
          >
            <Sparkles :size="14" />
            <span>{{ polishing ? 'AI 排版总结中…' : 'AI 智能排版总结' }}</span>
          </MdButton>
          <MdButton
            v-if="polished"
            variant="text"
            size="sm"
            :disabled="busy"
            @click="handleRestoreOriginal"
          >
            <RotateCcw :size="13" />
            <span>还原原文</span>
          </MdButton>
        </div>

        <div class="field-block">
          <span class="field-label">访问权限</span>
          <MdSelect v-model="accessScope" :options="scopeOptions" />
        </div>
        <div class="field-block">
          <span class="field-label">链接有效期</span>
          <MdSelect v-model="expiryPreset" :options="expiryOptions" />
        </div>

        <div v-if="draft.question" class="switch-row">
          <span class="field-label">显示原始提问栏</span>
          <MdSwitch v-model="showQuestion" />
        </div>

        <div v-if="draft.used_services?.length" class="services-strip">
          <span class="field-label">本轮使用的 MCP 能力</span>
          <div class="services-tags">
            <span v-for="svc in draft.used_services" :key="svc.id" class="svc-tag">{{ svc.name }}</span>
          </div>
        </div>
      </div>

      <div class="composer-preview-wrap">
        <div ref="previewRef" class="share-doc-card preview-canvas">
          <div class="share-doc-watermark preview-watermark" aria-hidden="true">
            {{ auth.empName || auth.empNo || '行内员工' }} · {{ todayLabel }}
          </div>
          <header class="preview-header">
            <div class="share-doc-badge preview-badge">
              <Sparkles :size="13" />
              <span>One工作台 · AI 分析成果</span>
            </div>
            <h3 class="preview-title">{{ title || '未命名分享' }}</h3>
            <p class="preview-meta">
              由 {{ auth.empName || auth.empNo || '同事' }} 使用 One工作台 生成 · {{ todayLabel }}
            </p>
            <p v-if="description.trim()" class="preview-desc">{{ description }}</p>
          </header>

          <div v-if="showQuestion && draft.question" class="share-doc-question preview-question">
            <span class="share-doc-q-pill">提问</span>
            <span>{{ draft.question }}</span>
          </div>

          <ShareRichContent
            :markdown="effectiveMarkdown"
            :charts="draft.charts"
            compact
            markdown-class="preview-md"
          />

          <footer class="share-doc-footer preview-footer">
            <span>由行内 One工作台 生成</span>
            <span>行内数据合规共享</span>
          </footer>
        </div>
      </div>
    </div>

    <template #actions>
      <MdButton variant="text" :disabled="busy" @click="emit('update:modelValue', false)">
        取消
      </MdButton>
      <MdButton variant="tonal" :disabled="busy || !draft" @click="handleExportLongPng">
        <ImageDown :size="15" />
        <span>{{ exporting ? '生成长图中…' : '导出高清长图' }}</span>
      </MdButton>
      <MdButton variant="outlined" :disabled="busy || !draft" @click="handleSubmitToCase">
        <Send :size="15" />
        <span>{{ submittingCase ? '投稿中…' : '投稿到案例' }}</span>
      </MdButton>
      <MdButton :disabled="busy || !draft" @click="handleCreateAndCopy">
        <Link2 :size="15" />
        <span>{{ submitting ? '生成中…' : '生成并复制短链' }}</span>
      </MdButton>
    </template>
  </AdaptiveModal>
</template>

<style scoped>
.composer-grid {
  display: grid;
  grid-template-columns: 260px 1fr;
  gap: 16px;
  align-items: start;
}

@media (max-width: 780px) {
  .composer-grid {
    grid-template-columns: 1fr;
  }
}

.composer-form {
  display: grid;
  gap: 12px;
}

.field-block {
  display: grid;
  gap: 6px;
}

.field-label {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface-variant);
}

.switch-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.polish-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.desc-textarea {
  width: 100%;
  padding: 8px 10px;
  border-radius: 10px;
  border: 1px solid var(--md-sys-color-outline);
  background: var(--md-sys-color-surface);
  color: var(--md-sys-color-on-surface);
  font: inherit;
  font-size: 13px;
  resize: vertical;
}

.services-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.svc-tag {
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 11.5px;
  background: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
}

.composer-preview-wrap {
  max-height: 62vh;
  overflow-y: auto;
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: 14px;
  background: #f8fafc;
}

.preview-canvas {
  padding: 20px;
  gap: 14px;
}

.preview-watermark {
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 22px;
}

.preview-badge {
  font-size: 11.5px;
}

.preview-title {
  margin: 6px 0 4px;
  font-size: 18px;
  font-weight: 700;
}

.preview-meta {
  margin: 0;
  font-size: 12px;
  color: #64748b;
}

.preview-desc {
  margin: 8px 0 0;
  padding: 8px 12px;
  border-radius: 8px;
  background: #f8fafc;
  font-size: 13px;
  color: #334155;
}

.preview-question {
  padding: 8px 12px;
  font-size: 13px;
}

.preview-md {
  font-size: 13.5px;
}

.preview-footer {
  font-size: 11.5px;
}
</style>
