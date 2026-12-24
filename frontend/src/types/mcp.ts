export type ServiceStatus = 'active' | 'inactive' | 'degraded' | 'pending'

export type RiskLevel = 'L0' | 'L1' | 'L2' | 'L3'

export type AuthMode = 'public' | 'platform_sso' | 'user_credential' | 'token' | 'none' | string

export type CredentialStatus =
  | 'not_required'
  | 'saved'
  | 'verified'
  | 'invalid'
  | 'unbound'
  | 'missing'
  | 'active'
  | string

export type ToolInputSchema = Record<string, unknown>

export interface CredentialFieldSchema {
  field_name: string
  label: string
  field_type: 'text' | 'password'
  required: boolean
  secret: boolean
  description?: string
  placeholder?: string
}

export interface ServiceCredentialSchema {
  enabled: boolean
  auth_type: string
  instructions: string
  fields: CredentialFieldSchema[]
  help_text?: string
}

export interface EnvFieldSchema {
  key: string
  label: string
  type: 'string' | 'password' | 'number' | 'boolean' | 'select' | 'json'
  required: boolean
  secret: boolean
  default: string
  placeholder: string
  description: string
  options: string[]
}

export interface ServiceEnvItemInput {
  key: string
  value: string
}

export interface ServiceEnvItemView {
  key: string
  is_secret: boolean
  has_value: boolean
  value?: string
  masked_value?: string
}

export interface ServiceEnvUpdateRequest {
  items: ServiceEnvItemInput[]
  delete_keys: string[]
  restart_after_save: boolean
}

export interface ServiceRestartResponse {
  service_id: string
  success: boolean
  status: ServiceStatus
  endpoint_url: string
  applied_env_config_version: number
  needs_restart: boolean
  message: string
}

export interface ServiceEnvConfigResponse {
  service_id: string
  runtime_mode: 'managed_process' | 'remote'
  env_schema: EnvFieldSchema[]
  env_config_version: number
  applied_env_config_version: number
  needs_restart: boolean
  items: ServiceEnvItemView[]
  restart?: ServiceRestartResponse
}

export interface McpService {
  id: string
  name: string
  description: string
  endpoint_url: string
  version: string
  owner: string
  status: ServiceStatus
  category?: string
  auth_mode?: AuthMode
  auth_label?: string
  auth_guide?: string
  auth_entry_url?: string
  usage_examples?: string[]
  credential_schema?: ServiceCredentialSchema | null
  runtime_mode?: 'managed_process' | 'remote'
  env_schema?: EnvFieldSchema[]
  env_config_version?: number
  applied_env_config_version?: number
  needs_restart?: boolean
  trusted_credential_recipient?: boolean
  needs_credential_reconfirm?: boolean
  trusted_credential_version?: string | null
  trusted_credential_endpoint_url?: string | null
  trusted_confirmed_by?: string | null
  trusted_confirmed_at?: string | null
  downstream_status?: 'available' | 'unavailable' | string
  downstream_error?: string | null
  admin_extension?: string | null
  created_at: string
  updated_at: string
  tools_count?: number
}

export interface ServiceRegistrationRequest {
  service_id: string
  name: string
  endpoint_url: string
  version?: string
  description?: string
  owner?: string
  category?: string
  auth_mode?: AuthMode
  auth_label?: string
  auth_guide?: string
  auth_entry_url?: string
  usage_examples?: string[]
  credential_schema?: ServiceCredentialSchema | null
}

export interface ServiceMetadataUpdateRequest {
  name?: string
  description?: string
  owner?: string
  category?: string
  auth_mode?: AuthMode
  auth_label?: string
  auth_guide?: string
  auth_entry_url?: string
  usage_examples?: string[]
}

export interface RefreshResponse {
  service_id: string
  tools_discovered: number
  status: string
}

export interface ConnectionTestResponse {
  service_id: string
  endpoint_url?: string
  success: boolean
  latency_ms: number
  tools_count?: number
  error?: string
  message: string
}

export interface RegisteredTool {
  id: string
  service_id: string
  name: string
  namespace_name: string
  description: string
  input_schema: ToolInputSchema
  risk_level: RiskLevel
  requires_confirmation: boolean
  requires_credentials?: boolean
  created_at?: string
}

export interface ToolPolicyUpdateRequest {
  risk_level: RiskLevel
  requires_confirmation: boolean
}

