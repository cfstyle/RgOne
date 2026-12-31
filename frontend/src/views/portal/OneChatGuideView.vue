<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowLeft,
  BookOpen,
  ExternalLink,
  List,
  MessageSquarePlus,
  Moon,
  Sun,
  X,
} from 'lucide-vue-next'
import guideMarkdown from '@/content/onechat-guide.md?raw'
import { renderSafeMarkdown } from '@/utils/safeMarkdown'
import { useThemeStore } from '@/stores/theme'
import { useAuthStore } from '@/stores/auth'
import { useOneChat } from '@/composables/useOneChat'
import OneLogo from '@/components/OneLogo.vue'
import FeedbackModal from '@/components/FeedbackModal.vue'
import LoginModal from '@/components/LoginModal.vue'
import OneChatBrowserGuardModal from '@/components/OneChatBrowserGuardModal.vue'

interface TocItem {
  id: string
  text: string
}

const router = useRouter()
const themeStore = useThemeStore()
const authStore = useAuthStore()
const { launchOneChat } = useOneChat()

const articleRef = ref<HTMLElement | null>(null)
const tocItems = ref<TocItem[]>([])
const activeId = ref('')
const mobileTocOpen = ref(false)
const showFeedbackModal = ref(false)

let observer: IntersectionObserver | null = null

const renderedHtml = computed(() => renderSafeMarkdown(guideMarkdown))

function copyTextWithFallback(text: string): Promise<void> {
  if (typeof navigator !== 'undefined' && navigator.clipboard && window.isSecureContext) {
    return navigator.clipboard.writeText(text)
  }
  return new Promise((resolve, reject) => {
    try {
      const ta = document.createElement('textarea')
      ta.value = text
      ta.setAttribute('readonly', '')
      ta.style.position = 'fixed'
      ta.style.left = '-9999px'
      ta.style.opacity = '0'
      document.body.appendChild(ta)
      ta.select()
      const ok = document.execCommand('copy')
      document.body.removeChild(ta)
      if (ok) resolve()
      else reject(new Error('execCommand copy failed'))
    } catch (err) {
      reject(err)
    }
  })
}

function hydrateArticle() {
  const root = articleRef.value
  if (!root) return

  // 1. 提取 H2 目录并注入稳定锚点 ID
  const headings = Array.from(root.querySelectorAll('h2'))
  tocItems.value = headings.map((h, idx) => {
    const id = `section-${idx + 1}`
    h.id = id
    h.setAttribute('tabindex', '-1')
    return { id, text: (h.textContent || '').trim() }
  })
  const firstToc = tocItems.value[0]
  if (firstToc && !activeId.value) {
    activeId.value = firstToc.id
  }

  // 2. 为每个代码块右上角注入「一键复制」按钮（纯 DOM 操作，不影响白名单净化）
  const codeBlocks = Array.from(root.querySelectorAll('.md-code-block'))
  for (const block of codeBlocks) {
    const header = block.querySelector('.code-header')
    const codeEl = block.querySelector('pre code')
    if (!header || !codeEl || header.querySelector('.guide-copy-btn')) continue

    const btn = document.createElement('button')
    btn.type = 'button'
    btn.className = 'guide-copy-btn'
    btn.textContent = '复制'
    btn.setAttribute('aria-label', '复制提问模板')

    let timer: number | undefined
    btn.addEventListener('click', () => {
      const raw = codeEl.textContent || ''
      copyTextWithFallback(raw)
        .then(() => {
          btn.textContent = '已复制'
          btn.classList.add('copied')
          if (timer) window.clearTimeout(timer)
          timer = window.setTimeout(() => {
            btn.textContent = '复制'
            btn.classList.remove('copied')
          }, 2000)
        })
        .catch(() => {
          btn.textContent = '复制失败'
          if (timer) window.clearTimeout(timer)
          timer = window.setTimeout(() => {
            btn.textContent = '复制'
          }, 2000)
        })
    })
    header.appendChild(btn)
  }

  // 3. 滚动高亮当前章节
  observer?.disconnect()
  if (typeof IntersectionObserver !== 'undefined' && headings.length > 0) {
    observer = new IntersectionObserver(
      entries => {
        const visible = entries
          .filter(e => e.isIntersecting)
          .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)
        if (visible[0]?.target?.id) {
          activeId.value = visible[0].target.id
        }
      },
      { rootMargin: '-84px 0px -65% 0px', threshold: 0.05 },
    )
    for (const h of headings) observer.observe(h)
  }
}

