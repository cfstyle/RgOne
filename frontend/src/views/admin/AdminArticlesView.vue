<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  CheckCircle2,
  Edit2,
  Image as ImageIcon,
  Pin,
  Plus,
  Trash2,
  XCircle,
} from 'lucide-vue-next'
import { AdaptiveModal, MdButton, MdInput, MdSelect, MdSwitch, useToast, type SelectOption } from '@/components/m3'
import { api } from '@/api'
import { formatBeijingTime } from '@/utils/datetime'

const toast = useToast()

const articleCategoryOptions: SelectOption[] = [
  { label: '入门指南', value: '入门指南' },
  { label: '提效秘籍', value: '提效秘籍' },
  { label: '代码实践', value: '代码实践' },
  { label: '风控合规', value: '风控合规' },
  { label: '实战案例', value: '实战案例' },
]

export interface ArticleItem {
  id: number
  title: string
  category: string
  summary: string
  author_emp_no?: string | null
  author_name: string
  content_md: string
  view_count?: number
  is_pinned?: boolean
  is_published?: boolean
  review_status?: 'pending' | 'published' | 'rejected' | string
  review_comment?: string | null
  created_at?: string
  updated_at?: string
}

const articles = ref<ArticleItem[]>([])
const loading = ref(false)
const reviewFilter = ref<'all' | 'pending' | 'published' | 'rejected'>('all')
const pendingCount = ref(0)

const showEditorModal = ref(false)
const isEditing = ref(false)
const editorForm = ref<ArticleItem>({
  id: 0,
  title: '',
  category: '代码实践',
  summary: '',
  author_name: 'AI 赋能工作组',
  content_md: '',
  is_pinned: false,
  is_published: true,
})

const deletingArticle = ref<ArticleItem | null>(null)
const rejectingArticle = ref<ArticleItem | null>(null)
const rejectComment = ref('')
const busy = ref(false)

const imageInputRef = ref<HTMLInputElement | null>(null)
const uploadingImg = ref(false)

function reviewLabel(art: ArticleItem): { text: string; tone: 'success' | 'warning' | 'danger' | 'neutral' } {
  if (art.review_status === 'pending') return { text: '待审核', tone: 'warning' }
  if (art.review_status === 'rejected') return { text: '已驳回', tone: 'danger' }
  if (!art.is_published) return { text: '草稿', tone: 'neutral' }
  return { text: '已发布', tone: 'success' }
}

async function loadArticles() {
  loading.value = true
  try {
    const res = await api.getAdminArticles(1, undefined, reviewFilter.value) as {
      items?: ArticleItem[]
      pending_count?: number
    }
    articles.value = res.items || []
    pendingCount.value = res.pending_count ?? 0
  } catch (e: unknown) {
    toast.error(e instanceof Error ? e.message : '加载文章失败')
  } finally {
    loading.value = false
  }
}

function setFilter(next: 'all' | 'pending' | 'published' | 'rejected') {
  reviewFilter.value = next
  void loadArticles()
}

function openCreateModal() {
  isEditing.value = false
  editorForm.value = {
    id: 0,
    title: '',
    category: '代码实践',
    summary: '',
    author_name: 'AI 赋能工作组',
    content_md: '# 实践标题\n\n## 背景与场景\n\n简要介绍金融场景。\n\n## 实施步骤\n\n1. 第一步\n2. 第二步\n\n## 提示词与代码\n\n```python\n# 核心代码\n```',
    is_pinned: false,
    is_published: true,
  }
  showEditorModal.value = true
}

async function openEditModal(art: ArticleItem) {
  isEditing.value = true
  try {
    const full = await api.getAdminArticleDetail(art.id) as { data?: ArticleItem }
    const d = (full.data || art) as ArticleItem
    editorForm.value = {
      id: d.id,
      title: d.title,
      category: d.category,
      summary: d.summary || '',
      author_name: d.author_name,
      content_md: d.content_md,
      is_pinned: Boolean(d.is_pinned),
      is_published: Boolean(d.is_published),
    }
    showEditorModal.value = true
  } catch (e: unknown) {
    toast.error(e instanceof Error ? e.message : '获取文章详情失败')
  }
}

async function handleSaveArticle() {
  if (!editorForm.value.title.trim() || !editorForm.value.content_md.trim()) {
    toast.warning('请填写文章标题与 Markdown 正文')
    return
  }
  busy.value = true
  try {
    if (isEditing.value) {
      await api.updateArticle(editorForm.value.id, editorForm.value as unknown as Record<string, unknown>)
    } else {
      await api.createArticle(editorForm.value as unknown as Record<string, unknown>)
    }
    showEditorModal.value = false
    toast.success('文章已保存')
    window.dispatchEvent(new CustomEvent('rgone:admin-badges-refresh'))
    await loadArticles()
  } catch (e: unknown) {
    toast.error(e instanceof Error ? e.message : '保存失败')
  } finally {
    busy.value = false
  }
}

