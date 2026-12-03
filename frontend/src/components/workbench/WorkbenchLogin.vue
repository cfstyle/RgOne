<script setup lang="ts">
import { UserCheck } from 'lucide-vue-next'
import { MdButton, MdCard } from '@/components/m3'
import { useAuthStore } from '@/stores/auth'

defineProps<{ embed?: boolean }>()
const authStore = useAuthStore()
</script>

<template>
  <MdCard variant="tonal" class="workbench-login">
    <h1>个人工作台</h1>
    <p>验证工号后，即可查看用量和使用个人快捷方式。</p>
    <MdButton @click="authStore.openLoginModal('employee')">
      <template #icon><UserCheck :size="18" /></template>
      登录
    </MdButton>
  </MdCard>
</template>

<style scoped>
.workbench-login h1 { margin-bottom: 8px; font-size: 1.25rem; }
.workbench-login p { margin-bottom: 14px; }
</style>
