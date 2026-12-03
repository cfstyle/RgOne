/**
 * 离线安全的 Markdown 转 HTML 工具（白名单安全净化、属性引号转义、协议校验、支持本地图片）
 */

function isSafeUrl(rawUrl: string): boolean {
  const trimmed = rawUrl.trim()
  if (!trimmed) return false
  if (trimmed.startsWith('/') || trimmed.startsWith('./') || trimmed.startsWith('../')) {
    return true
  }
  try {
    const parsed = new URL(trimmed)
    return parsed.protocol === 'http:' || parsed.protocol === 'https:'
  } catch {
    return false
  }
}

function escapeHtml(str: string): string {
  return str
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
}

function escapeAttr(str: string): string {
  return str
    .replace(/&/g, '&amp;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
}

const ALLOWED_TAGS = new Set([
  'DIV', 'P', 'H1', 'H2', 'H3', 'H4', 'BLOCKQUOTE', 'UL', 'OL', 'LI',
  'PRE', 'CODE', 'STRONG', 'EM', 'IMG', 'A', 'SPAN', 'TABLE', 'THEAD', 'TBODY', 'TR', 'TH', 'TD'
])

const FORBIDDEN_TAGS = new Set([
  'SCRIPT', 'STYLE', 'IFRAME', 'OBJECT', 'EMBED', 'SVG', 'MATH',
  'FORM', 'INPUT', 'BUTTON', 'SELECT', 'TEXTAREA', 'LINK', 'META', 'BASE', 'FRAME', 'FRAMESET'
])

function cleanNode(node: Node) {
  if (node.nodeType !== Node.ELEMENT_NODE) {
    return
  }
  const el = node as HTMLElement
  const tagName = el.tagName.toUpperCase()

  if (FORBIDDEN_TAGS.has(tagName)) {
    el.remove()
    return
  }

  if (!ALLOWED_TAGS.has(tagName)) {
    const children = Array.from(el.childNodes)
    for (const child of children) {
      cleanNode(child)
    }
    const parent = el.parentNode
    if (parent) {
      while (el.firstChild) {
        parent.insertBefore(el.firstChild, el)
      }
      el.remove()
    } else {
      el.remove()
    }
    return
  }

  const attrs = Array.from(el.attributes)
  for (const attr of attrs) {
    const attrName = attr.name.toLowerCase()
    if (attrName.startsWith('on')) {
      el.removeAttribute(attr.name)
      continue
    }
    if (tagName === 'A') {
      if (!['href', 'target', 'rel', 'class'].includes(attrName)) {
        el.removeAttribute(attr.name)
      } else if (attrName === 'href' && !isSafeUrl(attr.value)) {
        el.setAttribute('href', '#')
      }
    } else if (tagName === 'IMG') {
      if (!['src', 'alt', 'class', 'loading'].includes(attrName)) {
        el.removeAttribute(attr.name)
      } else if (attrName === 'src' && !isSafeUrl(attr.value)) {
        el.removeAttribute('src')
      }
    } else if (attrName !== 'class') {
      el.removeAttribute(attr.name)
    }
  }

  const children = Array.from(el.childNodes)
  for (const child of children) {
    cleanNode(child)
  }
}

function cleanElementNode(node: Node) {
  const children = Array.from(node.childNodes)
  for (const child of children) {
    cleanNode(child)
  }
}

function sanitizeHtml(dirty: string): string {
  if (typeof window === 'undefined' || !window.DOMParser) {
    return dirty.replace(/<script\b[^<]*(?:(?!<\/script>)<[^<]*)*<\/script>/gi, '')
  }
  try {
    const parser = new DOMParser()
    const doc = parser.parseFromString(dirty, 'text/html')
    cleanElementNode(doc.body)
    return doc.body.innerHTML
  } catch {
    return escapeHtml(dirty)
  }
}

export function renderSafeMarkdown(md: string): string {
  if (!md) return ''
  let html = escapeHtml(md)

  // 代码块 ```lang ... ```
  html = html.replace(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g, (_match, lang, code) => {
    return `<div class="md-code-block"><div class="code-header"><span>${escapeAttr(lang || 'code')}</span></div><pre><code>${code}</code></pre></div>`
  })

  // 行内代码 `...`
  html = html.replace(/`([^`]+)`/g, '<code class="md-inline-code">$1</code>')

  // 图片 ![alt](url) - 校验安全 URL 并对属性引号统一编码
  html = html.replace(/!\[([^\]]*)\]\(([^)]+)\)/g, (_match, rawAlt, rawUrl) => {
    const cleanUrl = isSafeUrl(rawUrl) ? escapeAttr(rawUrl.trim()) : ''
    if (!cleanUrl) return ''
    const safeAlt = escapeAttr(rawAlt)
    return `<div class="md-img-wrap"><img src="${cleanUrl}" alt="${safeAlt}" loading="lazy" /><span class="img-caption">${safeAlt}</span></div>`
  })

  // 链接 [text](url) - 校验安全协议并对属性引号统一编码
  html = html.replace(/\[([^\]]+)\]\(([^)]+)\)/g, (_match, rawText, rawUrl) => {
    const cleanUrl = isSafeUrl(rawUrl) ? escapeAttr(rawUrl.trim()) : '#'
    const safeText = escapeAttr(rawText)
    return `<a href="${cleanUrl}" target="_blank" rel="noopener noreferrer" class="md-link">${safeText}</a>`
  })

  // 标题
  html = html.replace(/^### (.*$)/gim, '<h3 class="md-h3">$1</h3>')
  html = html.replace(/^## (.*$)/gim, '<h2 class="md-h2">$1</h2>')
  html = html.replace(/^# (.*$)/gim, '<h1 class="md-h1">$1</h1>')

  // 引用块 >
  html = html.replace(/^(?:>|&gt;) (.*$)/gim, '<blockquote class="md-quote">$1</blockquote>')

  // 粗体
  html = html.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')

  // 无序列表
  html = html.replace(/^\* (.*$)/gim, '<li class="md-li">$1</li>')
  html = html.replace(/^- (.*$)/gim, '<li class="md-li">$1</li>')

  // 换行段落
  html = html.replace(/\n\n/g, '<p class="md-p"></p>')

  return sanitizeHtml(html)
}