async function approveArticle(art: ArticleItem) {
  if (busy.value) return
  busy.value = true
  try {
    await api.reviewAdminArticle(art.id, { action: 'approve' })
    toast.success(`已通过并发布《${art.title}》`)
    window.dispatchEvent(new CustomEvent('rgone:admin-badges-refresh'))
    await loadArticles()
  } catch (e: unknown) {
    toast.error(e instanceof Error ? e.message : '审核发布失败')
  } finally {
    busy.value = false
  }
}

function openRejectModal(art: ArticleItem) {
  rejectingArticle.value = art
  rejectComment.value = ''
}

async function confirmReject() {
  if (!rejectingArticle.value || busy.value) return
  busy.value = true
  try {
    await api.reviewAdminArticle(rejectingArticle.value.id, {
      action: 'reject',
      comment: rejectComment.value.trim() || undefined,
    })
    toast.success(`已驳回《${rejectingArticle.value.title}》`)
    rejectingArticle.value = null
    window.dispatchEvent(new CustomEvent('rgone:admin-badges-refresh'))
    await loadArticles()
  } catch (e: unknown) {
    toast.error(e instanceof Error ? e.message : '驳回失败')
  } finally {
    busy.value = false
  }
}

async function confirmDeleteArticle() {
  if (!deletingArticle.value || busy.value) return
  busy.value = true
  try {
    await api.deleteArticle(deletingArticle.value.id)
    toast.success('文章已删除')
    deletingArticle.value = null
    window.dispatchEvent(new CustomEvent('rgone:admin-badges-refresh'))
    await loadArticles()
  } catch (e: unknown) {
    toast.error(e instanceof Error ? e.message : '删除失败')
  } finally {
    busy.value = false
  }
}

function triggerUploadImage() {
  imageInputRef.value?.click()
}

async function handleImageSelected(e: Event) {
  const target = e.target as HTMLInputElement
  const file = target.files?.[0]
  if (!file) return

  uploadingImg.value = true
  const fd = new FormData()
  fd.append('file', file)

  try {
    const res = await api.uploadArticleImage(fd) as { url: string; original_filename?: string }
    const mdSnippet = `\n\n![${res.original_filename || 'image'}](${res.url})\n\n`
    editorForm.value.content_md += mdSnippet
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : '图片上传失败')
  } finally {
    uploadingImg.value = false
    if (imageInputRef.value) imageInputRef.value.value = ''
  }
}

onMounted(() => {
  void loadArticles()
})
</script>

