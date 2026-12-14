<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import LoginModal from '@/components/LoginModal.vue'
import WorkbenchCore from '@/components/workbench/WorkbenchCore.vue'
import WorkbenchLogin from '@/components/workbench/WorkbenchLogin.vue'
import WorkbenchTiles from '@/components/workbench/WorkbenchTiles.vue'
import type { ShareDraft } from '@/api/shares'
import { useAuthStore } from '@/stores/auth'
import { useThemeStore } from '@/stores/theme'

const route = useRoute()
const auth = useAuthStore()
const theme = useThemeStore()
const previousTheme = theme.currentTheme
const tilesOnly = computed(() => route.query.mode === 'tiles')

const tilesOnlyRef = ref<{ refresh: () => Promise<void> } | null>(null)
const coreRef = ref<{ refreshAll: (force?: boolean) => Promise<void> } | null>(null)
const pendingShareDraft = ref<ShareDraft | null>(null)
let lastTilesRefreshTs = 0
let tilesPollTimer: ReturnType<typeof setInterval> | null = null

function refreshTilesIfDue(force = false) {
  if (!tilesOnly.value || !auth.isEmployeeLoggedIn) return
  const now = Date.now()
  if (!force && lastTilesRefreshTs > 0 && now - lastTilesRefreshTs < 60_000) return
  lastTilesRefreshTs = now
  void tilesOnlyRef.value?.refresh()
}

function stopTilesPoll() {
  if (tilesPollTimer) {
    clearInterval(tilesPollTimer)
    tilesPollTimer = null
  }
}

function syncTilesPoll() {
  stopTilesPoll()
  if (tilesOnly.value && auth.isEmployeeLoggedIn && typeof document !== 'undefined' && document.visibilityState === 'visible') {
    tilesPollTimer = setInterval(() => refreshTilesIfDue(false), 5 * 60_000)
  }
}

function onEmbedActivated() {
  if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return
  syncTilesPoll()
  refreshTilesIfDue(false)
}

function onEmbedMessage(event: MessageEvent) {
  if (typeof window !== 'undefined' && window.parent && window.parent !== window && event.source !== window.parent) {
    return
  }
  if (event.data?.type === 'rgone:workbench:activated') {
    syncTilesPoll()
    refreshTilesIfDue(false)
    return
  }
  if (event.data?.type === 'RGONE_SHARE_DRAFT' && event.data?.draft) {
    pendingShareDraft.value = event.data.draft as ShareDraft
    if (!auth.isEmployeeLoggedIn) {
      auth.openLoginModal('employee')
    }
  }
}

watch(() => route.query.theme, value => {
  theme.setTheme(value === 'light' || value === 'dark' ? value : previousTheme, false)
}, { immediate: true })
watch(() => auth.isEmployeeLoggedIn, (loggedIn, prev) => {
  syncTilesPoll()
  if (loggedIn && !prev) {
    auth.closeLoginModal()
    lastTilesRefreshTs = Date.now()
  } else if (!loggedIn) {
    lastTilesRefreshTs = 0
  }
})
onMounted(() => {
  lastTilesRefreshTs = Date.now()
  syncTilesPoll()
  if (typeof window !== 'undefined') {
    window.addEventListener('message', onEmbedMessage)
    window.addEventListener('focus', onEmbedActivated)
    if (!tilesOnly.value && window.parent && window.parent !== window) {
      window.parent.postMessage({ type: 'RGONE_WORKBENCH_READY' }, '*')
    }
  }
  if (typeof document !== 'undefined') {
    document.addEventListener('visibilitychange', onEmbedActivated)
  }
})
onBeforeUnmount(() => {
  stopTilesPoll()
  if (typeof window !== 'undefined') {
    window.removeEventListener('message', onEmbedMessage)
    window.removeEventListener('focus', onEmbedActivated)
  }
  if (typeof document !== 'undefined') {
    document.removeEventListener('visibilitychange', onEmbedActivated)
  }
  theme.setTheme(previousTheme, false)
})
</script>

<template>
  <main class="embed-workbench" :aria-label="tilesOnly ? '业务磁贴' : '个人工作台'">
    <template v-if="auth.isEmployeeLoggedIn">
      <WorkbenchTiles v-if="tilesOnly" ref="tilesOnlyRef" :key="`tiles-${auth.empToken}`" :embed="true" :tiles-only="true" />
      <WorkbenchCore
        v-else
        ref="coreRef"
        :key="auth.empToken"
        :embed="true"
        :pending-draft="pendingShareDraft"
        @draft-consumed="pendingShareDraft = null"
      />
    </template>
    <WorkbenchLogin v-else :embed="true" />
    <LoginModal v-model="auth.loginModalVisible" default-mode="employee" :employee-only="true" />
  </main>
</template>

<style scoped>
.embed-workbench {
  min-height: 100dvh;
  padding: 12px;
  background: var(--md-sys-color-surface);
  color: var(--md-sys-color-on-surface);
}
</style>
