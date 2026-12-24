import { useAuthStore } from '@/stores/auth'
import type {
  AdminGrant,
  AdminGrantCreate,
  AdminGrantsParams,
  AdminGrantsResponse,
  AuditLogsParams,
  AuditLogsResponse,
  AuditTracesParams,
  AuditTracesResponse,
  ConnectionTestResponse,
  DaasBizAclBackupsResponse,
  DaasBizAclRollbackResponse,
  DaasBizAclSaveRequest,
  DaasBizAclSaveResponse,
  DaasBizAclValidateResponse,
  DaasBizBusinessAcl,
  DashboardSummary,
  DeveloperGuideResponse,
  McpBindingResponse,
  McpAnalyticsRange,
  McpAnalyticsResponse,
  McpService,
  McpToggleResponse,
  McpToolAnalyticsSummaryResponse,
  McpUsageStatsResponse,
  McpUserAnalyticsRange,
  McpUserAnalyticsSummaryResponse,
  PermissionRequest,
  PermissionRequestCreate,
  PermissionRequestReview,
  PluginInspectResult,
  PortalCapabilitiesQuery,
  PortalCapabilityCard,
  PortalCapabilityDetail,
  PortalOverview,
  RefreshResponse,
  RegisteredTool,
  ServiceAdminDryRunRequest,
  ServiceAdminDryRunResponse,
  ServiceAdminRulesResponse,
  ServiceEnvConfigResponse,
  ServiceEnvItemInput,
  ServiceEnvUpdateRequest,
  ServiceMetadataUpdateRequest,
  ServiceRegistrationRequest,
  ServiceRestartResponse,
  ServiceStatus,
  SystemStatusResponse,
  ToolExecuteResponse,
  ToolPolicyUpdateRequest,
  UserMcpPermissionsResponse,
  UserMcpUsageSummary,
  UserClientConfig,
  UserMcpDetail,
} from '@/types/mcp'

const MCP_API_BASE = '/mcp-api/v1'
const DEFAULT_TIMEOUT_MS = 15_000
const LONG_TIMEOUT_MS = 120_000
const ENGINE_DOWN_STATUS_CODES = new Set([502, 503, 504])

type McpAuthScope = 'portal' | 'admin'

export interface McpRequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  params?: Record<string, string | number | boolean | undefined>
  body?: unknown
  formData?: FormData
  signal?: AbortSignal
  timeoutMs?: number
  isolateUnauthorized?: boolean
}

type WorkbenchRequestOptions = Pick<McpRequestOptions, 'signal' | 'isolateUnauthorized'>

export class McpEngineError extends Error {
  status: number
  isEngineDown: boolean
  detail?: string

  constructor(
    message: string,
    status: number = 0,
    isEngineDown: boolean = false,
    detail?: string
  ) {
    super(message)
    this.name = 'McpEngineError'
    this.status = status
    this.isEngineDown = isEngineDown
    this.detail = detail
  }
}

export function isMcpEngineUnavailable(err: unknown): boolean {
  if (err instanceof McpEngineError) {
    return err.isEngineDown
  }
  return false
}

export function getMcpErrorMessage(err: unknown, fallback = '请求失败'): string {
  if (err instanceof McpEngineError) {
    return err.message || fallback
  }
  if (err instanceof Error) {
    return err.message || fallback
  }
  return fallback
}

function getScopedToken(scope: McpAuthScope): string {
  // 严格按路由作用域隔离 Token：门户只读员工 Token，管理端只读管理员 Token
  if (scope === 'admin') {
    return localStorage.getItem('rgone_admin_token') || ''
  }
  return localStorage.getItem('rgone_emp_token') || ''
}

function handleUnauthorized(scope: McpAuthScope): McpEngineError {
  if (scope === 'admin') {
    // 禁止因为下游 hub-core 密钥未对齐或 401 而踢出 RgOne 主站管理员，改为在 MCP 治理区域内联降级提示
    return new McpEngineError(
      'MCP 引擎鉴权未通过（401），请核对 HUB_RGONE_JWT_SECRET 与 RgOne 的 JWT_SECRET 是否一致',
      401,
      true
    )
  }
  const authStore = useAuthStore()
  authStore.handleSessionExpired()
  return new McpEngineError('登录已过期，请重新登录', 401, false)
}

