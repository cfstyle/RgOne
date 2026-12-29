<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  Copy,
  ExternalLink,
  Pencil,
  QrCode,
  RefreshCw,
  RotateCcw,
  Search,
  Send,
  ShieldOff,
  Trash2,
} from 'lucide-vue-next'
import { MdButton, MdCard, MdSelect, useToast, type SelectOption } from '@/components/m3'
import {
  buildShareCopyText,
  deleteShare,
  listMyShares,
  submitShareToCase,
  updateShare,
  type ShareSummary,
} from '@/api/shares'
import { copyToClipboard } from '@/utils/clipboard'
import ShareEditModal from './ShareEditModal.vue'
import ShareQrModal from '@/components/share/ShareQrModal.vue'

defineProps<{ embed?: boolean }>()

const PAGE_SIZE = 20

const toast = useToast()
const loading = ref(false)
const loadingMore = ref(false)
const items = ref<ShareSummary[]>([])
const page = ref(1)
const total = ref(0)
const keyword = ref('')
const statusFilter = ref<'all' | 'active' | 'revoked'>('all')
const editingItem = ref<ShareSummary | null>(null)
const submittingCode = ref<string | null>(null)
const qrTarget = ref<{ url: string; title: string } | null>(null)
const qrModalOpen = computed({
  get: () => Boolean(qrTarget.value),
  set: (val: boolean) => {
    if (!val) qrTarget.value = null
  },
})

const hasMore = computed(() => items.value.length < total.value)

const statusOptions: SelectOption[] = [
  { label: '全部状态', value: 'all' },
  { label: '有效中', value: 'active' },
  { label: '已撤销', value: 'revoked' },
]

async function fetchPage(targetPage: number, append: boolean) {
  if (append) {
    loadingMore.value = true
  } else {
    loading.value = true
  }
  try {
    const res = await listMyShares({
      q: keyword.value,
      status: statusFilter.value,
      page: targetPage,
      page_size: PAGE_SIZE,
    })
    total.value = res.total
    page.value = res.page
    if (append) {
      const seen = new Set(items.value.map(item => item.short_code))
      const incoming = res.items.filter(item => !seen.has(item.short_code))
      items.value = [...items.value, ...incoming]
    } else {
      items.value = res.items
    }
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : '加载我的分享失败')
  } finally {
    loading.value = false
    loadingMore.value = false
  }
}

async function refresh() {
  page.value = 1
  await fetchPage(1, false)
}

async function loadMore() {
  if (loading.value || loadingMore.value || !hasMore.value) return
  await fetchPage(page.value + 1, true)
}

async function handleCopy(item: ShareSummary) {
  await copyToClipboard(buildShareCopyText(item.title, item.share_url))
  toast.success('短链分享语已复制')
}

async function toggleRevoke(item: ShareSummary) {
  try {
    await updateShare(item.short_code, { is_revoked: !item.is_revoked })
    toast.success(item.is_revoked ? '已恢复该分享' : '已一键撤销该分享')
    await refresh()
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : '操作失败')
  }
}

async function handleDelete(item: ShareSummary) {
  if (typeof window !== 'undefined' && !window.confirm(`确认永久删除分享「${item.title}」吗？`)) {
    return
  }
  try {
    await deleteShare(item.short_code)
    toast.success('分享已删除')
    await refresh()
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : '删除失败')
  }
}

async function handleSubmitCase(item: ShareSummary) {
  if (submittingCode.value) return
  submittingCode.value = item.short_code
  try {
    await submitShareToCase(item.short_code)
    toast.success('已投稿至案例中心，待管理员审核后发布')
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : '投稿失败')
  } finally {
    submittingCode.value = null
  }
}

function formatDate(iso: string | null) {
  if (!iso) return '永久'
  return new Date(iso).toLocaleString('zh-CN', { hour12: false })
}

defineExpose({ refresh })

onMounted(() => {
  void refresh()
})
</script>

