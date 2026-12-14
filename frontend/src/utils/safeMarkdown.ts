/**
 * 离线安全的 Markdown 转 HTML 工具（块级解析、DOMParser 白名单净化、协议校验、支持 GFM 表格与本地图片）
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
  'PRE', 'CODE', 'STRONG', 'EM', 'DEL', 'HR', 'BR',
  'IMG', 'A', 'SPAN', 'TABLE', 'THEAD', 'TBODY', 'TR', 'TH', 'TD',
])

const FORBIDDEN_TAGS = new Set([
  'SCRIPT', 'STYLE', 'IFRAME', 'OBJECT', 'EMBED', 'SVG', 'MATH',
  'FORM', 'INPUT', 'BUTTON', 'SELECT', 'TEXTAREA', 'LINK', 'META', 'BASE', 'FRAME', 'FRAMESET',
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

function renderInline(raw: string): string {
  if (!raw) return ''
  const tokens: string[] = []
  const stash = (html: string) => {
    const idx = tokens.length
    tokens.push(html)
    return `\uE000MDTOK_${idx}\uE001`
  }

  // 1. 先隔离行内代码，避免内部符号被误解析
  let text = raw.replace(/[\uE000\uE001]/g, '')
  text = text.replace(/`([^`\n]+)`/g, (_m, code) =>
    stash(`<code class="md-inline-code">${escapeHtml(code)}</code>`)
  )

  // 2. 图片 ![alt](url) 与链接 [label](url)（在转义前捕获原始 URL）
  text = text.replace(/!\[([^\]]*)\]\(([^)\n]+)\)/g, (_m, rawAlt, rawUrl) => {
    const cleanUrl = isSafeUrl(rawUrl) ? escapeAttr(rawUrl.trim()) : ''
    if (!cleanUrl) return ''
    const safeAlt = escapeAttr(rawAlt)
    return stash(
      `<div class="md-img-wrap"><img src="${cleanUrl}" alt="${safeAlt}" loading="lazy" /><span class="img-caption">${safeAlt}</span></div>`
    )
  })
  text = text.replace(/\[([^\]]+)\]\(([^)\n]+)\)/g, (_m, rawLabel, rawUrl) => {
    const cleanUrl = isSafeUrl(rawUrl) ? escapeAttr(rawUrl.trim()) : '#'
    const safeLabel = escapeHtml(rawLabel)
    return stash(
      `<a href="${cleanUrl}" target="_blank" rel="noopener noreferrer" class="md-link">${safeLabel}</a>`
    )
  })

  // 3. 转义剩余纯文本并处理行内格式
  text = escapeHtml(text)
  text = text.replace(/\*\*([^\n*]+?)\*\*/g, '<strong>$1</strong>')
  text = text.replace(/~~([^\n~]+?)~~/g, '<del>$1</del>')
  text = text.replace(/(^|[^*])\*([^\s*](?:[^\n*]*?[^\s*])?)\*(?!\*)/g, '$1<em>$2</em>')

  return text.replace(/\uE000MDTOK_(\d+)\uE001/g, (_m, i) => tokens[Number(i)] ?? '')
}

type Align = 'left' | 'center' | 'right' | ''

function splitTableRow(line: string): string[] {
  const trimmed = line.trim()
  const inner = trimmed.replace(/^\|/, '').replace(/\|$/, '')
  const cells: string[] = []
  let current = ''
  let inCode = false
  for (let i = 0; i < inner.length; i += 1) {
    const ch = inner[i]
    if (ch === '\\' && i + 1 < inner.length && inner[i + 1] === '|') {
      current += '|'
      i += 1
      continue
    }
    if (ch === '`') {
      inCode = !inCode
      current += ch
      continue
    }
    if (ch === '|' && !inCode) {
      cells.push(current.trim())
      current = ''
      continue
    }
    current += ch
  }
  cells.push(current.trim())
  return cells
}

function parseTableAlignments(line: string): Align[] | null {
  if (!line.includes('|')) return null
  const cells = splitTableRow(line)
  if (cells.length === 0) return null
  const aligns: Align[] = []
  for (const cell of cells) {
    if (!/^:?-{2,}:?$/.test(cell)) return null
    const left = cell.startsWith(':')
    const right = cell.endsWith(':')
    if (left && right) aligns.push('center')
    else if (right) aligns.push('right')
    else if (left) aligns.push('left')
    else aligns.push('')
  }
  return aligns
}

const FENCE_OPEN_RE = /^ {0,3}```([a-zA-Z0-9_-]*)\s*$/
const FENCE_CLOSE_RE = /^ {0,3}```\s*$/
const HR_RE = /^ {0,3}([-*_])(?:\s*\1){2,}\s*$/
const HEADING_RE = /^ {0,3}(#{1,4})\s+(.+?)\s*#*\s*$/
const QUOTE_RE = /^ {0,3}>\s?(.*)$/
const UL_RE = /^ {0,3}[-*+]\s+(.*)$/
const OL_RE = /^ {0,3}\d+[.)]\s+(.*)$/