export interface ToolExecuteRequest {
  arguments: Record<string, unknown>
  simulate_emp_no?: string
}

export interface ToolExecuteResponse {
  tool_name: string
  service_id: string
  status: 'success' | 'tool_error' | 'exception'
  is_error?: boolean
  duration_ms: number
  result?: unknown
  error?: string
  simulated_user_context?: Record<string, unknown> | null
}

export interface DaasBizScopeRule {
  users: string[]
  dept_codes: string[]
  role_keywords: string[]
  exclude_role_keywords: string[]
}

export interface DaasBizTableGrant {
  groups: string[]
  tables?: string[]
  users: string[]
  dept_codes: string[]
  role_keywords: string[]
  min_seclevel: number
}

export interface DaasBizBusinessAcl {
  schema_version?: string
  self_fallback_to_org_when_no_work_col: boolean
  allowed_datasources: string[]
  scope_rules: {
    bank: DaasBizScopeRule
    org: DaasBizScopeRule
    self: DaasBizScopeRule
  }
  table_groups: Record<string, string[]>
  table_grants: DaasBizTableGrant[]
  default_public_tables: string[]
}

export interface DaasBizAclDiffSummary {
  added: number
  removed: number
}

export interface DaasBizAclValidateResponse {
  valid: boolean
  error: string | null
  has_changes: boolean
  diff_summary: DaasBizAclDiffSummary
  diff_lines: string[]
  normalized_acl?: DaasBizBusinessAcl | null
}

export interface DaasBizAclSaveRequest {
  business_acl: DaasBizBusinessAcl
  comment?: string
}

export interface DaasBizAclSaveResponse {
  ok: boolean
  backup_id: string
  acl_mtime: number | null
  diff_summary: DaasBizAclDiffSummary
  diff_lines: string[]
  business_acl: DaasBizBusinessAcl
}

export interface DaasBizAclBackupItem {
  backup_id: string
  created_at: string
  size_bytes: number
  action?: 'update' | 'rollback' | string
  operator?: string
  comment?: string
  diff_summary?: DaasBizAclDiffSummary | null
}

export interface DaasBizAclBackupsResponse {
  backups: DaasBizAclBackupItem[]
}

export interface DaasBizAclRollbackResponse {
  ok: boolean
  restored_backup_id: string
  pre_rollback_backup_id: string
  acl_mtime: number | null
  business_acl: DaasBizBusinessAcl
}

export interface DaasBizRowPolicyTable {
  table_name: string
  level: string
  org_col: string
  work_col: string
  tenant_col: string
  tenant_val: string
  mask_cols: string[]
}

export interface DaasBizRowPolicy {
  org_tree_table: string
  org_tree_id_col: string
  org_tree_parent_col: string
  org_tree_ttl_seconds: number
  table_count: number
  tables: DaasBizRowPolicyTable[]
}

export interface ServiceAdminRulesResponse {
  loaded: boolean
  error: string | null
  acl_path: string
  acl_mtime: number | null
  row_policy_path: string
  row_policy_mtime: number | null
  business_acl: DaasBizBusinessAcl | null
  row_policy: DaasBizRowPolicy | null
}

export interface ServiceAdminDryRunRequest {
  simulate_emp_no: string
  datasource?: string
  sql?: string
  schema?: string
  keyword?: string
}

export interface DaasBizUserProfile {
  user_id?: string
  emp_no?: string
  name?: string
  dept_code?: string
  dept_name?: string
  role?: string
  job_title?: string
  seclevel?: number | string
  is_active?: boolean
  [key: string]: unknown
}

export interface DaasBizAuthorizedTableItem {
  table_name: string
  table_type?: string
  row_level?: string
  org_col?: string
  work_col?: string
  tenant_col?: string
  masked_columns?: string[]
}

export interface DaasBizDryRunSqlResult {
  ok: boolean
  hit_scope: string
  tables_hit: string[]
  rewritten_sql: string
  force_person_mask_columns: string[]
  denial_reason?: string | null
  refusal?: string | Record<string, unknown> | null
}

export interface ServiceAdminDryRunResponse {
  ok: boolean
  error?: string | null
  scope: string
  datasource?: string
  datasource_allowed?: boolean
  user?: DaasBizUserProfile | null
  resolved_employee?: DaasBizUserProfile | null
  authorized_tables: {
    ok?: boolean
    datasource?: string
    count?: number
    total_authorized?: number
    truncated?: boolean
    tables?: DaasBizAuthorizedTableItem[]
    total?: number
    items?: DaasBizAuthorizedTableItem[]
  }
  sql_result?: DaasBizDryRunSqlResult | null
}

