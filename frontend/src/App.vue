<script setup lang="ts">
import { onBeforeUnmount, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useThemeStore } from '@/stores/theme'
import { useAuthStore } from '@/stores/auth'
import MdSnackbar from '@/components/m3/MdSnackbar.vue'

const themeStore = useThemeStore()
const authStore = useAuthStore()
const route = useRoute()
const router = useRouter()
let lastSessionSyncAt = 0

themeStore.initTheme()

function isEmbeddedFrame(): boolean {
  try {
    return window.self !== window.top
  } catch {
    return true
  }
}

function handleWorkbenchActivated(event: MessageEvent) {
  if (event.data?.type !== 'rgone:workbench:activated') return
  if (!isEmbeddedFrame()) return
  const expectedMode = event.data?.mode === 'tiles' ? 'tiles' : undefined
  const currentMode = typeof route.query.mode === 'string' ? route.query.mode : undefined
  if (route.path !== '/embed/workbench' || (expectedMode === 'tiles' && currentMode !== 'tiles')) {
    const nextQuery = expectedMode === 'tiles' ? { ...route.query, mode: 'tiles' } : route.query
    void router.replace({ path: '/embed/workbench', query: nextQuery })
  }
}

function isEmbeddedContext(): boolean {
  if (isEmbeddedFrame()) return true
  if (route.path.startsWith('/embed/')) return true
  if (typeof window !== 'undefined' && window.location.pathname.startsWith('/embed/')) return true
  return false
}

function handleVisibilityChange() {
  if (isEmbeddedContext()) return
  if (document.visibilityState !== 'visible') return
  const now = Date.now()
  if (now - lastSessionSyncAt < 5000) return
  lastSessionSyncAt = now
  void authStore.syncEmployeeSession()
}

onMounted(() => {
  window.addEventListener('message', handleWorkbenchActivated)
  if (!isEmbeddedContext()) {
    lastSessionSyncAt = Date.now()
    void authStore.syncEmployeeSession()
    document.addEventListener('visibilitychange', handleVisibilityChange)
    window.addEventListener('storage', authStore.syncFromStorageEvent)
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('message', handleWorkbenchActivated)
  document.removeEventListener('visibilitychange', handleVisibilityChange)
  window.removeEventListener('storage', authStore.syncFromStorageEvent)
})
</script>

<template>
  <router-view />
  <MdSnackbar />
</template>

<style>
/* App 顶级容器挂载 */
</style>
