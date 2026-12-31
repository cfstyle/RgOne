<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Sun,
  Moon,
  UserCheck,
  ShieldAlert,
  LogOut,
  Download,
  BookOpen,
  LayoutDashboard,
  Compass,
  Home,
  Blocks,
  Puzzle,
  MessageSquarePlus,
  History,
  Sparkles,
  ExternalLink,
  ChevronDown,
  Monitor,
} from 'lucide-vue-next'
import { useThemeStore } from '@/stores/theme'
import { useAuthStore } from '@/stores/auth'
import { useOneChat } from '@/composables/useOneChat'
import { PLATFORM_CURRENT_VERSION } from '@/constants/platformReleases'
import LoginModal from '@/components/LoginModal.vue'
import FeedbackModal from '@/components/FeedbackModal.vue'
import OneChatBrowserGuardModal from '@/components/OneChatBrowserGuardModal.vue'
import OneLogo from '@/components/OneLogo.vue'

const route = useRoute()
const router = useRouter()
const themeStore = useThemeStore()
const authStore = useAuthStore()
const { launchOneChat } = useOneChat()

const showFeedbackModal = ref(false)
const feedbackPageContext = ref('')
const pendingFeedbackFromDeepLink = ref(false)
const hasUnseenRelease = ref(false)
const dshMenuOpen = ref(false)
const dshMenuRef = ref<HTMLElement | null>(null)
const dshPanelStyle = ref<Record<string, string>>({})

function toggleDshMenu() {
  dshMenuOpen.value = !dshMenuOpen.value
  if (dshMenuOpen.value && dshMenuRef.value) {
    const rect = dshMenuRef.value.getBoundingClientRect()
    const rightOffset = Math.max(12, window.innerWidth - rect.right)
    dshPanelStyle.value = {
      top: `${rect.bottom + 6}px`,
      right: `${rightOffset}px`,
    }
  }
}

function handleDocumentClick(event: MouseEvent) {
  if (!dshMenuOpen.value || !dshMenuRef.value) return
  if (!dshMenuRef.value.contains(event.target as Node)) {
    dshMenuOpen.value = false
  }
}

function goDshRoute(path: string) {
  dshMenuOpen.value = false
  void router.push(path)
}

function syncReleaseSeenState() {
  try {
    hasUnseenRelease.value = localStorage.getItem('rgone_seen_release') !== PLATFORM_CURRENT_VERSION
  } catch {
    hasUnseenRelease.value = false
  }
}

function openFeedback(contextOverride?: string) {
  feedbackPageContext.value = typeof contextOverride === 'string' ? contextOverride : route.fullPath
  if (!authStore.isEmployeeLoggedIn) {
    openLogin('employee')
    return
  }
  showFeedbackModal.value = true
}

function consumeFeedbackQuery() {
  const rawFlag = route.query.feedback
  if (rawFlag !== '1' && rawFlag !== 'true') return
  const from = typeof route.query.from === 'string' ? route.query.from.trim().toLowerCase() : ''
  const contextLabel = from === 'onechat' ? 'OneChat' : from ? from.slice(0, 64) : route.path
  const cleanedQuery = { ...route.query }
  delete cleanedQuery.feedback
  delete cleanedQuery.from
  void router.replace({ path: route.path, query: cleanedQuery, hash: route.hash })
  if (authStore.isEmployeeLoggedIn) {
    openFeedback(contextLabel)
  } else {
    feedbackPageContext.value = contextLabel
    pendingFeedbackFromDeepLink.value = true
    openLogin('employee')
  }
}

watch(
  () => route.query.feedback,
  () => consumeFeedbackQuery(),
)

watch(
  () => authStore.isEmployeeLoggedIn,
  loggedIn => {
    if (loggedIn && pendingFeedbackFromDeepLink.value) {
      pendingFeedbackFromDeepLink.value = false
      showFeedbackModal.value = true
    }
  },
)

