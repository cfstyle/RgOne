export interface OneChatBrowserCheckResult {
  supported: boolean
  browserName: string
  version: number | null
  minVersion: number
}

export const ONECHAT_MIN_CHROMIUM_VERSION = 105

export function getOneChatUrl(): string {
  const configured = (import.meta.env.VITE_ONECHAT_URL || '').trim()
  if (configured) {
    return configured.replace(/\/+$/, '')
  }
  if (typeof window !== 'undefined' && window.location?.hostname) {
    return `${window.location.protocol}//${window.location.hostname}:3080`
  }
  return 'http://localhost:3080'
}

export function detectOneChatBrowser(ua?: string): OneChatBrowserCheckResult {
  const rawUa = (ua !== undefined ? ua : (typeof navigator !== 'undefined' ? navigator.userAgent : '')).trim()
  if (!rawUa) {
    return {
      supported: true,
      browserName: 'Unknown',
      version: null,
      minVersion: ONECHAT_MIN_CHROMIUM_VERSION,
    }
  }

  // Edge 优先匹配，因为 Edg UA 同时包含 Chrome/xxx
  const patterns: Array<{ regex: RegExp; name: string }> = [
    { regex: /\bEdg\/(\d+)/i, name: 'Edge' },
    { regex: /\bChromium\/(\d+)/i, name: 'Chromium' },
    { regex: /\bChrome\/(\d+)/i, name: 'Chrome' },
  ]

  for (const { regex, name } of patterns) {
    const match = rawUa.match(regex)
    if (match && match[1]) {
      const major = Number.parseInt(match[1], 10)
      if (!Number.isNaN(major)) {
        return {
          supported: major >= ONECHAT_MIN_CHROMIUM_VERSION,
          browserName: name,
          version: major,
          minVersion: ONECHAT_MIN_CHROMIUM_VERSION,
        }
      }
    }
  }

  // 非 Chromium 内核（如 Firefox / Safari）或无法识别版本号时默认放行，避免误拦
  return {
    supported: true,
    browserName: 'Unknown',
    version: null,
    minVersion: ONECHAT_MIN_CHROMIUM_VERSION,
  }
}
