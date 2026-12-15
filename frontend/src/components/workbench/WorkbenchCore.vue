<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { BarChart3, Check, Copy, Eye, EyeOff, LayoutGrid, MessageSquarePlus, Puzzle, RefreshCw, RotateCcw, Share2, UserCheck } from 'lucide-vue-next'
import { useRoute } from 'vue-router'
import { MdCard } from '@/components/m3'
import FeedbackModal from '@/components/FeedbackModal.vue'
import ShareComposerModal from '@/components/share/ShareComposerModal.vue'
import type { ShareDraft } from '@/api/shares'
import { useEmployeeToken } from '@/composables/useEmployeeToken'
import { useAuthStore } from '@/stores/auth'
import { copyToClipboard } from '@/utils/clipboard'
import WorkbenchTiles from './WorkbenchTiles.vue'
import WorkbenchMcp from './WorkbenchMcp.vue'
import WorkbenchUsage from './WorkbenchUsage.vue'
import WorkbenchMcpUsage from './WorkbenchMcpUsage.vue'
import WorkbenchShares from './WorkbenchShares.vue'

const props = defineProps<{ embed?: boolean; pendingDraft?: ShareDraft | null }>()
const emit = defineEmits<{ 'draft-consumed': [] }>()

const route = useRoute()
const authStore = useAuthStore()
const activeTab = ref<'tiles' | 'mcp' | 'usage' | 'shares'>('tiles')
const showFeedbackModal = ref(false)
const shareModalOpen = ref(false)
const activeShareDraft = ref<ShareDraft | null>(null)

const {
  detail: tokenDetail,
  loading: loadingKey,
  failure: keyFailure,
  claiming: isClaiming,
  reload: reloadKey,
  claim: claimKey,
} = useEmployeeToken()

const showPlainKey = ref(false)
const copiedKey = ref(false)
let copyFeedback: ReturnType<typeof setTimeout> | undefined

const REFRESH_COOLDOWN_MS = 60_000
const POLL_INTERVAL_MS = 5 * 60_000
const WORKBENCH_ACTIVATED_EVENT = 'rgone:workbench:activated'

const tilesRef = ref<{ refresh: () => Promise<void> } | null>(null)
const mcpRef = ref<{ refresh: () => Promise<void> } | null>(null)
const usageRef = ref<{ refresh: () => Promise<void> } | null>(null)
const mcpUsageRef = ref<{ refresh: () => Promise<void> } | null>(null)
const sharesRef = ref<{ refresh: () => Promise<void> } | null>(null)
const refreshing = ref(false)
const lastUpdatedAt = ref('')
let lastRefreshTs = 0
let pollTimer: ReturnType<typeof setInterval> | null = null