<template>
  <section class="shares-pane">
    <div class="shares-toolbar">
      <div class="search-wrap">
        <Search :size="14" class="search-icon" />
        <input
          v-model="keyword"
          type="search"
          class="search-input"
          placeholder="搜索分享标题或说明…"
          @keyup.enter="refresh"
        />
      </div>
      <div class="filter-wrap">
        <MdSelect v-model="statusFilter" :options="statusOptions" @update:model-value="refresh" />
        <MdButton variant="tonal" size="sm" :disabled="loading" @click="refresh">
          <RefreshCw :size="13" :class="{ 'spin-icon': loading }" />
          <span>刷新</span>
        </MdButton>
      </div>
    </div>

    <div v-if="loading && !items.length" class="empty-box">正在加载历史分享…</div>
    <div v-else-if="!items.length" class="empty-box">
      暂无分享记录。在 DeepSeek Harness 对话回复下方点击「分享成果」，即可一键生成短链与长图。
    </div>

    <div v-else class="share-list">
      <MdCard v-for="item in items" :key="item.short_code" variant="outlined" class="share-item-card">
        <div class="item-top">
          <div class="item-main">
            <div class="item-title-row">
              <strong class="item-title">{{ item.title }}</strong>
              <span :class="['status-badge', item.is_revoked ? 'revoked' : item.is_expired ? 'expired' : 'active']">
                {{ item.is_revoked ? '已撤销' : item.is_expired ? '已过期' : '有效' }}
              </span>
              <span class="scope-badge">
                {{ item.access_scope === 'login' ? '仅登录' : '行内免登' }}
              </span>
            </div>
            <p v-if="item.description" class="item-desc">{{ item.description }}</p>
            <div class="item-meta tabular-nums">
              <span>创建于 {{ formatDate(item.created_at) }}</span>
              <span>有效期：{{ formatDate(item.expires_at) }}</span>
              <span>浏览 {{ item.view_count }} · 赞 {{ item.like_count }}</span>
            </div>
          </div>

          <div class="item-actions">
            <button type="button" class="act-btn primary" @click="handleCopy(item)">
              <Copy :size="13" />
              <span>复制短链</span>
            </button>
            <button
              type="button"
              class="act-btn"
              @click="qrTarget = { url: item.external_share_url || item.share_url, title: item.title }"
            >
              <QrCode :size="13" />
              <span>二维码</span>
            </button>
            <a :href="`/s/${item.short_code}`" target="_blank" rel="noopener noreferrer" class="act-btn">
              <ExternalLink :size="13" />
              <span>查看</span>
            </a>
            <button
              type="button"
              class="act-btn"
              :disabled="item.is_revoked || Boolean(item.is_expired) || submittingCode === item.short_code"
              @click="handleSubmitCase(item)"
            >
              <Send :size="13" />
              <span>{{ submittingCode === item.short_code ? '投稿中…' : '投稿' }}</span>
            </button>
            <button type="button" class="act-btn" @click="editingItem = item">
              <Pencil :size="13" />
              <span>编辑</span>
            </button>
            <button type="button" class="act-btn" @click="toggleRevoke(item)">
              <RotateCcw v-if="item.is_revoked" :size="13" />
              <ShieldOff v-else :size="13" />
              <span>{{ item.is_revoked ? '恢复' : '撤销' }}</span>
            </button>
            <button type="button" class="act-btn danger" @click="handleDelete(item)">
              <Trash2 :size="13" />
              <span>删除</span>
            </button>
          </div>
        </div>
      </MdCard>
    </div>

    <div v-if="total > 0" class="load-more-bar">
      <MdButton
        v-if="hasMore"
        variant="tonal"
        size="sm"
        :disabled="loading || loadingMore"
        @click="loadMore"
      >
        <span class="tabular-nums">
          {{ loadingMore ? '加载中…' : `加载更多（已显示 ${items.length} / 共 ${total} 条）` }}
        </span>
      </MdButton>
      <span v-else class="all-loaded-tip tabular-nums">已显示全部 {{ total }} 条</span>
    </div>

    <ShareEditModal :item="editingItem" @close="editingItem = null" @saved="refresh" />
    <ShareQrModal
      v-model="qrModalOpen"
      :url="qrTarget?.url || ''"
      :title="qrTarget?.title || ''"
    />
  </section>
</template>

<style scoped>
.shares-pane {
  display: grid;
  gap: 14px;
}

.shares-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.search-wrap {
  position: relative;
  flex: 1 1 220px;
  max-width: 340px;
}

.search-icon {
  position: absolute;
  left: 10px;
  top: 50%;
  transform: translateY(-50%);
  color: var(--md-sys-color-on-surface-variant);
}

.search-input {
  width: 100%;
  padding: 7px 10px 7px 30px;
  border-radius: var(--md-sys-shape-corner-full);
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface-container-lowest);
  color: var(--md-sys-color-on-surface);
  font: inherit;
  font-size: 13px;
}

.filter-wrap {
  display: flex;
  align-items: center;
  gap: 8px;
}

.empty-box {
  padding: 36px 20px;
  text-align: center;
  border-radius: 14px;
  border: 1px dashed var(--md-sys-color-outline-variant);
  color: var(--md-sys-color-on-surface-variant);
  font-size: 13px;
}

.share-list {
  display: grid;
  gap: 10px;
}

.share-item-card {
  --md-card-padding: 14px 16px;
}

.item-top {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 12px;
}

.item-main {
  flex: 1 1 280px;
  min-width: 0;
  display: grid;
  gap: 6px;
}

.item-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.item-title {
  font-size: 14px;
  font-weight: 650;
}

.status-badge,
.scope-badge {
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
}

.status-badge.active {
  background: var(--sys-status-success-bg);
  color: var(--sys-status-success-text);
}

.status-badge.revoked,
.status-badge.expired {
  background: var(--md-sys-color-error-container);
  color: var(--md-sys-color-on-error-container);
}

.scope-badge {
  background: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface-variant);
}

.item-desc {
  margin: 0;
  font-size: 12.5px;
  color: var(--md-sys-color-on-surface-variant);
}

.item-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  font-size: 11.5px;
  color: var(--md-sys-color-on-surface-variant);
}

.item-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.act-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 5px 10px;
  border-radius: 999px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface-container-lowest);
  color: var(--md-sys-color-on-surface);
  font-size: 12px;
  text-decoration: none;
  cursor: pointer;
}

.act-btn.primary {
  border-color: transparent;
  background: var(--md-sys-color-primary);
  color: var(--md-sys-color-on-primary);
}

.act-btn.danger {
  color: var(--md-sys-color-error);
}

.act-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.spin-icon {
  animation: wb-spin 1s linear infinite;
}

.load-more-bar {
  display: flex;
  justify-content: center;
  padding-top: 4px;
}

.all-loaded-tip {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

@keyframes wb-spin {
  to { transform: rotate(360deg); }
}

@media (max-width: 720px) {
  .shares-pane {
    overflow-x: hidden;
    min-width: 0;
    max-width: 100%;
  }

  .share-list {
    grid-template-columns: minmax(0, 1fr);
  }

  .item-top {
    flex-direction: column;
    align-items: stretch;
  }

  .item-main {
    flex: 1 1 auto;
  }

  .item-actions {
    width: 100%;
    flex-wrap: wrap;
  }
}
</style>