<template>
  <div class="admin-articles-view">
    <div class="page-top-bar">
      <div>
        <h2 class="page-title">案例广场与实践文章管理</h2>
        <p class="page-desc">发布最佳实践经验文章，审核员工通过 DSH 对话投稿的案例内容</p>
      </div>

      <div class="top-actions">
        <div class="review-filters" role="group" aria-label="审核状态筛选">
          <button
            type="button"
            class="filter-pill md-state-layer"
            :class="{ 'is-active': reviewFilter === 'all' }"
            @click="setFilter('all')"
          >
            全部
          </button>
          <button
            type="button"
            class="filter-pill md-state-layer"
            :class="{ 'is-active': reviewFilter === 'pending' }"
            @click="setFilter('pending')"
          >
            待审核 ({{ pendingCount }})
          </button>
          <button
            type="button"
            class="filter-pill md-state-layer"
            :class="{ 'is-active': reviewFilter === 'published' }"
            @click="setFilter('published')"
          >
            已发布
          </button>
          <button
            type="button"
            class="filter-pill md-state-layer"
            :class="{ 'is-active': reviewFilter === 'rejected' }"
            @click="setFilter('rejected')"
          >
            已驳回
          </button>
        </div>

        <MdButton @click="openCreateModal">
          <template #icon><Plus :size="16" /></template>
          发布新文章
        </MdButton>
      </div>
    </div>

    <div class="table-card">
      <table class="m3-admin-table">
        <thead>
          <tr>
            <th>文章标题</th>
            <th>分类</th>
            <th>作者</th>
            <th>阅读量</th>
            <th>置顶状态</th>
            <th>发布状态</th>
            <th>提交时间</th>
            <th style="text-align: right">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="loading && articles.length === 0">
            <td colspan="8" class="empty-cell">正在加载案例文章…</td>
          </tr>
          <tr v-else-if="articles.length === 0">
            <td colspan="8" class="empty-cell">暂无匹配的案例文章</td>
          </tr>
          <tr v-for="art in articles" :key="art.id">
            <td>
              <div class="title-cell">
                <span class="font-bold">{{ art.title }}</span>
                <small v-if="art.review_comment" class="review-note">审核备注：{{ art.review_comment }}</small>
              </div>
            </td>
            <td>
              <span class="cat-pill">{{ art.category }}</span>
            </td>
            <td>
              <span>{{ art.author_name }}</span>
              <small v-if="art.author_emp_no" class="emp-no-tag tabular-nums"> ({{ art.author_emp_no }})</small>
            </td>
            <td class="tabular-nums">{{ art.view_count }} 次</td>
            <td>
              <span v-if="art.is_pinned" class="pinned-tag">
                <Pin :size="11" /> 置顶
              </span>
              <span v-else class="text-muted">普通</span>
            </td>
            <td>
              <span :class="['status-pill', reviewLabel(art).tone]">
                {{ reviewLabel(art).text }}
              </span>
            </td>
            <td class="time-cell tabular-nums">{{ formatBeijingTime(art.created_at) }}</td>
            <td style="text-align: right">
              <div class="row-actions">
                <MdButton
                  v-if="art.review_status === 'pending'"
                  variant="tonal"
                  class="compact-op-btn"
                  :disabled="busy"
                  @click="approveArticle(art)"
                >
                  <template #icon><CheckCircle2 :size="14" /></template>
                  通过发布
                </MdButton>
                <MdButton
                  v-if="art.review_status === 'pending'"
                  variant="outlined"
                  class="compact-op-btn"
                  :disabled="busy"
                  @click="openRejectModal(art)"
                >
                  <template #icon><XCircle :size="14" /></template>
                  驳回
                </MdButton>
                <button type="button" class="row-btn md-state-layer" aria-label="编辑" @click="openEditModal(art)">
                  <Edit2 :size="14" />
                </button>
                <button type="button" class="row-btn danger md-state-layer" aria-label="删除" @click="deletingArticle = art">
                  <Trash2 :size="14" />
                </button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <AdaptiveModal
      :model-value="showEditorModal"
      :title="isEditing ? '编辑案例文章' : '撰写新案例文章'"
      max-width="840px"
      @update:model-value="!busy && (showEditorModal = $event)"
    >
      <div class="editor-modal-form">
        <div class="form-row">
          <div class="f-group" style="flex: 2">
            <label class="f-label">文章标题 *</label>
            <MdInput v-model="editorForm.title" placeholder="输入鲜明的标题" :disabled="busy" />
          </div>
          <div class="f-group" style="flex: 1">
            <label class="f-label">所属分类</label>
            <MdSelect v-model="editorForm.category" :options="articleCategoryOptions" :disabled="busy" style="width: 100%" />
          </div>
        </div>

        <div class="form-row">
          <div class="f-group" style="flex: 1">
            <label class="f-label">作者署名</label>
            <MdInput v-model="editorForm.author_name" :disabled="busy" />
          </div>
          <div class="f-group checkbox-row" style="flex: 1">
            <label class="cb-label">
              <MdSwitch
                :model-value="Boolean(editorForm.is_pinned)"
                :disabled="busy"
                @update:model-value="(val) => (editorForm.is_pinned = val)"
              />
              <span>置顶推荐</span>
            </label>
            <label class="cb-label">
              <MdSwitch
                :model-value="Boolean(editorForm.is_published)"
                :disabled="busy"
                @update:model-value="(val) => (editorForm.is_published = val)"
              />
              <span>正式发布</span>
            </label>
          </div>
        </div>

        <div class="f-group">
          <label class="f-label">文章简要摘要 (可选)</label>
          <MdInput v-model="editorForm.summary" placeholder="1-2句话概述亮点" :disabled="busy" />
        </div>

        <div class="md-editor-wrap">
          <div class="md-toolbar">
            <span class="md-tip">Markdown 正文编辑区</span>
            <button type="button" class="img-upload-btn md-state-layer" @click="triggerUploadImage">
              <ImageIcon :size="14" />
              <span>{{ uploadingImg ? '正在上传图片...' : '插入本地配图' }}</span>
            </button>
            <input
              ref="imageInputRef"
              type="file"
              accept="image/*"
              style="display: none"
              @change="handleImageSelected"
            />
          </div>
          <textarea
            v-model="editorForm.content_md"
            class="m3-textarea"
            rows="12"
            :disabled="busy"
            placeholder="支持标准 Markdown 语法排版..."
          />
        </div>
      </div>

      <template #actions>
        <MdButton variant="text" :disabled="busy" @click="showEditorModal = false">取消</MdButton>
        <MdButton variant="filled" :disabled="busy" @click="handleSaveArticle">
          {{ busy ? '保存中…' : '保存文章' }}
        </MdButton>
      </template>
    </AdaptiveModal>

    <AdaptiveModal
      :model-value="!!rejectingArticle"
      title="驳回投稿"
      max-width="460px"
      @update:model-value="!busy && !$event && (rejectingArticle = null)"
    >
      <div class="reject-form">
        <p>确定驳回《{{ rejectingArticle?.title }}》？可填写退回修改建议：</p>
        <textarea
          v-model="rejectComment"
          class="reject-textarea"
          rows="3"
          maxlength="1000"
          :disabled="busy"
          placeholder="填写驳回原因或补充建议（可选）"
        />
      </div>
      <template #actions>
        <MdButton variant="text" :disabled="busy" @click="rejectingArticle = null">取消</MdButton>
        <MdButton :disabled="busy" @click="confirmReject">{{ busy ? '处理中…' : '确认驳回' }}</MdButton>
      </template>
    </AdaptiveModal>

    <AdaptiveModal
      :model-value="!!deletingArticle"
      title="删除文章"
      max-width="420px"
      @update:model-value="!busy && !$event && (deletingArticle = null)"
    >
      <p>确定要删除文章《{{ deletingArticle?.title }}》吗？</p>
      <template #actions>
        <MdButton variant="text" :disabled="busy" @click="deletingArticle = null">取消</MdButton>
        <MdButton :disabled="busy" @click="confirmDeleteArticle">{{ busy ? '删除中…' : '删除' }}</MdButton>
      </template>
    </AdaptiveModal>
  </div>