function formatTimeHHmmss(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

async function refreshAll(force = true) {
  if (!authStore.isEmployeeLoggedIn || refreshing.value) return
  const now = Date.now()
  if (!force && lastRefreshTs > 0 && now - lastRefreshTs < REFRESH_COOLDOWN_MS) return
  refreshing.value = true
  lastRefreshTs = now
  try {
    await Promise.all([
      reloadKey(),
      tilesRef.value?.refresh(),
      mcpRef.value?.refresh(),
      usageRef.value?.refresh(),
      mcpUsageRef.value?.refresh(),
      sharesRef.value?.refresh(),
    ])
    lastUpdatedAt.value = formatTimeHHmmss(new Date())
  } finally {
    refreshing.value = false
  }
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

function syncPolling() {
  stopPolling()
  if (
    authStore.isEmployeeLoggedIn &&
    typeof document !== 'undefined' &&
    document.visibilityState === 'visible'
  ) {
    pollTimer = setInterval(() => {
      if (authStore.isEmployeeLoggedIn && document.visibilityState === 'visible') {
        void refreshAll(false)
      } else {
        stopPolling()
      }
    }, POLL_INTERVAL_MS)
  }
}

function handleWindowActivated() {
  if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return
  syncPolling()
  void refreshAll(false)
}

function openShareDraft(draft: ShareDraft) {
  activeShareDraft.value = draft
  shareModalOpen.value = true
}

function handleShareCreated() {
  activeTab.value = 'shares'
  void sharesRef.value?.refresh()
}

function handleMessage(event: MessageEvent) {
  if (event.data?.type === WORKBENCH_ACTIVATED_EVENT) {
    syncPolling()
    void refreshAll(false)
  }
}

watch(
  () => props.pendingDraft,
  draft => {
    if (draft) {
      openShareDraft(draft)
      emit('draft-consumed')
    }
  },
  { immediate: true }
)

async function handleCopyKey() {
  if (!tokenDetail.value?.api_key) return
  const employeeSession = authStore.empToken
  const ok = await copyToClipboard(tokenDetail.value.api_key)
  if (ok && authStore.empToken === employeeSession) {
    clearTimeout(copyFeedback)
    copiedKey.value = true
    copyFeedback = setTimeout(() => {
      copiedKey.value = false
    }, 2000)
  }
}

onMounted(() => {
  lastRefreshTs = Date.now()
  lastUpdatedAt.value = formatTimeHHmmss(new Date())
  syncPolling()
  if (typeof window !== 'undefined') {
    window.addEventListener('message', handleMessage)
    window.addEventListener('focus', handleWindowActivated)
  }
  if (typeof document !== 'undefined') {
    document.addEventListener('visibilitychange', handleWindowActivated)
  }
})

onBeforeUnmount(() => {
  clearTimeout(copyFeedback)
  stopPolling()
  if (typeof window !== 'undefined') {
    window.removeEventListener('message', handleMessage)
    window.removeEventListener('focus', handleWindowActivated)
  }
  if (typeof document !== 'undefined') {
    document.removeEventListener('visibilitychange', handleWindowActivated)
  }
})

watch(
  () => authStore.isEmployeeLoggedIn,
  (loggedIn, prev) => {
    syncPolling()
    if (loggedIn && !prev) {
      lastRefreshTs = Date.now()
      lastUpdatedAt.value = formatTimeHHmmss(new Date())
      reloadKey()
    } else if (!loggedIn) {
      lastUpdatedAt.value = ''
      lastRefreshTs = 0
    }
  }
)

defineExpose({ refreshAll })
</script>

<template>
  <div :class="['workbench', { 'workbench--compact': embed }]">
    <!-- 极简 1 行身份与 API Key 条（无重置 Key） -->
    <MdCard variant="elevated" class="workbench-identity-card">
      <div class="credential-card credential-card--inline">
        <div class="cred-left">
          <div class="user-avatar-base">
            <UserCheck :size="16" />
          </div>
          <div class="user-inline-meta">
            <span class="user-name">{{ tokenDetail?.name || authStore.empName }}</span>
            <span class="user-empno tabular-nums">{{ tokenDetail?.emp_no || authStore.empNo }}</span>
            <span class="user-dept">{{ tokenDetail?.department || '行内科技业务部' }}</span>
            <span v-if="!tokenDetail" class="status-pill warning">
              {{ loadingKey ? '读取中' : '待读取 Key' }}
            </span>
            <span v-else-if="tokenDetail.status === 'pending_claim' || !tokenDetail.api_key" class="status-pill warning">
              待申领 Key
            </span>
            <span v-else-if="tokenDetail.status === 'disabled'" class="status-pill danger">
              Key 已禁用
            </span>
            <span v-else class="status-pill success">
              Key 正常
            </span>
          </div>
        </div>

        <div class="cred-right">
          <div v-if="!tokenDetail" class="key-control-box">
            <span class="key-status-hint" role="status">{{ loadingKey ? '正在读取 Key…' : keyFailure || 'Key 尚未读取' }}</span>
            <button v-if="!loadingKey" type="button" class="cred-icon-btn md-state-layer" @click="reloadKey">
              重试
            </button>
          </div>
          <div v-else-if="tokenDetail.status === 'pending_claim' || !tokenDetail.api_key" class="key-control-box">
            <code class="key-string pending">Key 暂未申领</code>
            <button
              type="button"
              class="cred-icon-btn md-state-layer"
              :disabled="isClaiming"
              aria-label="重新申领 API Key"
              @click="claimKey"
            >
              <RotateCcw :size="13" :class="{ 'spin-icon': isClaiming }" />
              <span>{{ isClaiming ? '申领中...' : '重新申领' }}</span>
            </button>
          </div>
          <div v-else class="key-control-box">
            <code class="key-string">
              {{ showPlainKey ? tokenDetail.api_key : tokenDetail.masked_key }}
            </code>
            <button
              type="button"
              class="cred-icon-btn md-state-layer"
              :aria-label="showPlainKey ? '隐藏 API Key' : '显示明文 API Key'"
              @click="showPlainKey = !showPlainKey"
            >
              <EyeOff v-if="showPlainKey" :size="14" />
              <Eye v-else :size="14" />
            </button>
            <button
              type="button"
              class="cred-icon-btn copy-key-btn md-state-layer"
              :class="{ copied: copiedKey }"
              aria-label="复制 API Key"
              @click="handleCopyKey"
            >
              <Check v-if="copiedKey" :size="14" />
              <Copy v-else :size="14" />
              <span>{{ copiedKey ? '已复制' : '复制' }}</span>
            </button>
          </div>
          <span v-if="lastUpdatedAt" class="last-updated-hint tabular-nums">
            上次更新 {{ lastUpdatedAt }}
          </span>
          <button
            type="button"
            class="cred-icon-btn md-state-layer"
            :disabled="refreshing"
            aria-label="刷新工作台数据"
            @click="refreshAll(true)"
          >
            <RefreshCw :size="13" :class="{ 'spin-icon': refreshing }" />
            <span>{{ refreshing ? '刷新中' : '刷新' }}</span>
          </button>
          <button
            type="button"
            class="cred-icon-btn md-state-layer"
            aria-label="意见与需求反馈"
            @click="showFeedbackModal = true"
          >
            <MessageSquarePlus :size="13" />
            <span>反馈</span>
          </button>
        </div>
      </div>
    </MdCard>

    <FeedbackModal
      v-model="showFeedbackModal"
      :page-context="props.embed ? `/embed/workbench?tab=${activeTab}` : `${route.fullPath}#${activeTab}`"
    />

    <!-- 3 个平级 Tab -->
    <nav class="workbench-tabs" role="tablist" aria-label="工作台视图切换">
      <button
        type="button"
        role="tab"
        :aria-selected="activeTab === 'tiles'"
        class="workbench-tab md-state-layer"
        :class="{ 'is-active': activeTab === 'tiles' }"
        @click="activeTab = 'tiles'"
      >
        <LayoutGrid :size="14" />
        <span>磁贴</span>
      </button>
      <button
        type="button"
        role="tab"
        :aria-selected="activeTab === 'mcp'"
        class="workbench-tab md-state-layer"
        :class="{ 'is-active': activeTab === 'mcp' }"
        @click="activeTab = 'mcp'"
      >
        <Puzzle :size="14" />
        <span>MCP</span>
      </button>
      <button
        type="button"
        role="tab"
        :aria-selected="activeTab === 'usage'"
        class="workbench-tab md-state-layer"
        :class="{ 'is-active': activeTab === 'usage' }"
        @click="activeTab = 'usage'"
      >
        <BarChart3 :size="14" />
        <span>用量</span>
      </button>
      <button
        type="button"
        role="tab"
        :aria-selected="activeTab === 'shares'"
        class="workbench-tab md-state-layer"
        :class="{ 'is-active': activeTab === 'shares' }"
        @click="activeTab = 'shares'"
      >
        <Share2 :size="14" />
        <span>分享</span>
      </button>
    </nav>

    <div v-if="activeTab === 'tiles'" class="workbench-pane">
      <WorkbenchTiles ref="tilesRef" :embed="embed" />
    </div>

    <div v-else-if="activeTab === 'mcp'" class="workbench-pane">
      <WorkbenchMcp ref="mcpRef" :embed="embed" />
    </div>

    <div v-else-if="activeTab === 'usage'" class="workbench-pane">
      <WorkbenchUsage ref="usageRef" :embed="embed" />
      <WorkbenchMcpUsage ref="mcpUsageRef" :embed="embed" />
    </div>

    <div v-else class="workbench-pane">
      <WorkbenchShares ref="sharesRef" :embed="embed" />
    </div>

    <ShareComposerModal
      v-model="shareModalOpen"
      :draft="activeShareDraft"
      @created="handleShareCreated"
    />
  </div>
</template>

<style scoped>
.workbench {
  display: grid;
  gap: 16px;
  min-width: 0;
}

.workbench--compact {
  gap: 12px;
}

.workbench-identity-card {
  --md-card-padding: 10px 14px;
  border-radius: var(--md-sys-shape-corner-medium);
}

.credential-card--inline {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px 14px;
  min-width: 0;
}

.cred-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.user-avatar-base {
  width: 30px;
  height: 30px;
  border-radius: 9px;
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.user-inline-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 8px;
  min-width: 0;
}

.user-name {
  font-size: 14px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.user-empno {
  font-size: 12px;
  color: var(--md-sys-color-outline);
}

.user-dept {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.cred-right {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
}

.key-control-box {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  max-width: 100%;
  padding: 4px 8px;
  background-color: var(--md-sys-color-surface-container-low);
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: var(--md-sys-shape-corner-small);
}

.key-status-hint {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.key-string {
  font-family: "Cascadia Mono", ui-monospace, monospace;
  font-size: 12px;
  color: var(--md-sys-color-on-surface);
  background-color: var(--md-sys-color-surface-container-lowest);
  padding: 3px 8px;
  border-radius: 6px;
  min-width: 0;
  overflow-wrap: anywhere;
}

.cred-icon-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-surface-container-lowest);
  border: 1px solid var(--md-sys-color-outline-variant);
  color: var(--md-sys-color-on-surface);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 0.18s, border-color 0.18s;
}

.cred-icon-btn.copy-key-btn {
  border-color: transparent;
  background-color: var(--md-sys-color-primary);
  color: var(--md-sys-color-on-primary);
}

.cred-icon-btn.copied {
  border-color: transparent;
  background-color: var(--sys-status-success-bg);
  color: var(--sys-status-success-text);
}

.spin-icon {
  animation: wb-spin 1s linear infinite;
}

@keyframes wb-spin {
  to { transform: rotate(360deg); }
}

.workbench-tabs {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
  width: fit-content;
  padding: 3px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-surface-container-low);
  border: 1px solid var(--md-sys-color-outline-variant);
}

.workbench-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 14px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 12.5px;
  font-weight: 500;
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 0.18s, color 0.18s;
}

.workbench-tab.is-active {
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
  font-weight: 600;
}

.workbench-pane {
  display: grid;
  gap: 20px;
  min-width: 0;
}

.workbench--compact .workbench-pane {
  gap: 14px;
}

@media (max-width: 720px) {
  .workbench {
    overflow-x: hidden;
    max-width: 100%;
  }

  .credential-card--inline {
    flex-direction: column;
    align-items: stretch;
    gap: 10px;
  }

  .cred-right {
    width: 100%;
    min-width: 0;
    justify-content: flex-start;
  }

  .key-control-box {
    flex: 1 1 100%;
    min-width: 0;
    max-width: 100%;
  }

  .key-string {
    flex: 1 1 0;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .workbench-tabs {
    width: 100%;
    max-width: 100%;
    overflow-x: auto;
    flex-wrap: nowrap;
    scrollbar-width: none;
  }

  .workbench-tabs::-webkit-scrollbar {
    display: none;
  }
}

@media (prefers-reduced-motion: reduce) {
  .spin-icon { animation: none; }
}
</style>
