import { request } from '@/api'
import { formatBeijingTime } from '@/utils/datetime'

export interface ShareChartItem {
  id: string
  title: string
  option: Record<string, unknown>
  summary?: Record<string, unknown> | null
}

export interface ShareServiceItem {
  id: string
  name: string
}

export interface SharePayload {
  question: string
  markdown: string
  charts: ShareChartItem[]
  used_services: ShareServiceItem[]
}

export interface ShareDraft extends SharePayload {
  suggested_title?: string
}

export type ShareAccessScope = 'intranet' | 'login'

export interface ShareSummary {
  short_code: string
  share_url: string
  external_share_url?: string
  title: string
  description: string
  access_scope: ShareAccessScope
  view_count: number
  like_count: number
  is_revoked: boolean
  is_expired?: boolean
  expires_at: string | null
  created_at: string
  updated_at: string
  used_services: ShareServiceItem[]
  emp_no?: string
  emp_name?: string
  department?: string
}

export interface PublicShareDetail extends ShareSummary {
  emp_no: string
  emp_name: string
  department: string
  payload: SharePayload
}

export interface ShareListResponse {
  total: number
  page: number
  page_size: number
  items: ShareSummary[]
}

export class SharePublicError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'SharePublicError'
    this.status = status
  }
}

export function formatPrimaryDepartment(department?: string | null): string {
  const raw = (department || '').trim()
  if (!raw) return ''
  return raw.split(/\s*[·/\->／]+\s*/)[0]?.trim() || raw
}

export function formatShareTimestamp(input?: string | number | Date | null): string {
  const formatted = formatBeijingTime(input, '')
  if (!formatted) return ''
  return formatted.replace(/^(\d{4})-(\d{2})-(\d{2})/, '$1/$2/$3')
}

export function buildShareCopyText(title: string, shareUrl: string): string {
  return `【One】${title} — ${shareUrl}`
}

export function createShare(body: {
  title: string
  description: string
  payload: SharePayload
  access_scope: ShareAccessScope
  expires_at: string | null
}): Promise<ShareSummary> {
  return request<ShareSummary>('/shares', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function listMyShares(params: {
  q?: string
  status?: 'all' | 'active' | 'revoked'
  page?: number
  page_size?: number
} = {}): Promise<ShareListResponse> {
  const qs = new URLSearchParams()
  if (params.q?.trim()) qs.set('q', params.q.trim())
  if (params.status && params.status !== 'all') qs.set('status', params.status)
  if (params.page) qs.set('page', String(params.page))
  if (params.page_size) qs.set('page_size', String(params.page_size))
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return request<ShareListResponse>(`/shares/mine${suffix}`)
}

export function updateShare(
  code: string,
  body: {
    title?: string
    description?: string
    access_scope?: ShareAccessScope
    expires_at?: string | null
    is_revoked?: boolean
  }
): Promise<ShareSummary> {
  return request<ShareSummary>(`/shares/${encodeURIComponent(code)}`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })
}

export function deleteShare(code: string): Promise<{ deleted: boolean; short_code: string }> {
  return request<{ deleted: boolean; short_code: string }>(`/shares/${encodeURIComponent(code)}`, {
    method: 'DELETE',
  })
}

export interface SubmitShareToCaseResult {
  article_id: number
  title: string
  review_status: string
}

export function submitShareToCase(
  code: string,
  body?: { category?: string; tags?: string[] }
): Promise<SubmitShareToCaseResult> {
  return request<SubmitShareToCaseResult>(`/shares/${encodeURIComponent(code)}/submit-case`, {
    method: 'POST',
    body: JSON.stringify(body || {}),
  })
}

export interface SharePolishResponse {
  title: string
  description: string
  markdown: string
}

export function polishShareDraft(body: {
  question: string
  markdown: string
  title: string
  chart_ids: string[]
  charts?: Array<{ id: string; title: string }>
}): Promise<SharePolishResponse> {
  return request<SharePolishResponse>('/shares/polish', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

function getViewerToken(): string {
  return localStorage.getItem('rgone_emp_token') || localStorage.getItem('rgone_admin_token') || ''
}

export async function getPublicShare(
  code: string,
  options?: { trackView?: boolean }
): Promise<PublicShareDetail> {
  const headers = new Headers()
  const token = getViewerToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const query = options?.trackView === false ? '?track_view=false' : ''
  const res = await fetch(`/api/v1/shares/public/${encodeURIComponent(code)}${query}`, { headers })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    throw new SharePublicError(res.status, data.detail || data.message || `加载失败 (${res.status})`)
  }
  return data as PublicShareDetail
}

export async function likePublicShare(code: string): Promise<{ short_code: string; like_count: number }> {
  const headers = new Headers({ 'Content-Type': 'application/json' })
  const token = getViewerToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const res = await fetch(`/api/v1/shares/public/${encodeURIComponent(code)}/like`, {
    method: 'POST',
    headers,
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    throw new SharePublicError(res.status, data.detail || data.message || `点赞失败 (${res.status})`)
  }
  return data as { short_code: string; like_count: number }
}
