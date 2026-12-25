import { ref } from 'vue'
import {
  detectOneChatBrowser,
  getOneChatUrl,
  ONECHAT_MIN_CHROMIUM_VERSION,
  type OneChatBrowserCheckResult,
} from '@/utils/onechat'

const browserGuardVisible = ref(false)
const browserGuardInfo = ref<OneChatBrowserCheckResult>({
  supported: true,
  browserName: 'Chrome',
  version: null,
  minVersion: ONECHAT_MIN_CHROMIUM_VERSION,
})
const pendingUrl = ref('')

function openInNewTab(url: string) {
  window.open(url, '_blank', 'noopener,noreferrer')
}

export function useOneChat() {
  function launchOneChat() {
    const targetUrl = getOneChatUrl()
    const check = detectOneChatBrowser()
    if (check.supported) {
      openInNewTab(targetUrl)
      return
    }
    browserGuardInfo.value = check
    pendingUrl.value = targetUrl
    browserGuardVisible.value = true
  }

  function forceOpenOneChat() {
    const targetUrl = pendingUrl.value || getOneChatUrl()
    browserGuardVisible.value = false
    openInNewTab(targetUrl)
  }

  function closeBrowserGuard() {
    browserGuardVisible.value = false
  }

  return {
    browserGuardVisible,
    browserGuardInfo,
    launchOneChat,
    forceOpenOneChat,
    closeBrowserGuard,
    getOneChatUrl,
  }
}
