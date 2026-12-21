<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowRight,
  Eye,
  ImageDown,
  Lock,
  Sparkles,
  ThumbsUp,
  AlertCircle,
} from 'lucide-vue-next'
import LoginModal from '@/components/LoginModal.vue'
import OneLogo from '@/components/OneLogo.vue'
import { MdButton, useToast } from '@/components/m3'
import ShareRichContent from '@/components/share/ShareRichContent.vue'
import {
  formatPrimaryDepartment,
  formatShareTimestamp,
  getPublicShare,
  likePublicShare,
  SharePublicError,
  type PublicShareDetail,
} from '@/api/shares'
import { useAuthStore } from '@/stores/auth'
import { exportElementToLongPng } from '@/utils/shareExport'
import '@/styles/shareCard.css'
import '@/styles/shareSnapshot.css'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const toast = useToast()

const code = computed(() => String(route.params.code || '').trim())
const loading = ref(true)
const detail = ref<PublicShareDetail | null>(null)
const errorState = ref<'none' | 'not_found' | 'expired' | 'login_required' | 'error'>('none')
const errorMessage = ref('')
const liked = ref(false)
const liking = ref(false)
const exporting = ref(false)
const snapshotCardRef = ref<HTMLElement | null>(null)

function syncLikedStorage() {
  try {
    liked.value = localStorage.getItem(`rgone_share_liked_${code.value}`) === '1'
  } catch {
    liked.value = false
  }
}

async function fetchSnapshot() {
  if (!code.value) return
  loading.value = true
  errorState.value = 'none'
  errorMessage.value = ''
  try {
    detail.value = await getPublicShare(code.value)
    syncLikedStorage()
  } catch (err: unknown) {
    detail.value = null
    if (err instanceof SharePublicError) {
      if (err.status === 401) {
        errorState.value = 'login_required'
        errorMessage.value = err.message
      } else if (err.status === 410) {
        errorState.value = 'expired'
        errorMessage.value = err.message
      } else if (err.status === 404) {
        errorState.value = 'not_found'
        errorMessage.value = '分享不存在或已被删除'
      } else {
        errorState.value = 'error'
        errorMessage.value = err.message
      }
    } else {
      errorState.value = 'error'
      errorMessage.value = err instanceof Error ? err.message : '加载失败'
    }
  } finally {
    loading.value = false
  }
}

async function handleLike() {
  if (!detail.value || liking.value || liked.value) return
  liking.value = true
  try {
    const res = await likePublicShare(detail.value.short_code)
    detail.value.like_count = res.like_count
    liked.value = true
    try {
      localStorage.setItem(`rgone_share_liked_${detail.value.short_code}`, '1')
    } catch {
      // Ignore storage error
    }
    toast.success('感谢点赞支持')
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : '点赞失败')
  } finally {
    liking.value = false
  }
}