export interface PortalTrendItem {
  date: string
  calls: number
  success_calls: number
}

export interface DashboardSummary {
  servers_total: number
  servers_active: number
  servers_inactive: number
  servers_degraded: number
  tools_total: number
  calls_total: number
  calls_success: number
  calls_failed: number
  health_rate?: number
  daily_trends?: PortalTrendItem[]
}

export interface AuditLog {
  id: string
  timestamp: string
  user_id: string
  client_id: string
  service_id: string
  tool_name: string
  params_summary: Record<string, unknown>
  user_question?: string | null
  response_summary?: string
  result_status: string
  duration_ms: number
  client_ip?: string
  trace_id?: string
}

export interface AuditLogsResponse {
  items: AuditLog[]
  total: number
}

export interface AuditLogsParams {
  service_id?: string
  tool_name?: string
  status?: string
  user_id?: string
  question_keyword?: string
  limit?: number
  offset?: number
}

export type AuditTraceOverallStatus = 'success' | 'recovered' | 'failed'

export interface AuditTraceItem {
  trace_key: string
  user_id: string
  client_id: string
  client_ip: string
  user_question: string
  started_at: string
  ended_at: string
  step_count: number
  failed_count: number
  total_duration_ms: number
  services: string[]
  overall_status: AuditTraceOverallStatus
  steps: AuditLog[]
}

export interface AuditTracesResponse {
  items: AuditTraceItem[]
  total: number
  scan_truncated?: boolean
  gap_seconds?: number
}

export interface AuditTracesParams extends AuditLogsParams {
  gap_seconds?: number
}

export interface SystemStatusResponse {
  hub_name: string
  hub_version: string
  status: 'ok' | 'ready' | 'degraded'
  database: string
  mcp_endpoint: string
  upstream_services_count: number
}

export interface PluginInspectResult {
  valid: boolean
  service_id: string
  name: string
  version: string
  description: string
  author: string
  port: number
  tools: Array<{
    name: string
    description?: string
    risk_level?: string
    requires_credentials?: boolean
  }>
  file_count: number
  prefix: string
  manifest: Record<string, unknown>
  env_schema?: EnvFieldSchema[]
}

export interface DeveloperGuideResponse {
  content: string
}

export interface PortalOverview {
  services_count: number
  tools_count: number
  total_calls: number
  active_services_count: number
  my_mcp_count?: number
  health_rate: number
  daily_trends: PortalTrendItem[]
}

export interface UserMcpUsageTopService {
  service_id: string
  service_name: string
  calls: number
  success_rate: number
}

export interface UserMcpUsageTrendItem {
  date: string
  calls: number
  success_calls: number
}

export interface UserMcpUsageSummary {
  today_calls: number
  month_calls: number
  total_calls: number
  success_rate: number
  top_services: UserMcpUsageTopService[]
  daily_trends: UserMcpUsageTrendItem[]
}

export interface UserMcpDetail {
  service_id: string
  service_name: string
  category: string
  endpoint_url: string
  requires_credentials: boolean
  credential_status: CredentialStatus
  service_status?: ServiceStatus | string
  downstream_status?: 'available' | 'unavailable' | string
  downstream_error?: string | null
  credential_summary: Record<string, string | undefined>
  credential_version: number
  approved_tools: string[]
  pending_tools: string[]
  ungranted_tools?: string[]
  ungranted_tool_ids?: string[]
  ungranted_tool_count?: number
  has_new_tools?: boolean
  risk_level?: RiskLevel | string
  access_status?: string
  user_enabled?: boolean
  effective_enabled?: boolean
  updated_at?: string
}

export interface PortalCapabilityCard {
  id: string
  name: string
  description: string
  category: string
  tools_count: number
  status: ServiceStatus
  auth_mode: AuthMode
  auth_label: string
  auth_guide?: string
  auth_entry_url?: string
  credential_schema?: ServiceCredentialSchema | null
  risk_level?: RiskLevel | string
  access_status?: string
  user_enabled?: boolean
  effective_enabled?: boolean
  ungranted_tools?: string[]
  ungranted_tool_ids?: string[]
  ungranted_tool_count?: number
  has_new_tools?: boolean
  call_count: number
  recent_calls_7d: number
  last_active_at: string | null
  created_at: string
}

