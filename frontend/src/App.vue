<script setup lang="ts">
import { onBeforeUnmount, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useThemeStore } from '@/stores/theme'
import MdSnackbar from '@/components/m3/MdSnackbar.vue'

const themeStore = useThemeStore()
const route = useRoute()
const router = useRouter()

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

onMounted(() => {
  window.addEventListener('message', handleWorkbenchActivated)
})

onBeforeUnmount(() => {
  window.removeEventListener('message', handleWorkbenchActivated)
})
</script>

<template>
  <router-view />
  <MdSnackbar />
</template>

<style>
/* App 顶级容器挂载 */
</style>