function buildUrl(
  path: string,
  params?: Record<string, string | number | boolean | undefined>
): string {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  const base = `${MCP_API_BASE}${normalizedPath}`
  if (!params) return base

  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') {
      search.set(key, String(value))
    }
  }
  const qs = search.toString()
  return qs ? `${base}?${qs}` : base
}

function extractErrorMessage(payload: unknown, fallback: string): string {
  if (typeof payload === 'object' && payload !== null) {
    const obj = payload as Record<string, unknown>
    if (typeof obj.detail === 'string' && obj.detail.trim()) return obj.detail
    if (typeof obj.message === 'string' && obj.message.trim()) return obj.message
    if (typeof obj.error === 'string' && obj.error.trim()) return obj.error
  }
  return fallback
}

function createCombinedSignal(
  timeoutMs: number,
  externalSignal?: AbortSignal
): { signal: AbortSignal; cleanup: () => void; isTimeout: () => boolean } {
  const controller = new AbortController()
  let timedOut = false
  const timer = window.setTimeout(() => {
    timedOut = true
    controller.abort()
  }, timeoutMs)

  const onExternalAbort = () => {
    controller.abort()
  }

  if (externalSignal) {
    if (externalSignal.aborted) {
      controller.abort()
    } else {
      externalSignal.addEventListener('abort', onExternalAbort, { once: true })
    }
  }

  return {
    signal: controller.signal,
    isTimeout: () => timedOut,
    cleanup: () => {
      window.clearTimeout(timer)
      if (externalSignal) {
        externalSignal.removeEventListener('abort', onExternalAbort)
      }
    },
  }
}

async function mcpFetch<T>(
  scope: McpAuthScope,
  path: string,
  options: McpRequestOptions = {}
): Promise<T> {
  const method = options.method || 'GET'
  const url = buildUrl(path, options.params)
  const headers = new Headers()

  if (!options.formData && options.body !== undefined) {
    headers.set('Content-Type', 'application/json')
  }

  const token = getScopedToken(scope)
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  const { signal, cleanup, isTimeout } = createCombinedSignal(
    options.timeoutMs ?? DEFAULT_TIMEOUT_MS,
    options.signal
  )

  try {
    const fetchOptions: RequestInit = {
      method,
      headers,
      body: options.formData
        ? options.formData
        : options.body !== undefined
          ? JSON.stringify(options.body)
          : undefined,
      signal,
    }
    if (method === 'GET') {
      fetchOptions.cache = 'no-store'
    }
    const response = await fetch(url, fetchOptions)

    if (response.status === 401) {
      if (options.isolateUnauthorized) {
        throw new McpEngineError('MCP 服务认证暂不可用', 401)
      }
      throw handleUnauthorized(scope)
    }

    if (ENGINE_DOWN_STATUS_CODES.has(response.status)) {
      throw new McpEngineError(
        `能力引擎暂不可用 (HTTP ${response.status})`,
        response.status,
        true
      )
    }

    if (response.status === 204) {
      return undefined as T
    }

    const contentType = (response.headers.get('content-type') || '').toLowerCase()
    if (response.ok && contentType.includes('text/html')) {
      throw new McpEngineError(
        '未命中能力引擎代理，请确认通过 Nginx 或 Vite 5173 访问',
        502,
        true
      )
    }

    const payload = contentType.includes('application/json')
      ? await response.json().catch(() => null)
      : await response.text().catch(() => '')

    if (!response.ok) {
      const msg = extractErrorMessage(
        payload,
        typeof payload === 'string' && payload.trim()
          ? payload
          : `请求失败 (${response.status})`
      )
      throw new McpEngineError(msg, response.status, false, msg)
    }

    return payload as T
  } catch (err: unknown) {
    if (err instanceof McpEngineError) {
      throw err
    }
    if (err instanceof DOMException && err.name === 'AbortError') {
      if (isTimeout()) {
        throw new McpEngineError('连接能力引擎超时，请稍后重试', 504, true)
      }
      throw err
    }
    throw new McpEngineError('无法连接能力引擎服务，请确认 hub-core 是否已启动', 503, true)
  } finally {
    cleanup()
  }
}

