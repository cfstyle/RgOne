<script setup lang="ts">
import { computed, onBeforeUnmount, watch } from 'vue'
import { useRoute } from 'vue-router'
import WorkbenchCore from '@/components/workbench/WorkbenchCore.vue'
import WorkbenchLogin from '@/components/workbench/WorkbenchLogin.vue'
import WorkbenchTiles from '@/components/workbench/WorkbenchTiles.vue'
import { useAuthStore } from '@/stores/auth'
import { useThemeStore } from '@/stores/theme'

const route = useRoute()
const auth = useAuthStore()
const theme = useThemeStore()
const previousTheme = theme.currentTheme
const tilesOnly = computed(() => route.query.mode === 'tiles')

watch(() => route.query.theme, value => {
  theme.setTheme(value === 'light' || value === 'dark' ? value : previousTheme, false)
}, { immediate: true })
onBeforeUnmount(() => theme.setTheme(previousTheme, false))
</script>

<template>
  <main class="embed-workbench" :aria-label="tilesOnly ? '业务磁贴' : '个人工作台'">
    <template v-if="auth.isEmployeeLoggedIn">
      <WorkbenchTiles v-if="tilesOnly" :key="`tiles-${auth.empToken}`" :embed="true" :tiles-only="true" />
      <WorkbenchCore v-else :key="auth.empToken" :embed="true" />
    </template>
    <WorkbenchLogin v-else :embed="true" />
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