async function handleExportLongImage() {
  if (!snapshotCardRef.value || !detail.value) return
  exporting.value = true
  try {
    const safeName = (detail.value.title || 'rgone-share').replace(/[<>:"/\\|?*]/g, '_').slice(0, 64)
    const outcome = await exportElementToLongPng(snapshotCardRef.value, {
      filename: `${safeName}.png`,
      copyToClipboardFirst: true,
    })
    toast.success(
      outcome === 'copied'
        ? '高清长图已复制到剪贴板'
        : outcome === 'downloaded-compressed'
          ? '已保存适配企微的高清长图'
          : '已自动下载高清长图 PNG'
    )
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : '导出长图失败')
  } finally {
    exporting.value = false
  }
}

function goUseSame() {
  const hasServices = (detail.value?.payload?.used_services?.length || 0) > 0
  router.push(hasServices ? '/capabilities' : '/quickstart')
}

const primaryDepartment = computed(() => formatPrimaryDepartment(detail.value?.department))
const formattedCreatedAt = computed(() => formatShareTimestamp(detail.value?.created_at))
const watermarkText = computed(() => {
  if (!detail.value) return ''
  const who = detail.value.emp_name || detail.value.emp_no || '行内员工'
  const datePart = (detail.value.created_at || '').slice(0, 10)
  return `${who} · ${datePart}`
})
const watermarkBgStyle = computed(() => {
  if (!watermarkText.value) return {}
  const escaped = watermarkText.value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="280" height="170"><g transform="rotate(-24 140 85)"><text x="140" y="90" text-anchor="middle" fill="rgba(15,23,42,0.055)" font-family="sans-serif" font-size="14" font-weight="600">${escaped}</text></g></svg>`
  return {
    backgroundImage: `url("data:image/svg+xml,${encodeURIComponent(svg)}")`,
  }
})

const createdMetaEls: HTMLMetaElement[] = []
const prevMetaValues = new Map<HTMLMetaElement, string>()

function stripMarkdownForMeta(md: string): string {
  if (!md) return ''
  return md
    .replace(/\[\[RGONE_CHART:[^\]]+\]\]/g, ' ')
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/`([^`]*)`/g, '$1')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/^\s{0,3}(?:#{1,6}\s*|>\s*|[-*+]\s+|\d+\.\s+)/gm, '')
    .replace(/[*_~|`]+/g, '')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 80)
}

function upsertHeadMeta(attr: 'name' | 'property', key: string, content: string) {
  if (typeof document === 'undefined') return
  let el = document.head.querySelector(`meta[${attr}="${key}"]`) as HTMLMetaElement | null
  if (!el) {
    el = document.createElement('meta')
    el.setAttribute(attr, key)
    document.head.appendChild(el)
    createdMetaEls.push(el)
  } else if (!prevMetaValues.has(el)) {
    prevMetaValues.set(el, el.getAttribute('content') || '')
  }
  el.setAttribute('content', content)
}

function applySnapshotHeadMeta(snap: PublicShareDetail) {
  if (typeof document === 'undefined') return
  const pageTitle = snap.title?.trim() || 'One工作台'
  const summary =
    snap.description?.trim()
    || stripMarkdownForMeta(snap.payload?.markdown || '')
    || 'One工作台 · AI 分析成果'
  const ogImage = typeof window !== 'undefined' ? `${window.location.origin}/share-logo.png` : '/share-logo.png'
  document.title = pageTitle
  upsertHeadMeta('name', 'description', summary)
  upsertHeadMeta('property', 'og:title', pageTitle)
  upsertHeadMeta('property', 'og:description', summary)
  upsertHeadMeta('property', 'og:image', ogImage)
}

function restoreHeadMeta() {
  if (typeof document === 'undefined') return
  document.title = 'One工作台'
  for (const el of createdMetaEls) {
    el.remove()
  }
  createdMetaEls.length = 0
  for (const [el, prev] of prevMetaValues.entries()) {
    el.setAttribute('content', prev)
  }
  prevMetaValues.clear()
}

watch(detail, val => {
  if (val) applySnapshotHeadMeta(val)
})

onBeforeUnmount(() => {
  restoreHeadMeta()
})

watch([() => auth.empToken, () => auth.adminToken], () => {
  if (errorState.value === 'login_required') {
    void fetchSnapshot()
  }
})

watch(code, () => {
  void fetchSnapshot()
})

onMounted(() => {
  void fetchSnapshot()
})
</script>

<template>
  <div class="share-page">
    <header class="share-topbar">
      <div class="topbar-inner">
        <router-link to="/" class="brand-link" aria-label="RgOne 首页">
          <div class="brand-icon"><OneLogo :size="20" /></div>
        </router-link>
        <div class="topbar-right">
          <MdButton variant="text" size="sm" @click="router.push('/')">了解 One工作台</MdButton>
        </div>
      </div>
    </header>

    <main class="share-main">
      <div v-if="loading" class="state-card">
        <div class="share-spinner" />
        <p>正在加载 AI 分析成果…</p>
      </div>

      <div v-else-if="errorState === 'login_required'" class="state-card">
        <Lock :size="32" class="state-icon" />
        <h2>需要行内员工登录后查看</h2>
        <p>{{ errorMessage || '该分享已设置为仅限行内登录员工访问。' }}</p>
        <MdButton @click="auth.openLoginModal('employee')">立即工号登录</MdButton>
      </div>

      <div v-else-if="errorState !== 'none'" class="state-card">
        <AlertCircle :size="32" class="state-icon warn" />
        <h2>{{ errorState === 'expired' ? '该分享已撤销或已过期' : '无法打开该分享' }}</h2>
        <p>{{ errorMessage }}</p>
        <MdButton variant="tonal" @click="router.push('/')">前往 One工作台首页</MdButton>
      </div>

      <template v-else-if="detail">
        <article ref="snapshotCardRef" class="share-doc-card snapshot-card">
          <div class="snapshot-watermark-bg" :style="watermarkBgStyle" aria-hidden="true" />

          <header class="snapshot-head">
            <div class="share-doc-badge head-badge">
              <Sparkles :size="13" />
              <span>One工作台 · AI 分析成果</span>
            </div>
            <h1 class="snapshot-title">{{ detail.title }}</h1>
            <div class="snapshot-author-row">
              <p class="snapshot-author">
                <strong>{{ detail.emp_name || detail.emp_no }}</strong>
                <span v-if="primaryDepartment" class="snapshot-meta-sep"> · {{ primaryDepartment }}</span>
                <span v-if="formattedCreatedAt" class="snapshot-meta-time tabular-nums"> · {{ formattedCreatedAt }}</span>
              </p>
              <div class="snapshot-head-metrics" data-export-hide>
                <span class="head-metric-chip tabular-nums" title="浏览次数">
                  <Eye :size="13" />
                  <span>{{ detail.view_count }}</span>
                </span>
                <button
                  type="button"
                  :class="['head-like-btn', 'tabular-nums', { 'is-liked': liked }]"
                  :disabled="liking || liked"
                  :aria-label="liked ? '已赞' : '点赞'"
                  @click="handleLike"
                >
                  <ThumbsUp :size="13" />
                  <span>{{ liked ? '已赞' : '赞' }} {{ detail.like_count }}</span>
                </button>
              </div>
            </div>
            <div v-if="detail.description" class="snapshot-desc">{{ detail.description }}</div>
          </header>

          <div v-if="detail.payload?.question" class="share-doc-question snapshot-question">
            <span class="share-doc-q-pill">提问</span>
            <span>{{ detail.payload.question }}</span>
          </div>

          <ShareRichContent
            :markdown="detail.payload?.markdown"
            :charts="detail.payload?.charts"
            markdown-class="snapshot-markdown"
          />

          <footer class="share-doc-footer snapshot-brand-foot">
            <span>由行内 One工作台 生成</span>
            <span>{{ detail.short_code }}</span>
          </footer>
        </article>

        <div class="snapshot-actions-bar" data-export-hide>
          <div class="metrics-left">
            <span class="metric-pill tabular-nums">
              <Eye :size="14" />
              <span>{{ detail.view_count }} 次浏览</span>
            </span>
          </div>
          <div class="actions-right">
            <MdButton
              :variant="liked ? 'filled' : 'tonal'"
              size="sm"
              :disabled="liking || liked"
              @click="handleLike"
            >
              <ThumbsUp :size="14" />
              <span class="tabular-nums">{{ liked ? '已赞' : '有帮助' }} ({{ detail.like_count }})</span>
            </MdButton>
            <MdButton variant="outlined" size="sm" :disabled="exporting" @click="handleExportLongImage">
              <ImageDown :size="14" />
              <span>{{ exporting ? '生成长图中…' : '保存为长图' }}</span>
            </MdButton>
          </div>
        </div>

        <section class="conversion-banner" data-export-hide>
          <div class="conv-left">
            <h3 class="conv-title">想自己也能一键分析、自动出图？</h3>
            <div v-if="detail.payload?.used_services?.length" class="conv-services">
              <span class="conv-label">本次用到能力：</span>
              <span v-for="svc in detail.payload.used_services" :key="svc.id" class="conv-chip">{{ svc.name }}</span>
            </div>
            <p v-else class="conv-sub">3 分钟接入 One工作台，用自然语言查数、画图并分享成果。</p>
          </div>
          <MdButton @click="goUseSame">
            <span>我也要用同款</span>
            <ArrowRight :size="16" />
          </MdButton>
        </section>
      </template>
    </main>

    <LoginModal v-model="auth.loginModalVisible" default-mode="employee" :employee-only="true" />
  </div>
</template>

<style scoped>
.share-page {
  min-height: 100vh;
  background: var(--md-sys-color-surface);
  color: var(--md-sys-color-on-surface);
}

.share-topbar {
  position: sticky;
  top: 0;
  z-index: 40;
  background: var(--md-sys-color-surface-container-low);
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
}

.topbar-inner {
  max-width: 960px;
  margin: 0 auto;
  padding: 10px 20px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.brand-link {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  text-decoration: none;
  color: inherit;
  font-weight: 700;
  font-size: 14px;
}

.brand-icon {
  width: 32px;
  height: 32px;
  border-radius: 8px;
  background: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
  display: flex;
  align-items: center;
  justify-content: center;
}

.share-doc-card.snapshot-card {
  padding: 40px 48px;
}

.snapshot-head .snapshot-title {
  margin-bottom: 10px;
}

.snapshot-meta-time {
  color: #64748b;
}

.snapshot-author-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 14px;
}

.snapshot-head-metrics {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.head-metric-chip,
.head-like-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 12px;
  line-height: 1.4;
}

.head-metric-chip {
  background: #f1f5f9;
  color: #475569;
}

.head-like-btn {
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #334155;
  cursor: pointer;
}

.head-like-btn:hover:not(:disabled) {
  background: #f1f5f9;
}

.head-like-btn.is-liked {
  border-color: #2563eb;
  background: #eff6ff;
  color: #1d4ed8;
}

.head-like-btn:disabled {
  cursor: default;
}

.share-main {
  max-width: 960px;
  margin: 0 auto;
  padding: 24px 20px 56px;
  display: grid;
  gap: 16px;
}

@media (max-width: 640px) {
  .share-doc-card.snapshot-card {
    padding: 16px 14px;
  }

  .topbar-inner {
    padding: 8px 12px;
  }

  .share-main {
    padding: 10px 8px 40px;
  }
}
</style>
