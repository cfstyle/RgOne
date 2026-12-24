import type { PluginItem, PluginMarketListResponse, PluginVersionItem } from '@/types/mcp'
import { useAuthStore } from '@/stores/auth'
import { useToast } from '@/composables/useToast'

// 前端统一 API 客户端封装（离线无 CDN，标准 fetch）
const API_BASE = '/api/v1'

export interface ApiResult<T = unknown> {
  success?: boolean
  data?: T
  message?: string
  detail?: string
  total?: number
  items?: T
}

export type UsageRankingDimension = 'user' | 'model'
export type UsageRankingRange = 'today' | '7d' | '30d' | 'all'
export type McpDepartmentRankingRange = 'today' | '7d' | '30d' | '90d'

export interface McpDepartmentRankingUser {
  emp_no: string
  name: string
  total_calls: number
  failed_calls: number
  rejected_calls: number
  distinct_tools: number
  last_called_at?: string | null
}

export interface McpDepartmentRankingItem {
  department: string
  total_calls: number
  success_calls: number
  failed_calls: number
  rejected_calls: number
  success_rate: number
  active_users: number
  total_employees: number
  adoption_rate: number | null
  avg_calls_per_user: number
  users: McpDepartmentRankingUser[]
}

export interface McpDepartmentRankingResponse {
  range: McpDepartmentRankingRange
  start_at?: string | null
  end_at?: string | null
  departments: McpDepartmentRankingItem[]
  summary: {
    total_departments: number
    total_employees: number
    active_users: number
    total_calls: number
    adoption_rate: number | null
  }
}

export interface WeeklyUsagePoint {
  week_key: string
  week_start: string
  week_end: string
  label: string
  total_tokens: number
  prompt_tokens: number
  completion_tokens: number
  request_count: number
  active_users: number
  wow_pct: number | null
  is_current_week: boolean
}
export type FeedbackCategory = 'suggestion' | 'bug' | 'wish'
export type FeedbackStatus = 'open' | 'resolved'

export interface FeedbackItem {
  id: number
  emp_no: string
  emp_name: string
  department: string
  category: FeedbackCategory
  content: string
  page_context: string
  status: FeedbackStatus
  admin_note: string | null
  created_at: string
  updated_at: string
}

export interface EmployeeTokenDetail {
  emp_no: string
  name: string
  department: string
  token_name: string
  api_key: string
  masked_key: string
  base_url: string
  provider_id: string
  provider_name: string
  api_protocol: string
  default_model: string
  status: string
  reset_count: number
  created_at: string
}

function getEmployeeToken(): string {
  return localStorage.getItem('rgone_emp_token') || ''
}

function getAdminToken(): string {
  return localStorage.getItem('rgone_admin_token') || ''
}

const AUTH_PUBLIC_ENDPOINTS = new Set(['/auth/login', '/auth/send-code', '/admin/login', '/auth/admin/login'])
let lastForbiddenToastAt = 0

function handleUnauthorizedResponse(endpoint: string, useAdminAuth: boolean) {
  const path = endpoint.split('?')[0] || ''
  if (AUTH_PUBLIC_ENDPOINTS.has(path)) {
    return
  }
  const authStore = useAuthStore()
  if (useAdminAuth) {
    authStore.handleAdminSessionExpired()
    return
  }
  authStore.handleSessionExpired()
}

export async function request<T = unknown>(
  endpoint: string,
  options: RequestInit = {},
  useAdminAuth: boolean = false
): Promise<T> {
  const url = `${API_BASE}${endpoint}`
  const headers = new Headers(options.headers || {})

  if (!headers.has('Content-Type') && !(options.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }

  const token = useAdminAuth ? getAdminToken() : getEmployeeToken()
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  const res = await fetch(url, {
    ...options,
    headers,
  })

  // 严格区分 401 与 403：仅 401 触发登录过期处理，403 全局节流提示无权限错误
  if (res.status === 401) {
    handleUnauthorizedResponse(endpoint, useAdminAuth)
  }

  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const errorMsg = data.detail || data.message || `请求失败 (${res.status})`
    if (res.status === 403) {
      const now = Date.now()
      if (now - lastForbiddenToastAt > 3000) {
        lastForbiddenToastAt = now
        useToast().error(errorMsg)
      }
    }
    throw new Error(errorMsg)
  }
  return data
}