function jumpTo(id: string) {
  activeId.value = id
  mobileTocOpen.value = false
  const el = document.getElementById(id)
  if (el) {
    el.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
}

function openFeedback() {
  if (!authStore.isEmployeeLoggedIn) {
    authStore.openLoginModal('employee')
    return
  }
  showFeedbackModal.value = true
}

onMounted(async () => {
  document.title = 'OneChat 使用指南 · 如皋农商银行'
  await nextTick()
  hydrateArticle()
})

onBeforeUnmount(() => {
  observer?.disconnect()
})
</script>

<template>
  <div class="guide-shell">
    <!-- 顶部极简文档导航 -->
    <header class="guide-header">
      <div class="guide-header-inner">
        <div class="guide-brand-group">
          <button
            type="button"
            class="guide-brand"
            title="返回 One 工作台"
            @click="router.push('/')"
          >
            <span class="guide-logo-box"><OneLogo :size="18" /></span>
            <span class="guide-brand-title">OneChat 使用指南</span>
          </button>
          <span class="guide-version-badge">v0.8.9</span>
        </div>

        <div class="guide-actions">
          <button
            type="button"
            class="guide-icon-btn mobile-toc-toggle"
            :aria-label="mobileTocOpen ? '关闭目录' : '展开目录'"
            @click="mobileTocOpen = !mobileTocOpen"
          >
            <X v-if="mobileTocOpen" :size="17" />
            <List v-else :size="17" />
          </button>

          <button
            type="button"
            class="guide-icon-btn"
            :title="themeStore.isDark ? '切换浅色' : '切换深色'"
            @click="themeStore.toggleTheme"
          >
            <Sun v-if="themeStore.isDark" :size="17" />
            <Moon v-else :size="17" />
          </button>

          <button type="button" class="guide-btn ghost" @click="openFeedback">
            <MessageSquarePlus :size="15" />
            <span>提建议 / 反馈</span>
          </button>

          <button type="button" class="guide-btn primary" @click="launchOneChat">
            <ExternalLink :size="15" />
            <span>返回 OneChat</span>
          </button>
        </div>
      </div>
    </header>

    <!-- 主体两栏文档布局 -->
    <div class="guide-layout">
      <!-- 左侧固定章节目录 -->
      <aside class="guide-sidebar" :class="{ open: mobileTocOpen }">
        <div class="toc-title">
          <BookOpen :size="14" />
          <span>目录导航</span>
        </div>
        <nav class="toc-nav" aria-label="文档章节目录">
          <button
            v-for="item in tocItems"
            :key="item.id"
            type="button"
            class="toc-link"
            :class="{ active: activeId === item.id }"
            @click="jumpTo(item.id)"
          >
            {{ item.text }}
          </button>
        </nav>

        <div class="toc-footer">
          <button type="button" class="toc-back-link" @click="router.push('/')">
            <ArrowLeft :size="14" />
            <span>返回 One 工作台</span>
          </button>
        </div>
      </aside>

      <div v-if="mobileTocOpen" class="toc-backdrop" @click="mobileTocOpen = false" />

      <!-- 右侧 Markdown 正文 -->
      <main class="guide-main">
        <div class="guide-hero">
          <h1 class="guide-h1">OneChat 实战使用指南</h1>
          <p class="guide-subtitle">面向全行员工的内网 AI 助手操作手册：零门槛上手报表处理、数据分析、公文写作与办公协同。</p>
          <div class="guide-meta-bar">
            <span>维护部门：信息科技部</span>
            <span class="meta-sep">｜</span>
            <span>平台与文档负责人：陈飞（06700956）</span>
            <span class="meta-sep">｜</span>
            <span>适用版本：OneChat v0.8.9</span>
          </div>
        </div>

        <!-- eslint-disable-next-line vue/no-v-html -->
        <article ref="articleRef" class="guide-article" v-html="renderedHtml" />

        <div class="guide-bottom-card">
          <div>
            <strong>没找到你需要的场景？</strong>
            <p>把你的业务痛点或希望接入的数据源告诉我们，持续迭代全行 AI 能力。</p>
          </div>
          <div class="bottom-card-actions">
            <button type="button" class="guide-btn ghost" @click="openFeedback">
              <MessageSquarePlus :size="15" />
              <span>提交反馈</span>
            </button>
            <button type="button" class="guide-btn primary" @click="launchOneChat">
              <ExternalLink :size="15" />
              <span>去 OneChat 试一下</span>
            </button>
          </div>
        </div>
      </main>
    </div>

    <LoginModal
      v-model="authStore.loginModalVisible"
      :default-mode="authStore.loginModalMode"
    />
    <FeedbackModal
      v-model="showFeedbackModal"
      page-context="OneChat 使用指南 (/docs/onechat)"
    />
    <OneChatBrowserGuardModal />
  </div>
</template>

<style scoped>
.guide-shell {
  min-height: 100vh;
  background-color: var(--md-sys-color-surface);
  color: var(--md-sys-color-on-surface);
}

.guide-header {
  position: sticky;
  top: 0;
  z-index: 60;
  height: 60px;
  background-color: rgba(255, 255, 255, 0.9);
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
  backdrop-filter: blur(12px);
}

:root[data-theme="dark"] .guide-header {
  background-color: rgba(19, 19, 20, 0.9);
}

.guide-header-inner {
  max-width: 1560px;
  height: 100%;
  margin: 0 auto;
  padding: 0 36px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.guide-brand-group {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.guide-brand {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  background: transparent;
  border: none;
  padding: 0;
  cursor: pointer;
  color: inherit;
}

.guide-logo-box {
  width: 30px;
  height: 30px;
  border-radius: 8px;
  background-color: #1f1f1f;
  color: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

:root[data-theme="dark"] .guide-logo-box {
  background-color: #ffffff;
  color: #1f1f1f;
}

.guide-brand-title {
  font-size: 16px;
  font-weight: 700;
  letter-spacing: -0.02em;
  white-space: nowrap;
}

.guide-version-badge {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 999px;
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-surface-variant);
}

.guide-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.guide-icon-btn {
  width: 34px;
  height: 34px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-surface-variant);
  border: none;
  cursor: pointer;
  transition: color 0.18s ease, background-color 0.18s ease;
}

.guide-icon-btn:hover {
  color: var(--md-sys-color-on-surface);
}

.mobile-toc-toggle {
  display: none;
}

.guide-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 34px;
  padding: 0 14px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  border: 1px solid transparent;
  transition: opacity 0.18s ease, background-color 0.18s ease;
}

.guide-btn.ghost {
  background-color: var(--md-sys-color-surface-container);
  border-color: var(--md-sys-color-outline-variant);
  color: var(--md-sys-color-on-surface);
}

.guide-btn.ghost:hover {
  background-color: var(--md-sys-color-primary-container);
}

.guide-btn.primary {
  background-color: #1f1f1f;
  color: #ffffff;
}

:root[data-theme="dark"] .guide-btn.primary {
  background-color: #ffffff;
  color: #1f1f1f;
}

.guide-btn.primary:hover {
  opacity: 0.9;
}

.guide-layout {
  max-width: 1560px;
  margin: 0 auto;
  padding: 28px 36px 64px;
  display: grid;
  grid-template-columns: 260px minmax(0, 1fr);
  gap: 48px;
  align-items: start;
}

.guide-sidebar {
  position: sticky;
  top: 84px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-right: 16px;
  border-right: 1px solid var(--md-sys-color-outline-variant);
}

.toc-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: var(--md-sys-color-outline);
  padding: 0 10px 4px;
}

