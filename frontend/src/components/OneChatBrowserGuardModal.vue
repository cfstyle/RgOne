<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { AlertTriangle, Download, ExternalLink } from 'lucide-vue-next'
import AdaptiveModal from '@/components/m3/AdaptiveModal.vue'
import MdButton from '@/components/m3/MdButton.vue'
import { useOneChat } from '@/composables/useOneChat'

const router = useRouter()
const {
  browserGuardVisible,
  browserGuardInfo,
  forceOpenOneChat,
  closeBrowserGuard,
} = useOneChat()

const detectedLabel = computed(() => {
  const info = browserGuardInfo.value
  return info.version !== null ? `${info.browserName} ${info.version}` : info.browserName
})

function goToChromeDownload() {
  closeBrowserGuard()
  void router.push({
    path: '/downloads',
    query: { category: 'installer', highlight: 'chrome' },
  })
}
</script>

<template>
  <AdaptiveModal
    v-model="browserGuardVisible"
    title="建议升级浏览器后再使用 OneChat"
    max-width="500px"
  >
    <div class="guard-body">
      <div class="guard-banner">
        <AlertTriangle :size="20" class="guard-icon" />
        <div class="guard-banner-text">
          当前检测到 <strong>{{ detectedLabel }}</strong>，低于 OneChat 最低要求
          （Chromium &gt;= {{ browserGuardInfo.minVersion }}）。
        </div>
      </div>

      <p class="guard-desc">
        老旧内核可能导致对话界面白屏或交互异常。行内已准备好兼容 Win7 / Win10 的
        <strong>Chrome 109 离线安装包</strong>，安装完成后重新打开 One 工作台即可正常使用。
      </p>

      <div class="guard-actions">
        <MdButton variant="filled" @click="goToChromeDownload">
          <template #icon><Download :size="16" /></template>
          <span>前往下载中心下载 Chrome 109</span>
        </MdButton>
        <MdButton variant="text" @click="forceOpenOneChat">
          <span>仍然尝试打开</span>
          <template #trailingIcon><ExternalLink :size="14" /></template>
        </MdButton>
      </div>
    </div>
  </AdaptiveModal>
</template>

<style scoped>
.guard-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.guard-banner {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 12px 14px;
  border-radius: 12px;
  background-color: color-mix(in srgb, #f59e0b 12%, var(--md-sys-color-surface-container));
  border: 1px solid color-mix(in srgb, #f59e0b 35%, transparent);
  color: var(--md-sys-color-on-surface);
  font-size: 13.5px;
  line-height: 1.5;
}

.guard-icon {
  color: #d97706;
  flex-shrink: 0;
  margin-top: 2px;
}

.guard-desc {
  margin: 0;
  font-size: 14px;
  line-height: 1.65;
  color: var(--md-sys-color-on-surface-variant);
}

.guard-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  padding-top: 4px;
}
</style>