const navItems = [
  { label: '能力中心 (MCP)', path: '/capabilities', icon: Blocks },
  { label: '我的工作台', path: '/workspace', icon: LayoutDashboard },
  { label: '下载中心', path: '/downloads', icon: Download },
  { label: '案例广场', path: '/articles', icon: BookOpen },
]

const dshSubItems = [
  { label: '快速上手', path: '/quickstart', icon: Compass },
  { label: '插件市场', path: '/plugins', icon: Puzzle },
]

function isDshActive(): boolean {
  return route.path === '/quickstart' || route.path === '/plugins'
}

function handleNavClick(path: string) {
  router.push(path)
}

function openLogin(mode: 'employee' | 'admin' = 'employee') {
  authStore.openLoginModal(mode)
}

function handleGlobalOpenLogin(event: Event) {
  const custom = event as CustomEvent<{ mode?: 'employee' | 'admin' }>
  openLogin(custom.detail?.mode === 'admin' ? 'admin' : 'employee')
}

onMounted(() => {
  syncReleaseSeenState()
  window.addEventListener('rgone:open-login', handleGlobalOpenLogin)
  window.addEventListener('rgone:release-seen', syncReleaseSeenState)
  document.addEventListener('click', handleDocumentClick)
  const oidcNext = typeof route.query.oidc_next === 'string' ? route.query.oidc_next : ''
  if (oidcNext.startsWith('/api/v1/oidc/authorize') && !/[\r\n\\]/.test(oidcNext)) {
    openLogin('employee')
  }
  consumeFeedbackQuery()
})

onBeforeUnmount(() => {
  window.removeEventListener('rgone:open-login', handleGlobalOpenLogin)
  window.removeEventListener('rgone:release-seen', syncReleaseSeenState)
  document.removeEventListener('click', handleDocumentClick)
})
</script>