export interface PortalToolItem {
  id?: string
  name: string
  namespace_name: string
  description: string
  risk_level: string
  requires_confirmation: boolean
  requires_credentials?: boolean
  input_schema: ToolInputSchema
}

export interface PermissionRequest {
  id: string
  user_id: string
  user_name: string
  service_id: string
  service_name: string
  tool_ids: string[]
  tool_names: string[]
  reason: string
  status: 'pending' | 'approved' | 'rejected'
  created_at: string
  reviewed_by?: string | null
  reviewed_at?: string | null
  comment?: string | null
}

export interface PermissionRequestCreate {
  user_id: string
  user_name?: string
  service_id: string
  tool_ids: string[]
  reason: string
  credentials?: Record<string, string>
}

export interface PermissionRequestReview {
  status: 'approved' | 'rejected'
  reviewer?: string
  comment?: string
}

export interface UserClientConfig {
  user_id: string
  token: string
  gateway_url: string
  config_templates: {
    cursor: {
      mcpServers: Record<
        string,
        {
          url: string
          headers: {
            Authorization: string
          }
        }
      >
    }
    claude: {
      mcpServers: Record<
        string,
        {
          url: string
          headers: {
            Authorization: string
          }
        }
      >
    }
  }
}

export interface PortalCapabilityDetail {
  id: string
  name: string
  description: string
  category: string
  version: string
  status: ServiceStatus
  created_at: string
  auth_mode: AuthMode
  auth_label: string
  auth_guide: string
  auth_entry_url: string
  credential_schema?: ServiceCredentialSchema | null
  usage_examples: string[]
  quickstart_markdown?: string
  gateway_url: string
  protocol: string
  tools: PortalToolItem[]
  total_calls: number
  recent_calls_7d: number
  daily_trends: PortalTrendItem[]
  last_active_at: string | null
}

export interface PortalCapabilitiesQuery {
  q?: string
  category?: string
  sort_by?: 'popular' | 'recent_active' | 'newest' | 'name'
}

export interface McpBindingResponse {
  success: boolean
  message?: string
  credential_status?: CredentialStatus
}

export interface McpToggleResponse {
  status: string
  service_id: string
  risk_level?: string
  access_status?: string
  user_enabled: boolean
  effective_enabled?: boolean
  updated_at?: string
}

export interface PluginVersionItem {
  id: number
  plugin_id: number
  version: string
  tarball_sha256: string
  package_json: Record<string, unknown>
  changelog: string
  submit_source: 'tgz' | 'git' | string
  review_status: 'pending' | 'approved' | 'rejected' | string
  has_lifecycle_scripts: boolean
  reviewed_by: string
  review_comment: string
  published_at?: string | null
  created_at?: string | null
}

export interface PluginItem {
  id: number
  name: string
  display_name: string
  description: string
  category: string
  tags: string[]
  icon: string
  author_emp_no: string
  author_name: string
  repo_url: string
  status: 'pending' | 'published' | 'rejected' | 'deprecated' | string
  latest_version: string
  downloads: number
  sort_weight: number
  created_at?: string | null
  updated_at?: string | null
  versions?: PluginVersionItem[]
}

export interface PluginMarketListResponse {
  registry: string
  market_url: string
  categories: string[]
  items: PluginItem[]
}

export interface McpUsageStat {
  total_calls: number
  success_calls: number
  failed_calls: number
  success_rate: number
  avg_latency_ms: number
  last_called_at?: string | null
}

export interface McpUsageStatsResponse {
  days: number
  by_service: Record<string, McpUsageStat>
  by_tool: Record<string, McpUsageStat>
}

export interface AdminGrant {
  id: string
  user_id: string
  user_name?: string
  service_id: string
  service_name?: string
  tool_id: string
  tool_name?: string
  source?: string
  granted_by?: string
  reason?: string
  created_at?: string
}

export interface AdminGrantsParams {
  user_id?: string
  service_id?: string
  keyword?: string
  tool_id?: string
  limit?: number
  offset?: number
}

export interface AdminGrantsResponse {
  items: AdminGrant[]
  total: number
}

export interface AdminGrantCreate {
  user_id: string
  service_id: string
  tool_ids: string[]
  reason?: string
}