// ---------------- 员工与公共接口 ----------------
export const api = {
  // 引导与模型
  getModels: () => request('/guide/models'),
  getGatewayStatus: () => request('/guide/status'),
  getRecommendedInstaller: () => request('/guide/recommended-installer'),
  getHeroVideo: () => request('/guide/hero-video'),
  getCordisPatchUrl: () => `${API_BASE}/guide/cordis-patch-yml`,
  downloadCordisPatch: async (): Promise<{ blob: Blob; hasMcp: boolean }> => {
    const headers = new Headers()
    const empToken = getEmployeeToken()
    if (empToken) {
      headers.set('Authorization', `Bearer ${empToken}`)
    }
    const res = await fetch(`${API_BASE}/guide/cordis-patch-yml`, { headers })
    if (res.status === 401) {
      handleUnauthorizedResponse('/guide/cordis-patch-yml', false)
    }
    if (!res.ok) {
      throw new Error(`下载补丁失败 (${res.status})`)
    }
    return { blob: await res.blob(), hasMcp: res.headers.get('X-RgOne-MCP-Status') === 'included' }
  },
  getCordisPatchText: async (
    signal?: AbortSignal
  ): Promise<{ text: string; hasMcp: boolean; mcpStatus: string }> => {
    const headers = new Headers()
    const empToken = getEmployeeToken()
    if (empToken) {
      headers.set('Authorization', `Bearer ${empToken}`)
    }
    const res = await fetch(`${API_BASE}/guide/cordis-patch-yml`, { headers, signal })
    if (res.status === 401) {
      handleUnauthorizedResponse('/guide/cordis-patch-yml', false)
    }
    if (!res.ok) {
      throw new Error(`获取配置补丁失败 (${res.status})`)
    }
    const mcpStatus = res.headers.get('X-RgOne-MCP-Status') || ''
    return {
      text: await res.text(),
      hasMcp: mcpStatus === 'included',
      mcpStatus,
    }
  },

  // 插件市场 (DSH Plugin Market)
  getMarketPlugins: (params?: { q?: string; category?: string }) => {
    const search = new URLSearchParams()
    if (params?.q) search.set('q', params.q)
    if (params?.category && params.category !== '全部') search.set('category', params.category)
    const qs = search.toString()
    return request<PluginMarketListResponse>(`/market/plugins${qs ? `?${qs}` : ''}`)
  },
  getMarketPluginDetail: (id: number) => request<PluginItem>(`/market/plugins/${id}`),
  recordPluginDownloadHit: (id: number) =>
    request<{ id: number; downloads: number }>(`/market/plugins/${id}/download-hit`, {
      method: 'POST',
    }),
  getMyPluginSubmissions: () => request<{ items: PluginItem[] }>('/market/my-submissions'),
  submitPlugin: (formData: FormData) =>
    request<{ message: string; plugin: PluginItem }>('/market/submissions', {
      method: 'POST',
      body: formData,
    }),

  // 统一认证与验证码
  sendVerifyCode: (account: string) =>
    request('/auth/send-code', {
      method: 'POST',
      body: JSON.stringify({ account }),
    }),
  unifiedLogin: (data: { account: string; password?: string; code?: string }) =>
    request('/auth/login', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  // 认证与核验（兼容旧接口）
  lookupEmployee: (emp_no: string) =>
    request('/auth/emp/lookup', {
      method: 'POST',
      body: JSON.stringify({ emp_no }),
    }),
  verifyEmployee: (emp_no: string, name: string) =>
    request('/auth/emp/verify', {
      method: 'POST',
      body: JSON.stringify({ emp_no, name }),
    }),

  // 我的工作台
  getMyToken: (signal?: AbortSignal) => request<EmployeeTokenDetail>('/me/token', { signal }),
  claimMyToken: (signal?: AbortSignal) => request<EmployeeTokenDetail>('/me/token/claim', { method: 'POST', signal }),
  resetMyToken: (signal?: AbortSignal) => request<EmployeeTokenDetail>('/me/token/reset', { method: 'POST', signal }),

  // 极细用量看板
  getUsageOverview: (range: string = '7d') => request(`/me/usage/overview?range=${range}`),
  getUsageTrend: (range: string = '7d') => request(`/me/usage/trend?range=${range}`),
  getUsageModels: (range: string = '7d') => request(`/me/usage/models?range=${range}`),
  getUsageLogs: (page: number = 1, page_size: number = 15, model_name?: string) => {
    let q = `/me/usage/logs?page=${page}&page_size=${page_size}`
    if (model_name) q += `&model_name=${encodeURIComponent(model_name)}`
    return request(q)
  },
  triggerUsageSync: () => request('/me/usage/sync', { method: 'POST' }),

  // 资料与安装包
  getFiles: (category?: string) => request(category ? `/files?category=${category}` : '/files'),
  getFileDownloadUrl: (id: number) => `${API_BASE}/files/download/${id}`,

  // 案例文章
  getArticles: (category?: string, keyword?: string, page: number = 1) => {
    let q = `/articles?page=${page}&page_size=12`
    if (category) q += `&category=${encodeURIComponent(category)}`
    if (keyword) q += `&keyword=${encodeURIComponent(keyword)}`
    return request(q)
  },
  getArticleDetail: (id: number) => request(`/articles/${id}`),

  // 用户反馈
  submitFeedback: (data: { category: FeedbackCategory; content: string; page_context?: string }) =>
    request<{ success: boolean; item: FeedbackItem }>('/feedback', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  // ---------------- 管理员接口 ----------------
  adminLogin: (username: string, password: string) =>
    request(
      '/auth/admin/login',
      {
        method: 'POST',
        body: JSON.stringify({ username, password }),
      },
      false
    ),

  getAdminOverview: () => request('/admin/overview', {}, true),
  getAdminUsageRanking: (dimension: UsageRankingDimension, range: UsageRankingRange, signal: AbortSignal) =>
    request<ApiResult<unknown>>(`/admin/usage/ranking?dimension=${dimension}&range=${range}`, { signal }, true),
  getAdminMcpDepartmentRanking: (
    range: McpDepartmentRankingRange = '30d',
    signal?: AbortSignal
  ) =>
    request<{ success: boolean; data: McpDepartmentRankingResponse }>(
      `/admin/mcp/department-ranking?range=${range}`,
      { signal },
      true
    ),
  getAdminWeeklyUsageTrend: (weeks: number = 12, signal?: AbortSignal) =>
    request<{ success: boolean; data: WeeklyUsagePoint[] }>(
      `/admin/usage/weekly-trend?weeks=${weeks}`,
      { signal },
      true
    ),
  getAdminEmployeeNameMap: (signal?: AbortSignal) =>
    request<Record<string, string>>('/admin/employees/name-map', { signal }, true),
  getAdminEmployeeAnalytics: (
    empNo: string,
    range: '7d' | '30d' | '90d' = '30d',
    signal?: AbortSignal
  ) =>
    request<{
      success: boolean
      data: {
        range: '7d' | '30d' | '90d'
        employee: {
          emp_no: string
          name: string
          department: string
          job_title: string | null
          is_active: boolean
          admin_role: 'super_admin' | 'operator' | 'auditor' | null
          found: boolean
        }
        token: {
          has_token: boolean
          status: string | null
          unlimited_quota: boolean
          token_quota: number | null
        }
        summary: {
          total_tokens: number
          prompt_tokens: number
          completion_tokens: number
          request_count: number
          avg_latency_ms: number
        }
        daily_trend: Array<{
          date: string
          total_tokens: number
          prompt_tokens: number
          completion_tokens: number
          request_count: number
        }>
        model_breakdown: Array<{
          model_name: string
          total_tokens: number
          request_count: number
          share_pct: number
        }>
      }
    }>(`/admin/employees/${encodeURIComponent(empNo)}/analytics?range=${range}`, { signal }, true),
  adminSyncLogs: () =>
    request(
      '/admin/logs/sync',
      {
        method: 'POST',
      },
      true
    ),
  getAdminSettings: () => request('/admin/settings', {}, true),
  updateAdminSettings: (data: Record<string, unknown>) =>
    request(
      '/admin/settings',
      {
        method: 'PUT',
        body: JSON.stringify(data),
      },
      true
    ),
  testGateway: (data: Record<string, unknown> = {}) =>
    request(
      '/admin/test-gateway',
      {
        method: 'POST',
        body: JSON.stringify(data),
      },
      true
    ),

  // 员工管理
  getAdminEmployees: (page: number = 1, keyword?: string, adminRole?: string) => {
    const search = new URLSearchParams()
    search.set('page', String(page))
    search.set('page_size', '15')
    if (keyword) search.set('keyword', keyword)
    if (adminRole && adminRole !== 'all') search.set('admin_role', adminRole)
    return request(`/admin/employees?${search.toString()}`, {}, true)
  },
  createEmployee: (data: Record<string, unknown>) =>
    request(
      '/admin/employees',
      {
        method: 'POST',
        body: JSON.stringify(data),
      },
      true
    ),
  updateEmployee: (id: number, data: Record<string, unknown>) =>
    request(
      `/admin/employees/${id}`,
      {
        method: 'PUT',
        body: JSON.stringify(data),
      },
      true
    ),
  deleteEmployee: (id: number) =>
    request(
      `/admin/employees/${id}`,
      {
        method: 'DELETE',
      },
      true
    ),
  retryDisableEmployeeToken: (id: number) =>
    request(
      `/admin/employees/${id}/retry-disable-token`,
      {
        method: 'POST',
      },
      true
    ),
  retryHubSync: (id: number) =>
    request(
      `/admin/employees/${id}/retry-hub-sync`,
      {
        method: 'POST',
      },
      true
    ),
  getEmployeeTemplateUrl: () => `${API_BASE}/admin/employees/template`,
  importEmployees: (formData: FormData) =>
    request(
      '/admin/employees/import',
      {
        method: 'POST',
        body: formData,
      },
      true
    ),
  syncOaEmployees: () =>
    request<{
      success: boolean
      message: string
      data?: {
        fetched: number
        updated: number
        deactivated: number
        skipped: number
        snapshot_date: string
        warnings?: string[]
      }
    }>(
      '/admin/employees/sync-oa',
      {
        method: 'POST',
      },
      true
    ),

  // Token 管理
  getAdminTokens: (page: number = 1, keyword?: string, status_filter?: string) => {
    let q = `/admin/tokens?page=${page}&page_size=15`
    if (keyword) q += `&keyword=${encodeURIComponent(keyword)}`
    if (status_filter) q += `&status_filter=${status_filter}`
    return request(q, {}, true)
  },
  toggleTokenStatus: (id: number, status: string) =>
    request(
      `/admin/tokens/${id}/status`,
      {
        method: 'PUT',
        body: JSON.stringify({ status }),
      },
      true
    ),
  updateTokenQuota: (
    id: number,
    payload: { unlimited_quota: boolean; token_quota?: number | null }
  ) =>
    request(
      `/admin/tokens/${id}/quota`,
      {
        method: 'PUT',
        body: JSON.stringify(payload),
      },
      true
    ),
  adminResetToken: (id: number) =>
    request(
      `/admin/tokens/${id}/reset`,
      {
        method: 'POST',
      },
      true
    ),

  // 资料上传与删除
  uploadFile: (formData: FormData) =>
    request(
      '/admin/files/upload',
      {
        method: 'POST',
        body: formData,
      },
      true
    ),
  updateFileMeta: (id: number, data: Record<string, unknown>) =>
    request(
      `/admin/files/${id}`,
      {
        method: 'PUT',
        body: JSON.stringify(data),
      },
      true
    ),
  deleteFile: (id: number) =>
    request(
      `/admin/files/${id}`,
      {
        method: 'DELETE',
      },
      true
    ),

  // 案例文章管理
  getAdminArticles: (page: number = 1, keyword?: string, reviewStatus?: string) => {
    let q = `/admin/articles?page=${page}&page_size=15`
    if (keyword) q += `&keyword=${encodeURIComponent(keyword)}`
    if (reviewStatus && reviewStatus !== 'all') q += `&review_status=${encodeURIComponent(reviewStatus)}`
    return request(q, {}, true)
  },
  getAdminArticleDetail: (id: number) => request(`/admin/articles/${id}`, {}, true),
  reviewAdminArticle: (id: number, data: { action: 'approve' | 'reject'; comment?: string }) =>
    request<{ success: boolean; id: number; review_status: string; is_published: boolean; review_comment?: string | null }>(
      `/admin/articles/${id}/review`,
      {
        method: 'POST',
        body: JSON.stringify(data),
      },
      true
    ),
  createArticle: (data: Record<string, unknown>) =>
    request(
      '/admin/articles',
      {
        method: 'POST',
        body: JSON.stringify(data),
      },
      true
    ),
  updateArticle: (id: number, data: Record<string, unknown>) =>
    request(
      `/admin/articles/${id}`,
      {
        method: 'PUT',
        body: JSON.stringify(data),
      },
      true
    ),
  deleteArticle: (id: number) =>
    request(
      `/admin/articles/${id}`,
      {
        method: 'DELETE',
      },
      true
    ),
  uploadArticleImage: (formData: FormData) =>
    request(
      '/admin/articles/upload-image',
      {
        method: 'POST',
        body: formData,
      },
      true
    ),

  // 管理端：用户反馈
  getAdminFeedback: (statusFilter?: FeedbackStatus) => {
    const q = statusFilter ? `/admin/feedback?status=${encodeURIComponent(statusFilter)}` : '/admin/feedback'
    return request<{ success: boolean; total: number; open_count: number; items: FeedbackItem[] }>(q, {}, true)
  },
  updateAdminFeedback: (id: number, data: { status?: FeedbackStatus; admin_note?: string }) =>
    request<{ success: boolean; item: FeedbackItem }>(
      `/admin/feedback/${id}`,
      {
        method: 'PATCH',
        body: JSON.stringify(data),
      },
      true
    ),

  // 管理端：插件市场治理
  syncBuiltinPlugins: (signal?: AbortSignal) =>
    request<{ synced: string[]; skipped: { reason: string }[]; failed: { reason: string }[] }>(
      '/admin/plugins/sync-builtin', { method: 'POST', signal }, true,
    ),
  publishPluginDependency: (formData: FormData, signal?: AbortSignal) =>
    request<{ message: string; name: string; version: string; publish_status: string }>(
      '/admin/plugins/publish-dependency',
      { method: 'POST', body: formData, signal },
      true
    ),
  adminPublishPlugin: (formData: FormData, signal?: AbortSignal) =>
    request<{
      message: string
      publish_status: string
      plugin: PluginItem
      version: PluginVersionItem
    }>(
      '/admin/plugins/publish',
      { method: 'POST', body: formData, signal },
      true
    ),
  getAdminPlugins: (statusFilter: string = 'all') =>
    request<{ items: PluginItem[] }>(
      `/admin/plugins?status_filter=${encodeURIComponent(statusFilter)}`,
      {},
      true
    ),
  approvePluginVersion: (
    versionId: number,
    data: { comment?: string; allow_lifecycle_scripts?: boolean }
  ) =>
    request<{ message: string; publish_status: string; plugin: PluginItem }>(
      `/admin/plugins/versions/${versionId}/approve`,
      {
        method: 'POST',
        body: JSON.stringify(data),
      },
      true
    ),
  rejectPluginVersion: (versionId: number, comment: string) =>
    request<{ message: string; plugin: PluginItem }>(
      `/admin/plugins/versions/${versionId}/reject`,
      {
        method: 'POST',
        body: JSON.stringify({ comment }),
      },
      true
    ),
  updateAdminPlugin: (
    pluginId: number,
    data: { status?: string; sort_weight?: number; category?: string; display_name?: string }
  ) =>
    request<PluginItem>(
      `/admin/plugins/${pluginId}`,
      {
        method: 'PATCH',
        body: JSON.stringify(data),
      },
      true
    ),

  // 员工后台角色授权与安全审计日志
  updateEmployeeAdminRole: (empId: number, role: 'none' | 'auditor' | 'operator' | 'super_admin' | null) =>
    request<{ success: boolean; message: string; emp_no: string; admin_role: string | null }>(
      `/admin/employees/${empId}/admin-role`,
      {
        method: 'PUT',
        body: JSON.stringify({ role }),
      },
      true
    ),
  getAdminShares: (params: {
    page?: number
    page_size?: number
    keyword?: string
    status?: string
    access_scope?: string
    sort_by?: string
  }) => {
    const search = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && String(v).trim() !== '') {
        search.set(k, String(v))
      }
    })
    const qs = search.toString()
    return request<{
      success: boolean
      summary: {
        total_count: number
        active_count: number
        revoked_count: number
        total_views: number
        total_likes: number
        top_title: string
        top_short_code: string
        top_views: number
      }
      total: number
      page: number
      page_size: number
      items: Array<{
        id: number
        short_code: string
        title: string
        description: string
        emp_no: string
        emp_name: string
        department: string
        access_scope: string
        view_count: number
        like_count: number
        is_revoked: boolean
        is_expired: boolean
        expires_at: string | null
        created_at: string
      }>
    }>(`/admin/shares${qs ? `?${qs}` : ''}`, {}, true)
  },
  forceRevokeAdminShare: (shareId: number, reason?: string) =>
    request<{ success: boolean; message: string }>(
      `/admin/shares/${shareId}/revoke`,
      {
        method: 'POST',
        body: JSON.stringify({ reason: reason || '' }),
      },
      true
    ),
  restoreAdminShare: (shareId: number) =>
    request<{ success: boolean; message: string }>(
      `/admin/shares/${shareId}/restore`,
      {
        method: 'POST',
      },
      true
    ),
  getAdminAuditLogs: (params: {
    page?: number
    page_size?: number
    start_time?: string
    end_time?: string
    actor_id?: string
    category?: string
    result?: string
    action?: string
    keyword?: string
  }) => {
    const search = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && String(v).trim() !== '') {
        search.set(k, String(v))
      }
    })
    const qs = search.toString()
    return request<{
      success: boolean
      total: number
      page: number
      page_size: number
      items: Array<{
        id: number
        occurred_at: string
        actor_type: string
        actor_id: string
        actor_name: string
        actor_role: string
        action: string
        category: string
        result: string
        target_type: string | null
        target_id: string | null
        target_name: string | null
        detail: Record<string, unknown>
        detail_json: string
        ip: string
        user_agent: string
        request_id: string
        error_reason: string | null
      }>
    }>(`/admin/audit-logs${qs ? `?${qs}` : ''}`, {}, true)
  },
  exportAdminAuditLogsCsv: async (params: {
    start_time?: string
    end_time?: string
    actor_id?: string
    category?: string
    result?: string
    action?: string
    keyword?: string
  }): Promise<void> => {
    const search = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && String(v).trim() !== '') {
        search.set(k, String(v))
      }
    })
    const headers = new Headers()
    const token = getAdminToken()
    if (token) headers.set('Authorization', `Bearer ${token}`)
    const qs = search.toString()
    const res = await fetch(`${API_BASE}/admin/audit-logs/export${qs ? `?${qs}` : ''}`, { headers })
    if (res.status === 401) {
      handleUnauthorizedResponse('/admin/audit-logs/export', true)
    }
    if (!res.ok) {
      const errData = await res.json().catch(() => ({}))
      throw new Error(errData.detail || `导出失败 (${res.status})`)
    }
    const blob = await res.blob()
    const disp = res.headers.get('Content-Disposition') || ''
    const match = disp.match(/filename="?([^"]+)"?/)
    const filename = match?.[1] || 'rgone_audit_logs.csv'
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    URL.revokeObjectURL(url)
  },
}