async function mcpFetchBlob(scope: McpAuthScope, path: string): Promise<Blob> {
  const url = buildUrl(path)
  const headers = new Headers()
  const token = getScopedToken(scope)
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  const { signal, cleanup, isTimeout } = createCombinedSignal(LONG_TIMEOUT_MS)
  try {
    const response = await fetch(url, { method: 'GET', headers, signal })
    if (response.status === 401) {
      throw handleUnauthorized(scope)
    }
    if (ENGINE_DOWN_STATUS_CODES.has(response.status)) {
      throw new McpEngineError(`能力引擎暂不可用 (HTTP ${response.status})`, response.status, true)
    }
    if (!response.ok) {
      throw new McpEngineError(`下载失败 (${response.status})`, response.status, false)
    }
    return await response.blob()
  } catch (err: unknown) {
    if (err instanceof McpEngineError) throw err
    if (err instanceof DOMException && err.name === 'AbortError' && isTimeout()) {
      throw new McpEngineError('下载模板超时', 504, true)
    }
    throw new McpEngineError('无法连接能力引擎服务', 503, true)
  } finally {
    cleanup()
  }
}

// ============================================================================
// 门户接口 (Portal Track - 只读 rgone_emp_token)
// ============================================================================

export function getPortalOverview(signal?: AbortSignal): Promise<PortalOverview> {
  return mcpFetch<PortalOverview>('portal', '/portal/overview', { signal })
}

export function getPortalMyUsage(
  signal?: AbortSignal,
  isolateUnauthorized?: boolean,
): Promise<UserMcpUsageSummary> {
  return mcpFetch<UserMcpUsageSummary>('portal', '/portal/my-usage', {
    signal,
    isolateUnauthorized,
  })
}

export function getPortalCapabilities(
  params?: PortalCapabilitiesQuery,
  signal?: AbortSignal,
  isolateUnauthorized?: boolean
): Promise<PortalCapabilityCard[]> {
  return mcpFetch<PortalCapabilityCard[]>('portal', '/portal/capabilities', {
    params: params ? { ...params } : undefined,
    signal,
    isolateUnauthorized,
  })
}

export function getPortalCapabilityDetail(
  id: string,
  signal?: AbortSignal,
  isolateUnauthorized?: boolean,
): Promise<PortalCapabilityDetail> {
  return mcpFetch<PortalCapabilityDetail>(
    'portal',
    `/portal/capabilities/${encodeURIComponent(id)}`,
    { signal, isolateUnauthorized }
  )
}

export function getPortalMyConfig(
  userId?: string,
  signal?: AbortSignal
): Promise<UserClientConfig> {
  return mcpFetch<UserClientConfig>('portal', '/portal/my-config', {
    params: { user_id: userId },
    signal,
  })
}

export function getPortalMyGrants(
  userId?: string,
  signal?: AbortSignal
): Promise<{ user_id: string; granted_tool_ids: string[] }> {
  return mcpFetch<{ user_id: string; granted_tool_ids: string[] }>(
    'portal',
    '/portal/my-grants',
    {
      params: { user_id: userId },
      signal,
    }
  )
}

export function createPortalPermissionRequest(
  data: PermissionRequestCreate
): Promise<PermissionRequest> {
  return mcpFetch<PermissionRequest>('portal', '/portal/permission-requests', {
    method: 'POST',
    body: data,
  })
}

export function getPortalMyRequests(
  userId?: string,
  signal?: AbortSignal
): Promise<PermissionRequest[]> {
  return mcpFetch<PermissionRequest[]>('portal', '/portal/my-requests', {
    params: { user_id: userId },
    signal,
  })
}

export function getPortalMyMcps(
  probe: boolean = true,
  signal?: AbortSignal,
  isolateUnauthorized?: boolean,
): Promise<UserMcpDetail[]> {
  return mcpFetch<UserMcpDetail[]>('portal', '/portal/my-mcps', {
    params: { probe },
    signal,
    isolateUnauthorized,
    timeoutMs: probe ? 30_000 : DEFAULT_TIMEOUT_MS,
  })
}

export function updatePortalServiceBinding(
  serviceId: string,
  credentials: Record<string, string>,
  options?: WorkbenchRequestOptions,
): Promise<McpBindingResponse> {
  return mcpFetch<McpBindingResponse>(
    'portal',
    `/portal/my-mcps/${encodeURIComponent(serviceId)}/binding`,
    {
      ...options,
      method: 'POST',
      body: { credentials },
    }
  )
}

export function unbindPortalServiceBinding(serviceId: string): Promise<McpBindingResponse> {
  return mcpFetch<McpBindingResponse>(
    'portal',
    `/portal/my-mcps/${encodeURIComponent(serviceId)}/binding`,
    {
      method: 'DELETE',
    }
  )
}