<template>
  <div class="portal-root">
    <!-- 顶部统一导航栏 -->
    <header class="portal-header">
      <div class="header-inner">
        <!-- Logo 与系统名称 -->
        <div class="brand-box" @click="router.push('/')">
          <div class="brand-logo">
            <OneLogo :size="20" />
          </div>
          <div class="brand-text">
            <span class="brand-title">One</span>
            <span class="brand-sub">工作台</span>
          </div>
        </div>

        <!-- 导航菜单 -->
        <nav class="nav-links">
          <button
            type="button"
            class="nav-tab md-state-layer"
            :class="{ active: route.path === '/' }"
            title="首页"
            @click="handleNavClick('/')"
          >
            <Home :size="16" />
            <span>首页</span>
          </button>

          <button
            type="button"
            class="nav-tab nav-onechat-pill md-state-layer"
            title="打开 OneChat 网页对话"
            @click="launchOneChat"
          >
            <Sparkles :size="15" />
            <span>OneChat</span>
            <ExternalLink :size="12" class="nav-ext-icon" />
          </button>

          <button
            v-for="item in navItems"
            :key="item.path"
            type="button"
            class="nav-tab md-state-layer"
            :class="{ active: route.path === item.path }"
            :title="item.label"
            @click="handleNavClick(item.path)"
          >
            <component :is="item.icon" :size="16" />
            <span>{{ item.label }}</span>
          </button>

          <div ref="dshMenuRef" class="nav-dropdown">
            <button
              type="button"
              class="nav-tab md-state-layer"
              :class="{ active: isDshActive() || dshMenuOpen }"
              title="桌面端 (DSH)"
              @click.stop="toggleDshMenu"
            >
              <Monitor :size="16" />
              <span>桌面端 (DSH)</span>
              <ChevronDown :size="14" class="nav-chevron" :class="{ rotated: dshMenuOpen }" />
            </button>
            <Teleport to="body">
              <div v-if="dshMenuOpen" class="nav-dropdown-panel" :style="dshPanelStyle">
                <button
                  v-for="sub in dshSubItems"
                  :key="sub.path"
                  type="button"
                  class="nav-dropdown-item"
                  :class="{ active: route.path === sub.path }"
                  @click="goDshRoute(sub.path)"
                >
                  <component :is="sub.icon" :size="15" />
                  <span>{{ sub.label }}</span>
                </button>
              </div>
            </Teleport>
          </div>
        </nav>

        <!-- 右侧操作栏 -->
        <div class="header-actions">
          <!-- 更新日志与平台关于（低调图标入口） -->
          <button
            type="button"
            class="icon-action-btn subtle-about-btn md-state-layer"
            :class="{ active: route.path === '/changelog' }"
            :title="`更新日志 (v${PLATFORM_CURRENT_VERSION})`"
            aria-label="更新日志"
            @click="router.push('/changelog')"
          >
            <History :size="17" />
            <span v-if="hasUnseenRelease" class="release-dot" />
          </button>

          <!-- 深浅色切换 -->
          <button
            type="button"
            class="icon-action-btn md-state-layer"
            :title="themeStore.isDark ? '切换浅色' : '切换深色'"
            @click="themeStore.toggleTheme"
          >
            <Sun v-if="themeStore.isDark" :size="18" />
            <Moon v-else :size="18" />
          </button>

          <!-- 会话与登录状态 -->
          <template v-if="authStore.isEmployeeLoggedIn">
            <button
              type="button"
              class="icon-action-btn md-state-layer"
              aria-label="意见与需求反馈"
              @click="() => openFeedback()"
            >
              <MessageSquarePlus :size="17" />
            </button>
            <div class="emp-badge">
              <UserCheck :size="16" style="color: var(--md-sys-color-primary)" />
              <span class="emp-name">{{ authStore.empName }}<span class="emp-no-paren"> ({{ authStore.empNo }})</span></span>
              <button
                type="button"
                class="logout-icon-btn"
                title="退出当前工号"
                @click="() => authStore.logoutEmployee()"
              >
                <LogOut :size="14" />
              </button>
            </div>
            <button
              v-if="authStore.isAdminLoggedIn"
              type="button"
              class="admin-entry-btn md-state-layer"
              @click="router.push('/admin/dashboard')"
            >
              <ShieldAlert :size="15" />
              <span>管理后台</span>
            </button>
          </template>
          <template v-else-if="authStore.isAdminLoggedIn">
            <div class="emp-badge">
              <ShieldAlert :size="16" style="color: #1F1F1F" />
              <span class="emp-name">管理员 ({{ authStore.adminUsername }})</span>
              <button
                type="button"
                class="logout-icon-btn"
                title="退出管理员"
                @click="authStore.logoutAdmin"
              >
                <LogOut :size="14" />
              </button>
            </div>
            <button
              type="button"
              class="admin-entry-btn md-state-layer"
              @click="router.push('/admin/dashboard')"
            >
              <ShieldAlert :size="15" />
              <span>管理后台</span>
            </button>
          </template>
          <template v-else>
            <!-- 统一合并登录按钮 -->
            <button
              type="button"
              class="verify-btn md-state-layer"
              @click="openLogin('employee')"
            >
              <UserCheck :size="16" />
              <span>登录</span>
            </button>
          </template>
        </div>
      </div>
    </header>

    <!-- 核心视图插槽 -->
    <main class="portal-main">
      <router-view />
    </main>

    <!-- 底部简要版权 -->
    <footer class="portal-footer">
      <p>
        <span>如皋农商行 信息科技部</span>
        <span class="footer-sep">·</span>
        <button type="button" class="footer-link" @click="router.push('/changelog')">
          更新日志 (v{{ PLATFORM_CURRENT_VERSION }})
        </button>
      </p>
    </footer>

    <!-- 全局统一登录弹窗 -->
    <LoginModal
      v-model="authStore.loginModalVisible"
      :default-mode="authStore.loginModalMode"
    />
    <FeedbackModal
      v-model="showFeedbackModal"
      :page-context="feedbackPageContext || route.fullPath"
    />
    <OneChatBrowserGuardModal />
  </div>