export interface UserMcpToolPermission {
  tool_id: string
  tool_name: string
  namespace_name?: string
  description?: string
  risk_level: RiskLevel | string
  status: 'auto' | 'granted' | 'pending' | 'none' | string
  grant_id?: string | null
}

export interface UserMcpServicePermissions {
  service_id: string
  service_name: string
  tools: UserMcpToolPermission[]
}

export interface UserMcpPermissionsResponse {
  user_id: string
  user_name?: string
  services: UserMcpServicePermissions[]
}

export type McpAnalyticsRange = 'today' | '7d' | '30d'
export type McpUserAnalyticsRange = '7d' | '30d' | '90d'

export interface McpAnalyticsSummary {
  total_calls: number
  success_calls: number
  failed_calls: number
  rejected_calls: number
  active_users: number
  active_tools: number
  success_rate: number
  avg_latency_ms: number
}

export interface McpAnalyticsDailyPoint {
  date: string
  total_calls: number
  success_calls: number
  failed_calls: number
  rejected_calls: number
}

export interface McpAnalyticsToolTopUser {
  user_id: string
  calls: number
}

export interface McpAnalyticsTopTool {
  service_id: string
  tool_name: string
  risk_level: string
  total_calls: number
  success_calls: number
  failed_calls: number
  success_rate: number
  unique_users: number
  avg_latency_ms: number
  last_called_at?: string | null
  top_users: McpAnalyticsToolTopUser[]
}

export interface McpAnalyticsTopUser {
  user_id: string
  total_calls: number
  success_calls: number
  failed_calls: number
  rejected_calls: number
  distinct_tools: number
  last_called_at?: string | null
}

export interface McpAnalyticsErrorBreakdown {
  status: string
  count: number
}

export interface McpAnalyticsResponse {
  range: McpAnalyticsRange
  start_at: string
  end_at: string
  summary: McpAnalyticsSummary
  daily_trend: McpAnalyticsDailyPoint[]
  top_tools: McpAnalyticsTopTool[]
  top_users: McpAnalyticsTopUser[]
  error_breakdown: McpAnalyticsErrorBreakdown[]
}

export interface McpUserSummaryStats {
  total_calls: number
  success_calls: number
  failed_calls: number
  rejected_calls: number
  high_risk_calls: number
  distinct_tools: number
  avg_latency_ms: number
  last_called_at?: string | null
  recent_ips: string[]
}

export interface McpUserDailyPoint {
  date: string
  total_calls: number
  success_calls: number
  failed_calls: number
}

export interface McpUserTopTool {
  service_id: string
  tool_name: string
  risk_level: string
  total_calls: number
  failed_calls: number
  avg_latency_ms: number
  last_called_at?: string | null
}

export interface McpUserAnomalyItem {
  id: number | string
  timestamp: string
  service_id: string
  tool_name: string
  risk_level: string
  result_status: string
  duration_ms: number
  user_question: string
  client_ip: string
}

export interface McpUserAnalyticsSummaryResponse {
  user_id: string
  range: McpUserAnalyticsRange
  start_at: string
  end_at: string
  summary: McpUserSummaryStats
  daily_trend: McpUserDailyPoint[]
  top_tools: McpUserTopTool[]
  recent_anomalies: McpUserAnomalyItem[]
}

export interface McpToolSummaryStats {
  total_calls: number
  success_calls: number
  failed_calls: number
  rejected_calls: number
  success_rate: number
  unique_users: number
  avg_latency_ms: number
  max_response_bytes: number
  avg_response_bytes: number
  risk_level: string
  last_called_at?: string | null
}

export interface McpToolTopUserItem {
  user_id: string
  total_calls: number
  failed_calls: number
  avg_latency_ms: number
  last_called_at?: string | null
}

export interface McpToolRecentLogItem {
  id: number | string
  timestamp: string
  user_id: string
  client_ip: string
  result_status: string
  duration_ms: number
  response_bytes: number
  user_question: string
}

export interface McpToolAnalyticsSummaryResponse {
  service_id: string
  tool_name: string
  range: McpUserAnalyticsRange
  start_at: string
  end_at: string
  summary: McpToolSummaryStats
  daily_trend: McpUserDailyPoint[]
  top_users: McpToolTopUserItem[]
  error_breakdown: McpAnalyticsErrorBreakdown[]
  recent_logs: McpToolRecentLogItem[]
}