export function togglePortalServiceEnabled(
  serviceId: string,
  enabled: boolean,
  options?: WorkbenchRequestOptions,
): Promise<McpToggleResponse> {
  return mcpFetch<McpToggleResponse>(
    'portal',
    `/portal/my-mcps/${encodeURIComponent(serviceId)}/toggle`,
    {
      ...options,
      method: 'PUT',
      body: { enabled },
    }
  )
}

// ============================================================================
// 管理端接口 (Admin Track - 只读 rgone_admin_token)
// ============================================================================

export function getDashboardSummary(signal?: AbortSignal): Promise<DashboardSummary> {
  return mcpFetch<DashboardSummary>('admin', '/dashboard/summary', { signal })
}

export function getServices(
  params?: { status?: ServiceStatus },
  signal?: AbortSignal
): Promise<McpService[]> {
  return mcpFetch<McpService[]>('admin', '/services', {
    params,
    signal,
  })
}

export function getService(id: string, signal?: AbortSignal): Promise<McpService> {
  return mcpFetch<McpService>('admin', `/services/${encodeURIComponent(id)}`, { signal })
}

export function getServiceEnvConfig(id: string, signal?: AbortSignal): Promise<ServiceEnvConfigResponse> {
  return mcpFetch<ServiceEnvConfigResponse>('admin', `/services/${encodeURIComponent(id)}/env-config`, { signal })
}

export function updateServiceEnvConfig(
  id: string,
  data: ServiceEnvUpdateRequest,
  signal?: AbortSignal,
): Promise<ServiceEnvConfigResponse> {
  return mcpFetch<ServiceEnvConfigResponse>('admin', `/services/${encodeURIComponent(id)}/env-config`, {
    method: 'PUT', body: data, signal, timeoutMs: data.restart_after_save ? 60_000 : undefined,
  })
}

export function restartManagedService(id: string, signal?: AbortSignal): Promise<ServiceRestartResponse> {
  return mcpFetch<ServiceRestartResponse>('admin', `/services/${encodeURIComponent(id)}/restart`, {
    method: 'POST', signal, timeoutMs: 60_000,
  })
}

export function registerService(data: ServiceRegistrationRequest): Promise<McpService> {
  return mcpFetch<McpService>('admin', '/services/register', {
    method: 'POST',
    body: data,
    timeoutMs: 30_000,
  })
}