function isBlockStarter(lines: string[], idx: number): boolean {
  const line = lines[idx] ?? ''
  if (!line.trim()) return true
  if (FENCE_OPEN_RE.test(line) || HR_RE.test(line) || HEADING_RE.test(line) || QUOTE_RE.test(line)) {
    return true
  }
  if (UL_RE.test(line) || OL_RE.test(line)) return true
  const nextLine = lines[idx + 1]
  if (line.includes('|') && nextLine !== undefined && parseTableAlignments(nextLine) !== null) {
    return true
  }
  return false
}

function renderBlocks(lines: string[]): string {
  const blocks: string[] = []
  let i = 0

  while (i < lines.length) {
    const line = lines[i] ?? ''

    if (!line.trim()) {
      i += 1
      continue
    }

    const fenceMatch = line.match(FENCE_OPEN_RE)
    if (fenceMatch) {
      const lang = fenceMatch[1] || 'code'
      const codeLines: string[] = []
      i += 1
      while (i < lines.length) {
        const codeLine = lines[i] ?? ''
        if (FENCE_CLOSE_RE.test(codeLine)) break
        codeLines.push(codeLine)
        i += 1
      }
      if (i < lines.length) i += 1
      blocks.push(
        `<div class="md-code-block"><div class="code-header"><span>${escapeAttr(lang)}</span></div><pre><code>${escapeHtml(codeLines.join('\n'))}</code></pre></div>`
      )
      continue
    }

    if (HR_RE.test(line)) {
      blocks.push('<hr class="md-hr" />')
      i += 1
      continue
    }

    const headingMatch = line.match(HEADING_RE)
    if (headingMatch && headingMatch[1] && headingMatch[2] !== undefined) {
      const level = headingMatch[1].length
      blocks.push(`<h${level} class="md-h${level}">${renderInline(headingMatch[2])}</h${level}>`)
      i += 1
      continue
    }

    const sepLine = lines[i + 1]
    if (line.includes('|') && sepLine !== undefined) {
      const aligns = parseTableAlignments(sepLine)
      if (aligns) {
        const headers = splitTableRow(line)
        const colCount = Math.max(headers.length, aligns.length)
        const alignClass = (idx: number) => (aligns[idx] ? ` class="md-align-${aligns[idx]}"` : '')
        const ths = Array.from({ length: colCount }, (_, idx) =>
          `<th${alignClass(idx)}>${renderInline(headers[idx] ?? '')}</th>`
        ).join('')

        const bodyRows: string[] = []
        i += 2
        while (i < lines.length) {
          const rowLine = lines[i] ?? ''
          if (!rowLine.trim() || !rowLine.includes('|') || FENCE_OPEN_RE.test(rowLine) || HEADING_RE.test(rowLine) || HR_RE.test(rowLine)) {
            break
          }
          const cells = splitTableRow(rowLine)
          const tds = Array.from({ length: colCount }, (_, idx) =>
            `<td${alignClass(idx)}>${renderInline(cells[idx] ?? '')}</td>`
          ).join('')
          bodyRows.push(`<tr>${tds}</tr>`)
          i += 1
        }
        const tbodyHtml = bodyRows.length ? `<tbody>${bodyRows.join('')}</tbody>` : ''
        blocks.push(
          `<div class="md-table-wrap"><table class="md-table"><thead><tr>${ths}</tr></thead>${tbodyHtml}</table></div>`
        )
        continue
      }
    }

    if (QUOTE_RE.test(line)) {
      const quoteLines: string[] = []
      while (i < lines.length) {
        const qm = (lines[i] ?? '').match(QUOTE_RE)
        if (!qm) break
        quoteLines.push(qm[1] ?? '')
        i += 1
      }
      blocks.push(`<blockquote class="md-quote">${renderBlocks(quoteLines)}</blockquote>`)
      continue
    }

    if (UL_RE.test(line)) {
      const items: string[] = []
      while (i < lines.length) {
        const um = (lines[i] ?? '').match(UL_RE)
        if (!um) break
        items.push(`<li class="md-li">${renderInline(um[1] ?? '')}</li>`)
        i += 1
      }
      blocks.push(`<ul class="md-ul">${items.join('')}</ul>`)
      continue
    }

    if (OL_RE.test(line)) {
      const items: string[] = []
      while (i < lines.length) {
        const om = (lines[i] ?? '').match(OL_RE)
        if (!om) break
        items.push(`<li class="md-li">${renderInline(om[1] ?? '')}</li>`)
        i += 1
      }
      blocks.push(`<ol class="md-ol">${items.join('')}</ol>`)
      continue
    }

    const paraLines: string[] = []
    while (i < lines.length) {
      const pLine = lines[i] ?? ''
      if (!pLine.trim() || isBlockStarter(lines, i)) break
      paraLines.push(pLine)
      i += 1
    }
    if (paraLines.length > 0) {
      blocks.push(`<p class="md-p">${paraLines.map(renderInline).join('<br />')}</p>`)
    } else {
      i += 1
    }
  }

  return blocks.join('')
}

export function renderSafeMarkdown(md: string): string {
  if (!md || !md.trim()) return ''
  const lines = md.replace(/\r\n?/g, '\n').split('\n')
  return sanitizeHtml(renderBlocks(lines))
}