.toc-nav {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.toc-link {
  text-align: left;
  padding: 7px 10px;
  border-radius: 8px;
  border: none;
  background: transparent;
  font-size: 13.5px;
  line-height: 1.4;
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
  transition: background-color 0.16s ease, color 0.16s ease;
}

.toc-link:hover {
  color: var(--md-sys-color-on-surface);
  background-color: var(--md-sys-color-surface-container);
}

.toc-link.active {
  color: #4f46e5;
  background-color: rgba(99, 102, 241, 0.09);
  font-weight: 600;
}

:root[data-theme="dark"] .toc-link.active {
  color: #a5b4fc;
  background-color: rgba(99, 102, 241, 0.18);
}

.toc-footer {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--md-sys-color-outline-variant);
}

.toc-back-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 10px;
  border: none;
  background: transparent;
  color: var(--md-sys-color-outline);
  font-size: 13px;
  cursor: pointer;
}

.toc-back-link:hover {
  color: var(--md-sys-color-on-surface);
}

.toc-backdrop {
  display: none;
}

.guide-main {
  max-width: 1120px;
  width: 100%;
  min-width: 0;
}

.guide-hero {
  padding-bottom: 22px;
  margin-bottom: 24px;
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
}

.guide-h1 {
  margin: 0 0 10px;
  font-size: 32px;
  font-weight: 800;
  letter-spacing: -0.025em;
  line-height: 1.2;
}

.guide-subtitle {
  margin: 0 0 14px;
  font-size: 15.5px;
  line-height: 1.6;
  color: var(--md-sys-color-on-surface-variant);
}

.guide-meta-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 6px;
  padding: 10px 14px;
  border-radius: 10px;
  font-size: 12.5px;
  color: var(--md-sys-color-on-surface-variant);
  background-color: var(--md-sys-color-surface-container);
  border: 1px solid var(--md-sys-color-outline-variant);
}

.meta-sep {
  opacity: 0.45;
}

.guide-article :deep(.md-h2) {
  scroll-margin-top: 84px;
  margin: 38px 0 14px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.015em;
}

.guide-article :deep(.md-h2:first-child) {
  margin-top: 8px;
}