</template>

<style scoped>
.admin-articles-view {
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
  margin: 0;
  font-size: 20px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.page-desc {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.top-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.review-filters {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.filter-pill {
  appearance: none;
  padding: 6px 12px;
  border-radius: var(--md-sys-shape-corner-full);
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface-container-low);
  color: var(--md-sys-color-on-surface-variant);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
}

.filter-pill.is-active {
  background: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
  border-color: transparent;
  font-weight: 600;
}

.table-card {
  background-color: var(--md-sys-color-surface-container-lowest);
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: 16px;
  overflow-x: auto;
}

.m3-admin-table {
  width: 100%;
  border-collapse: collapse;
  text-align: left;
  font-size: 13px;
}

.m3-admin-table th {
  padding: 12px 14px;
  background-color: var(--md-sys-color-surface-container-low);
  font-weight: 600;
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
  white-space: nowrap;
}

.m3-admin-table td {
  padding: 12px 14px;
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
  color: var(--md-sys-color-on-surface);
}

.title-cell {
  display: grid;
  gap: 3px;
}

.review-note {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.font-bold { font-weight: 600; }
.time-cell { font-size: 12px; color: var(--md-sys-color-on-surface-variant); white-space: nowrap; }
.text-muted { color: var(--md-sys-color-on-surface-variant); font-size: 12px; }
.emp-no-tag { font-size: 12px; color: var(--md-sys-color-on-surface-variant); }

.cat-pill {
  display: inline-flex;
  align-items: center;
  font-size: 11px;
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface);
  white-space: nowrap;
}

.pinned-tag {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 11px;
  font-weight: 500;
  color: var(--sys-status-warning-text);
  background-color: var(--sys-status-warning-bg);
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  white-space: nowrap;
}

.row-actions {
  display: inline-flex;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
}

.compact-op-btn {
  height: 30px;
  padding: 0 10px;
  font-size: 12px;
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

.row-btn:hover { background-color: var(--md-sys-color-surface-container-highest); }
.row-btn.danger:hover { color: var(--md-sys-color-error); }

.empty-cell {
  text-align: center;
  padding: 40px;
  color: var(--md-sys-color-on-surface-variant);
}

.editor-modal-form {
  padding: 4px 0;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.form-row {
  display: flex;
  gap: 14px;
  align-items: flex-end;
}

.checkbox-row {
  display: flex;
  gap: 16px;
  padding-bottom: 8px;
}

.cb-label {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  cursor: pointer;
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

.md-editor-wrap {
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: var(--md-sys-shape-corner-small);
  overflow: hidden;
}

.md-toolbar {
  padding: 8px 12px;
  background-color: var(--md-sys-color-surface-container);
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.md-tip {
  font-size: 12px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface-variant);
}

.img-upload-btn {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-primary);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.m3-textarea {
  width: 100%;
  padding: 12px;
  border: none;
  background-color: var(--md-sys-color-surface-container-low);
  color: var(--md-sys-color-on-surface);
  font-family: monospace;
  font-size: 13px;
  line-height: 1.6;
  outline: none;
  resize: vertical;
}

.reject-form {
  display: grid;
  gap: 10px;
}

.reject-form p {
  margin: 0;
  font-size: 13px;
}

.reject-textarea {
  width: 100%;
  padding: 10px 12px;
  border-radius: var(--md-sys-shape-corner-small);
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface);
  font-family: inherit;
  font-size: 13px;
  outline: none;
  resize: vertical;
}
</style>
