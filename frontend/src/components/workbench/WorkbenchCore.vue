<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { BarChart3, Check, Copy, Eye, EyeOff, LayoutGrid, MessageSquarePlus, Puzzle, RotateCcw, UserCheck } from 'lucide-vue-next'
import { useRoute } from 'vue-router'
import { MdCard } from '@/components/m3'
import FeedbackModal from '@/components/FeedbackModal.vue'
import { useEmployeeToken } from '@/composables/useEmployeeToken'
import { useAuthStore } from '@/stores/auth'
import { copyToClipboard } from '@/utils/clipboard'
import WorkbenchTiles from './WorkbenchTiles.vue'
import WorkbenchMcp from './WorkbenchMcp.vue'
import WorkbenchUsage from './WorkbenchUsage.vue'
import WorkbenchMcpUsage from './WorkbenchMcpUsage.vue'

const props = defineProps<{ embed?: boolean }>()

const route = useRoute()
const authStore = useAuthStore()
const activeTab = ref<'tiles' | 'mcp' | 'usage'>('tiles')
const showFeedbackModal = ref(false)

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

onBeforeUnmount(() => {
  clearTimeout(copyFeedback)
})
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
    </nav>

    <div v-if="activeTab === 'tiles'" class="workbench-pane">
      <WorkbenchTiles :embed="embed" />
    </div>

    <div v-else-if="activeTab === 'mcp'" class="workbench-pane">
      <WorkbenchMcp :embed="embed" />
    </div>

    <div v-else class="workbench-pane">
      <WorkbenchUsage :embed="embed" />
      <WorkbenchMcpUsage :embed="embed" />
    </div>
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

@media (prefers-reduced-motion: reduce) {
  .spin-icon { animation: none; }
}
</style>