.guide-article :deep(.md-h3) {
  margin: 24px 0 10px;
  font-size: 16.5px;
  font-weight: 700;
}

.guide-article :deep(.md-p) {
  margin: 0 0 14px;
  font-size: 15px;
  line-height: 1.75;
  color: var(--md-sys-color-on-surface);
}

.guide-article :deep(.md-ul),
.guide-article :deep(.md-ol) {
  margin: 0 0 16px;
  padding-left: 22px;
  display: grid;
  gap: 8px;
}

.guide-article :deep(.md-li) {
  font-size: 14.8px;
  line-height: 1.7;
}

.guide-article :deep(.md-hr) {
  border: 0;
  border-top: 1px dashed var(--md-sys-color-outline-variant);
  margin: 28px 0;
}

.guide-article :deep(.md-inline-code) {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.88em;
  padding: 2px 6px;
  border-radius: 6px;
  background-color: var(--md-sys-color-surface-container-high);
  color: #4338ca;
}

:root[data-theme="dark"] .guide-article :deep(.md-inline-code) {
  color: #c7d2fe;
}

.guide-article :deep(.md-quote) {
  margin: 16px 0;
  padding: 12px 16px;
  border-left: 3px solid #6366f1;
  border-radius: 0 10px 10px 0;
  background-color: rgba(99, 102, 241, 0.06);
}

.guide-article :deep(.md-quote .md-p:last-child) {
  margin-bottom: 0;
}

.guide-article :deep(.md-table-wrap) {
  margin: 14px 0 20px;
  overflow-x: auto;
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: 12px;
}

.guide-article :deep(.md-table) {
  width: 100%;
  border-collapse: collapse;
  font-size: 14px;
}

.guide-article :deep(.md-table th),
.guide-article :deep(.md-table td) {
  padding: 10px 14px;
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
  text-align: left;
  vertical-align: top;
  line-height: 1.55;
}

.guide-article :deep(.md-table th) {
  font-weight: 600;
  background-color: var(--md-sys-color-surface-container);
}

.guide-article :deep(.md-table tr:last-child td) {
  border-bottom: none;
}

.guide-article :deep(.md-code-block) {
  margin: 14px 0 20px;
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: 12px;
  overflow: hidden;
  background-color: var(--md-sys-color-surface-container-lowest);
}

.guide-article :deep(.code-header) {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 7px 12px;
  font-size: 12px;
  color: var(--md-sys-color-outline);
  background-color: var(--md-sys-color-surface-container);
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
}

.guide-article :deep(.guide-copy-btn) {
  padding: 3px 10px;
  border-radius: 6px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background-color: var(--md-sys-color-surface);
  color: var(--md-sys-color-on-surface);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.16s ease;
}

.guide-article :deep(.guide-copy-btn:hover) {
  border-color: #6366f1;
  color: #4f46e5;
}

.guide-article :deep(.guide-copy-btn.copied) {
  border-color: #16a34a;
  color: #15803d;
  background-color: rgba(22, 163, 74, 0.08);
}

.guide-article :deep(pre) {
  margin: 0;
  padding: 14px 16px;
  overflow-x: auto;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 13.5px;
  line-height: 1.65;
}

.guide-bottom-card {
  margin-top: 40px;
  padding: 20px 22px;
  border-radius: 14px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background-color: var(--md-sys-color-surface-container);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
}

.guide-bottom-card strong {
  display: block;
  font-size: 15px;
  margin-bottom: 4px;
}

.guide-bottom-card p {
  margin: 0;
  font-size: 13.5px;
  color: var(--md-sys-color-on-surface-variant);
}

.bottom-card-actions {
  display: flex;
  gap: 8px;
}

@media (max-width: 960px) {
  .guide-layout {
    grid-template-columns: 1fr;
    gap: 20px;
    padding: 20px 16px 48px;
  }

  .mobile-toc-toggle {
    display: inline-flex;
  }

  .guide-sidebar {
    position: fixed;
    top: 60px;
    left: 0;
    bottom: 0;
    width: 260px;
    padding: 18px 14px;
    background-color: var(--md-sys-color-surface);
    border-right: 1px solid var(--md-sys-color-outline-variant);
    z-index: 55;
    transform: translateX(-100%);
    transition: transform 0.22s ease;
    overflow-y: auto;
  }

  .guide-sidebar.open {
    transform: translateX(0);
  }

  .toc-backdrop {
    display: block;
    position: fixed;
    inset: 60px 0 0 0;
    background: rgba(0, 0, 0, 0.36);
    z-index: 50;
  }

  .guide-header-inner {
    padding: 0 14px;
  }

  .guide-btn.ghost span {
    display: none;
  }

  .guide-btn.ghost {
    padding: 0 10px;
  }

  .guide-h1 {
    font-size: 26px;
  }
}
</style>