</template>

<style scoped>
.portal-root {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  background-color: var(--md-sys-color-surface);
}

.portal-header {
  position: sticky;
  top: 0;
  z-index: 100;
  height: 64px;
  background-color: rgba(255, 255, 255, 0.88);
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
  backdrop-filter: blur(12px);
}

:root[data-theme="dark"] .portal-header {
  background-color: rgba(19, 19, 20, 0.88);
}

.header-inner {
  max-width: 1440px;
  height: 100%;
  margin: 0 auto;
  padding: 0 20px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.brand-box {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-shrink: 0;
  cursor: pointer;
  user-select: none;
}

.brand-logo {
  width: 36px;
  height: 36px;
  border-radius: 10px;
  background-color: #1F1F1F;
  color: #FFFFFF;
  display: flex;
  align-items: center;
  justify-content: center;
}

:root[data-theme="dark"] .brand-logo {
  background-color: #FFFFFF;
  color: #1F1F1F;
}

.brand-text {
  display: flex;
  flex-direction: column;
}

.brand-title {
  font-size: 18px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--md-sys-color-on-surface);
  line-height: 1.15;
}

.brand-sub {
  font-size: 11px;
  color: var(--md-sys-color-outline);
  letter-spacing: 0.02em;
}

.nav-links {
  display: flex;
  align-items: center;
  flex-wrap: nowrap;
  gap: 4px;
  min-width: 0;
  overflow-x: auto;
  scrollbar-width: none;
}

.nav-links::-webkit-scrollbar {
  display: none;
}

.nav-tab {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 7px 12px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 14px;
  font-weight: 500;
  white-space: nowrap;
  flex-shrink: 0;
  color: var(--md-sys-color-on-surface-variant);
  transition: all 0.2s;
  cursor: pointer;
}

.nav-tab:hover {
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-surface);
}

.nav-tab.active {
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-surface);
  font-weight: 600;
}

.nav-onechat-pill {
  background-color: transparent;
  color: var(--md-sys-color-on-surface);
  font-weight: 600;
  border: none;
}

.nav-onechat-pill:hover {
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-surface);
}

.nav-ext-icon {
  opacity: 0.45;
  transition: opacity 0.2s, transform 0.2s;
}

.nav-onechat-pill:hover .nav-ext-icon {
  opacity: 0.85;
  transform: translate(1px, -1px);
}

.nav-dropdown {
  position: relative;
  flex-shrink: 0;
}

.nav-chevron {
  transition: transform 0.18s ease;
}

.nav-chevron.rotated {
  transform: rotate(180deg);
}

.nav-dropdown-panel {
  position: fixed;
  top: 58px;
  z-index: 200;
  min-width: 156px;
  padding: 6px;
  border-radius: 12px;
  background-color: var(--md-sys-color-surface-container-lowest);
  border: 1px solid var(--md-sys-color-outline-variant);
  box-shadow: 0 10px 28px rgba(0, 0, 0, 0.12);
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.nav-dropdown-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: 8px;
  font-size: 13.5px;
  font-weight: 500;
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
  white-space: nowrap;
  text-align: left;
}

.nav-dropdown-item:hover,
.nav-dropdown-item.active {
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-surface);
}

.header-actions {
  display: flex;
  align-items: center;
  flex-shrink: 0;
  gap: 8px;
}

.icon-action-btn {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--md-sys-color-on-surface-variant);
  background-color: var(--md-sys-color-primary-container);
  cursor: pointer;
  transition: background-color 0.2s, color 0.2s;
}

.icon-action-btn:hover {
  color: var(--md-sys-color-on-surface);
}

.subtle-about-btn {
  position: relative;
  background-color: transparent;
  color: var(--md-sys-color-outline);
  opacity: 0.78;
}

.subtle-about-btn:hover,
.subtle-about-btn.active {
  opacity: 1;
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-surface);
}

