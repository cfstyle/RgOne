import * as echarts from 'echarts'
import { toBlob } from 'html-to-image'

export type LongImageExportOutcome = 'copied' | 'downloaded'

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
}

async function tryCopyBlobToClipboard(blob: Blob): Promise<boolean> {
  if (
    typeof window === 'undefined'
    || !window.isSecureContext
    || typeof ClipboardItem === 'undefined'
    || !navigator.clipboard?.write
  ) {
    return false
  }
  try {
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })])
    return true
  } catch {
    return false
  }
}

export async function exportElementToLongPng(
  container: HTMLElement,
  options: { filename?: string; copyToClipboardFirst?: boolean } = {}
): Promise<LongImageExportOutcome> {
  const filename = options.filename || 'rgone-ai-share.png'
  const restorations: Array<() => void> = []

  try {
    const hideTargets = container.querySelectorAll<HTMLElement>('[data-export-hide]')
    hideTargets.forEach(el => {
      const prevDisplay = el.style.display
      el.style.display = 'none'
      restorations.push(() => {
        el.style.display = prevDisplay
      })
    })

    const chartHosts = container.querySelectorAll<HTMLElement>('[data-share-chart]')
    chartHosts.forEach(host => {
      const instance = echarts.getInstanceByDom(host)
      if (!instance) return
      const dataUrl = instance.getDataURL({
        type: 'png',
        pixelRatio: 2,
        backgroundColor: '#ffffff',
      })
      const img = document.createElement('img')
      img.src = dataUrl
      img.alt = host.getAttribute('aria-label') || '图表快照'
      img.style.width = '100%'
      img.style.height = `${host.clientHeight || 320}px`
      img.style.objectFit = 'contain'
      img.style.display = 'block'

      const prevDisplay = host.style.display
      host.style.display = 'none'
      host.parentNode?.insertBefore(img, host.nextSibling)
      restorations.push(() => {
        img.remove()
        host.style.display = prevDisplay
      })
    })

    let blob: Blob | null = null
    try {
      blob = await toBlob(container, {
        pixelRatio: 2,
        backgroundColor: '#ffffff',
        cacheBust: true,
      })
    } catch {
      blob = await toBlob(container, {
        pixelRatio: 2,
        backgroundColor: '#ffffff',
        skipFonts: true,
      })
    }
    if (!blob) {
      throw new Error('长图生成失败，请重试')
    }

    if (options.copyToClipboardFirst) {
      const copied = await tryCopyBlobToClipboard(blob)
      if (copied) return 'copied'
    }
    downloadBlob(blob, filename)
    return 'downloaded'
  } finally {
    for (let i = restorations.length - 1; i >= 0; i -= 1) {
      restorations[i]?.()
    }
  }
}