export function updateServiceMetadata(
  id: string,
  data: ServiceMetadataUpdateRequest
): Promise<McpService> {
  return mcpFetch<McpService>('admin', `/services/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: data,
  })
}

export function updateServiceStatus(id: string, status: ServiceStatus): Promise<McpService> {
  return mcpFetch<McpService>('admin', `/services/${encodeURIComponent(id)}/status`, {
    method: 'PUT',
    body: { status },
  })
}

export function updateServiceCredentialTrust(id: string, trusted: boolean): Promise<McpService> {
  return mcpFetch<McpService>('admin', `/services/${encodeURIComponent(id)}/credential-trust`, {
    method: 'PUT',
    body: { trusted },
  })
}

export function refreshServiceTools(id: string): Promise<RefreshResponse> {
  return mcpFetch<RefreshResponse>('admin', `/services/${encodeURIComponent(id)}/refresh`, {
    method: 'POST',
    timeoutMs: 60_000,
  })
}

export function testServiceConnection(id: string): Promise<ConnectionTestResponse> {
  return mcpFetch<ConnectionTestResponse>(
    'admin',
    `/services/${encodeURIComponent(id)}/test`,
    {
      method: 'POST',
      timeoutMs: 30_000,
    }
  )
}

export function downloadPluginTemplate(): Promise<Blob> {
  return mcpFetchBlob('admin', '/plugins/template/download')
}

export function getDeveloperGuide(signal?: AbortSignal): Promise<DeveloperGuideResponse> {
  return mcpFetch<DeveloperGuideResponse>('admin', '/portal/docs/developer-guide', { signal })
}

export function inspectPluginZip(file: File): Promise<PluginInspectResult> {
  const formData = new FormData()
  formData.append('file', file)
  return mcpFetch<PluginInspectResult>('admin', '/plugins/inspect', {
    method: 'POST',
    formData,
    timeoutMs: LONG_TIMEOUT_MS,
  })
}

export function installPluginZip(
  file: File,
  meta?: {
    service_id?: string
    name?: string
    description?: string
    owner?: string
    category?: string
    envItems?: ServiceEnvItemInput[]
  }
): Promise<McpService> {
  const formData = new FormData()
  formData.append('file', file)
  if (meta?.service_id) formData.append('service_id', meta.service_id)
  if (meta?.name) formData.append('name', meta.name)
  if (meta?.description) formData.append('description', meta.description)
  if (meta?.owner) formData.append('owner', meta.owner)
  if (meta?.category) formData.append('category', meta.category)
  if (meta?.envItems?.length) formData.append('env_config', JSON.stringify({ items: meta.envItems }))
  return mcpFetch<McpService>('admin', '/plugins/publish', {
    method: 'POST',
    formData,
    timeoutMs: LONG_TIMEOUT_MS,
  })
}

export function listTools(serviceId?: string, signal?: AbortSignal): Promise<RegisteredTool[]> {
  return mcpFetch<RegisteredTool[]>('admin', '/tools', {
    params: serviceId ? { service_id: serviceId } : undefined,
    signal,
  })
}

export function updateToolPolicy(
  id: string,
  data: ToolPolicyUpdateRequest
): Promise<RegisteredTool> {
  return mcpFetch<RegisteredTool>('admin', `/tools/${encodeURIComponent(id)}/policy`, {
    method: 'PATCH',
    body: data,
  })
}

export function executeTool(
  toolId: string,
  args: Record<string, unknown>,
  simulateEmpNo?: string,
  signal?: AbortSignal
): Promise<ToolExecuteResponse> {
  const body: { arguments: Record<string, unknown>; simulate_emp_no?: string } = { arguments: args }
  const emp = simulateEmpNo?.trim()
  if (emp) {
    body.simulate_emp_no = emp
  }
  return mcpFetch<ToolExecuteResponse>('admin', `/tools/${encodeURIComponent(toolId)}/test`, {
    method: 'POST',
    body,
    signal,
    timeoutMs: 60_000,
  })
}

export function getServiceAdminRules(
  serviceId: string,
  signal?: AbortSignal
): Promise<ServiceAdminRulesResponse> {
  return mcpFetch<ServiceAdminRulesResponse>(
    'admin',
    `/services/${encodeURIComponent(serviceId)}/admin-ext/rules`,
    { signal }
  )
}

export function runServiceAdminDryRun(
  serviceId: string,
  payload: ServiceAdminDryRunRequest,
  signal?: AbortSignal
): Promise<ServiceAdminDryRunResponse> {
  return mcpFetch<ServiceAdminDryRunResponse>(
    'admin',
    `/services/${encodeURIComponent(serviceId)}/admin-ext/dry-run`,
    {
      method: 'POST',
      body: payload,
      signal,
      timeoutMs: 30_000,
    }
  )
}

export function validateServiceAdminAcl(
  serviceId: string,
  businessAcl: DaasBizBusinessAcl,
  signal?: AbortSignal
): Promise<DaasBizAclValidateResponse> {
  return mcpFetch<DaasBizAclValidateResponse>(
    'admin',
    `/services/${encodeURIComponent(serviceId)}/admin-ext/rules/acl/validate`,
    {
      method: 'POST',
      body: { business_acl: businessAcl },
      signal,
      timeoutMs: 20_000,
    }
  )
}

export function saveServiceAdminAcl(
  serviceId: string,
  payload: DaasBizAclSaveRequest,
  signal?: AbortSignal
): Promise<DaasBizAclSaveResponse> {
  return mcpFetch<DaasBizAclSaveResponse>(
    'admin',
    `/services/${encodeURIComponent(serviceId)}/admin-ext/rules/acl`,
    {
      method: 'POST',
      body: payload,
      signal,
      timeoutMs: 20_000,
    }
  )
}

export function listServiceAdminAclBackups(
  serviceId: string,
  signal?: AbortSignal
): Promise<DaasBizAclBackupsResponse> {
  return mcpFetch<DaasBizAclBackupsResponse>(
    'admin',
    `/services/${encodeURIComponent(serviceId)}/admin-ext/rules/backups`,
    { signal }
  )
}

export function rollbackServiceAdminAcl(
  serviceId: string,
  payload: { backup_id: string; comment?: string },
  signal?: AbortSignal
): Promise<DaasBizAclRollbackResponse> {
  return mcpFetch<DaasBizAclRollbackResponse>(
    'admin',
    `/services/${encodeURIComponent(serviceId)}/admin-ext/rules/rollback`,
    {
      method: 'POST',
      body: payload,
      signal,
      timeoutMs: 20_000,
    }
  )
}

export function getAdminPermissionRequests(
  params?: { user_id?: string; status?: string },
  signal?: AbortSignal
): Promise<PermissionRequest[]> {
  return mcpFetch<PermissionRequest[]>('admin', '/admin/permission-requests', {
    params,
    signal,
  })
}

export function reviewAdminPermissionRequest(
  id: string,
  data: PermissionRequestReview
): Promise<PermissionRequest> {
  return mcpFetch<PermissionRequest>(
    'admin',
    `/admin/permission-requests/${encodeURIComponent(id)}/review`,
    {
      method: 'POST',
      body: data,
    }
  )
}

export async function getAdminGrants(
  params?: AdminGrantsParams,
  signal?: AbortSignal
): Promise<AdminGrantsResponse> {
  const res = await mcpFetch<AdminGrantsResponse | AdminGrant[]>('admin', '/admin/grants', {
    params: params ? { ...params } : undefined,
    signal,
  })
  if (Array.isArray(res)) {
    return { items: res, total: res.length }
  }
  return {
    items: Array.isArray(res?.items) ? res.items : [],
    total: typeof res?.total === 'number' ? res.total : 0,
  }
}

export function createAdminGrant(
  data: AdminGrantCreate
): Promise<AdminGrant[] | AdminGrant | { success?: boolean }> {
  return mcpFetch<AdminGrant[] | AdminGrant | { success?: boolean }>('admin', '/admin/grants', {
    method: 'POST',
    body: data,
  })
}

export function revokeAdminGrant(grantId: string): Promise<void> {
  return mcpFetch<void>('admin', `/admin/grants/${encodeURIComponent(grantId)}`, {
    method: 'DELETE',
  })
}

export function getUserMcpPermissions(
  userId: string,
  signal?: AbortSignal
): Promise<UserMcpPermissionsResponse> {
  return mcpFetch<UserMcpPermissionsResponse>(
    'admin',
    `/admin/users/${encodeURIComponent(userId)}/permissions`,
    { signal }
  )
}

export function getAuditLogs(
  params?: AuditLogsParams,
  signal?: AbortSignal
): Promise<AuditLogsResponse> {
  return mcpFetch<AuditLogsResponse>('admin', '/audit-logs', {
    params: params ? { ...params } : undefined,
    signal,
  })
}

export function getAuditTraces(
  params?: AuditTracesParams,
  signal?: AbortSignal
): Promise<AuditTracesResponse> {
  return mcpFetch<AuditTracesResponse>('admin', '/audit-logs/traces', {
    params: params ? { ...params } : undefined,
    signal,
  })
}

export function getSystemStatus(signal?: AbortSignal): Promise<SystemStatusResponse> {
  return mcpFetch<SystemStatusResponse>('admin', '/system/status', { signal })
}

export async function getMcpUsageStats(
  days: number = 30,
  signal?: AbortSignal
): Promise<McpUsageStatsResponse> {
  try {
    return await mcpFetch<McpUsageStatsResponse>('admin', '/stats/usage', {
      params: { days },
      signal,
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err
    return { days, by_service: {}, by_tool: {} }
  }
}

export function getMcpAnalytics(
  range: McpAnalyticsRange = '7d',
  limit: number = 20,
  signal?: AbortSignal
): Promise<McpAnalyticsResponse> {
  return mcpFetch<McpAnalyticsResponse>('admin', '/stats/analytics', {
    params: { range, limit },
    signal,
  })
}

export function getUserMcpSummary(
  empNo: string,
  range: McpUserAnalyticsRange = '30d',
  signal?: AbortSignal
): Promise<McpUserAnalyticsSummaryResponse> {
  return mcpFetch<McpUserAnalyticsSummaryResponse>(
    'admin',
    `/stats/users/${encodeURIComponent(empNo)}/summary`,
    {
      params: { range },
      signal,
    }
  )
}

export function getToolMcpSummary(
  serviceId: string,
  toolName: string,
  range: McpUserAnalyticsRange = '30d',
  signal?: AbortSignal
): Promise<McpToolAnalyticsSummaryResponse> {
  return mcpFetch<McpToolAnalyticsSummaryResponse>(
    'admin',
    `/stats/tools/${encodeURIComponent(serviceId)}/${encodeURIComponent(toolName)}/summary`,
    {
      params: { range },
      signal,
    }
  )
}