.release-dot {
  position: absolute;
  top: 7px;
  right: 7px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background-color: var(--md-sys-color-primary);
}

.emp-badge {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 14px;
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-surface);
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
  flex-shrink: 0;
}

.logout-icon-btn {
  display: flex;
  align-items: center;
  color: var(--md-sys-color-outline);
  cursor: pointer;
  padding: 2px;
  border-radius: 4px;
  transition: color 0.2s;
}

.logout-icon-btn:hover {
  color: #B91C1C;
}

.verify-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  background-color: #1F1F1F;
  color: #FFFFFF;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
  flex-shrink: 0;
  cursor: pointer;
  transition: opacity 0.2s;
}

.verify-btn:hover {
  opacity: 0.9;
}

:root[data-theme="dark"] .verify-btn {
  background-color: #FFFFFF;
  color: #1F1F1F;
}

.admin-entry-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 14px;
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-surface);
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 13px;
  font-weight: 500;
  white-space: nowrap;
  flex-shrink: 0;
  cursor: pointer;
  transition: all 0.2s;
}

.admin-entry-btn:hover {
  background-color: var(--md-sys-color-surface-container-high);
}

.portal-main {
  flex: 1;
  max-width: 1400px;
  width: 100%;
  margin: 0 auto;
  padding: 24px;
}

.portal-footer {
  padding: 24px;
  text-align: center;
  font-size: 13px;
  color: var(--md-sys-color-outline);
  border-top: 1px solid var(--md-sys-color-outline-variant);
  background-color: var(--md-sys-color-surface-container-lowest);
}

.footer-sep {
  margin: 0 8px;
}

.footer-link {
  color: var(--md-sys-color-outline);
  font-size: 13px;
  cursor: pointer;
  transition: color 0.18s ease;
}

.footer-link:hover {
  color: var(--md-sys-color-on-surface);
}

@media (max-width: 1320px) {
  .brand-sub,
  .emp-no-paren {
    display: none;
  }
  .header-inner {
    padding: 0 16px;
  }
  .nav-links {
    gap: 4px;
  }
  .nav-tab {
    padding: 7px 10px;
    gap: 6px;
    font-size: 13px;
  }
}

@media (max-width: 1060px) {
  .nav-tab {
    padding: 8px 10px;
  }
  .nav-tab span {
    display: none;
  }
}

@media (max-width: 720px) {
  .portal-header {
    height: auto;
  }

  .header-inner {
    height: auto;
    flex-wrap: wrap;
    padding: 10px 14px 8px;
    gap: 8px;
  }

  .brand-box {
    order: 1;
    gap: 8px;
  }

  .brand-logo {
    width: 32px;
    height: 32px;
    border-radius: 9px;
  }

  .brand-title {
    font-size: 16px;
  }

  .header-actions {
    order: 2;
    margin-left: auto;
    gap: 6px;
    min-width: 0;
  }

  .icon-action-btn {
    width: 34px;
    height: 34px;
  }

  .verify-btn,
  .admin-entry-btn {
    padding: 6px 12px;
    font-size: 12.5px;
  }

  .emp-badge {
    padding: 5px 10px;
    font-size: 12px;
    max-width: 168px;
  }

  .emp-name {
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .emp-no-paren {
    display: none;
  }

  .nav-links {
    order: 3;
    flex-basis: 100%;
    width: 100%;
    overflow-x: auto;
    scroll-behavior: smooth;
    -webkit-overflow-scrolling: touch;
    scrollbar-width: none;
    padding: 6px 16px 2px 0;
    border-top: 1px solid var(--md-sys-color-outline-variant);
    gap: 6px;
  }

  .nav-links::-webkit-scrollbar {
    display: none;
  }

  .nav-tab {
    padding: 6px 12px;
    font-size: 13px;
  }

  .nav-tab span {
    display: inline;
  }

  .portal-main {
    padding: 14px 12px;
  }
}
</style>
