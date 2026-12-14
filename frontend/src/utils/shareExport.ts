import * as echarts from 'echarts'
import { toBlob } from 'html-to-image'

export type LongImageExportOutcome = 'copied' | 'downloaded' | 'downloaded-compressed'

export const MAX_WECOM_IMAGE_BYTES = Math.floor(1.85 * 1024 * 1024)
const JPEG_QUALITIES = [0.9, 0.84, 0.78] as const
const FALLBACK_PIXEL_RATIOS = [1.5, 1.25, 1.0] as const

function toJpegFilename(filename: string): string {
  return /\.png$/i.test(filename) ? filename.replace(/\.png$/i, '.jpg') : `${filename}.jpg`
}

async function renderContainerPng(container: HTMLElement, pixelRatio: number): Promise<Blob> {
  let blob: Blob | null = null
  try {
    blob = await toBlob(container, {
      pixelRatio,
      backgroundColor: '#ffffff',
    })
  } catch {
    blob = await toBlob(container, {
      pixelRatio,
      backgroundColor: '#ffffff',
      skipFonts: true,
    })
  }
  if (!blob) {
    throw new Error('长图生成失败，请重试')
  }
  return blob
}

async function drawBlobToWhiteCanvas(blob: Blob): Promise<HTMLCanvasElement> {
  const canvas = document.createElement('canvas')
  if (typeof createImageBitmap === 'function') {
    const bitmap = await createImageBitmap(blob)
    try {
      canvas.width = bitmap.width
      canvas.height = bitmap.height
      const ctx = canvas.getContext('2d')
      if (!ctx) throw new Error('Canvas 2D 上下文不可用')
      ctx.fillStyle = '#ffffff'
      ctx.fillRect(0, 0, canvas.width, canvas.height)
      ctx.drawImage(bitmap, 0, 0)
      return canvas
    } finally {
      bitmap.close()
    }
  }

  const objUrl = URL.createObjectURL(blob)
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image()
      el.onload = () => resolve(el)
      el.onerror = () => reject(new Error('图片解码失败'))
      el.src = objUrl
    })
    canvas.width = img.naturalWidth || img.width
    canvas.height = img.naturalHeight || img.height
    const ctx = canvas.getContext('2d')
    if (!ctx) throw new Error('Canvas 2D 上下文不可用')
    ctx.fillStyle = '#ffffff'
    ctx.fillRect(0, 0, canvas.width, canvas.height)
    ctx.drawImage(img, 0, 0)
    return canvas
  } finally {
    URL.revokeObjectURL(objUrl)
  }
}

function canvasToJpegBlob(canvas: HTMLCanvasElement, quality: number): Promise<Blob | null> {
  return new Promise(resolve => {
    canvas.toBlob(resolve, 'image/jpeg', quality)
  })
}

async function compressPngToJpeg(pngBlob: Blob): Promise<{ blob: Blob | null; fitted: boolean }> {
  const canvas = await drawBlobToWhiteCanvas(pngBlob)
  let smallest: Blob | null = null
  for (const quality of JPEG_QUALITIES) {
    const jpg = await canvasToJpegBlob(canvas, quality)
    if (!jpg) continue
    if (!smallest || jpg.size < smallest.size) {
      smallest = jpg
    }
    if (jpg.size <= MAX_WECOM_IMAGE_BYTES) {
      return { blob: jpg, fitted: true }
    }
  }
  return { blob: smallest, fitted: false }
}

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  setTimeout(() => URL.revokeObjectURL(url), 1000)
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

function resolvePixelRatio(container: HTMLElement): number {
  const height = container.scrollHeight || container.clientHeight || 0
  if (height * 2 > 20_000) return 1
  if (height * 2 > 14_000) return 1.5
  return 2
}

async function waitForImagesAndFrame(imgs: HTMLImageElement[]): Promise<void> {
  await Promise.all(
    imgs.map(img =>
      typeof img.decode === 'function'
        ? img.decode().catch(() => {})
        : new Promise<void>(resolve => {
            if (img.complete) resolve()
            else {
              img.onload = () => resolve()
              img.onerror = () => resolve()
            }
          })
    )
  )
  await new Promise<void>(resolve => {
    if (typeof requestAnimationFrame === 'function') {
      requestAnimationFrame(() => resolve())
    } else {
      setTimeout(resolve, 16)
    }
  })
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

    const createdImgs: HTMLImageElement[] = []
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
      createdImgs.push(img)
      restorations.push(() => {
        img.remove()
        host.style.display = prevDisplay
      })
    })

    await waitForImagesAndFrame(createdImgs)
    const baseRatio = resolvePixelRatio(container)
    const pngBlob = await renderContainerPng(container, baseRatio)

    if (pngBlob.size <= MAX_WECOM_IMAGE_BYTES) {
      if (options.copyToClipboardFirst) {
        const copied = await tryCopyBlobToClipboard(pngBlob)
        if (copied) return 'copied'
      }
      downloadBlob(pngBlob, filename)
      return 'downloaded'
    }

    let bestBlob: Blob = pngBlob
    const firstPass = await compressPngToJpeg(pngBlob)
    if (firstPass.blob && firstPass.blob.size < bestBlob.size) {
      bestBlob = firstPass.blob
    }
    if (firstPass.fitted && firstPass.blob) {
      downloadBlob(firstPass.blob, toJpegFilename(filename))
      return 'downloaded-compressed'
    }

    for (const ratio of FALLBACK_PIXEL_RATIOS) {
      if (ratio >= baseRatio) continue
      const scaledPng = await renderContainerPng(container, ratio)
      const pass = await compressPngToJpeg(scaledPng)
      if (pass.blob && pass.blob.size < bestBlob.size) {
        bestBlob = pass.blob
      }
      if (pass.fitted && pass.blob) {
        downloadBlob(pass.blob, toJpegFilename(filename))
        return 'downloaded-compressed'
      }
    }

    const isJpeg = bestBlob.type === 'image/jpeg'
    downloadBlob(bestBlob, isJpeg ? toJpegFilename(filename) : filename)
    return isJpeg ? 'downloaded-compressed' : 'downloaded'
  } finally {
    for (let i = restorations.length - 1; i >= 0; i -= 1) {
      restorations[i]?.()
    }
  }
}
