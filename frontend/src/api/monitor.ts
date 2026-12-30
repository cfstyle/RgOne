import { request } from '@/api'

export type MonitorRange = '24h' | '7d' | '30d' | '90d'
export type CollectorStatus = 'ok' | 'stale' | 'not_configured'

export interface LatestHostMetrics {
  ts: number
  collected_at: string | null
  cpu_pct: number
  load_1m: number
  mem_total_mb: number
  mem_used_mb: number
  mem_avail_mb: number
  mem_pct: number
  swap_total_mb: number
  disk_path: string
  disk_total_gb: number
  disk_used_gb: number
  disk_pct: number
}

export interface HostSeriesPoint {
  ts: number
  label: string
  cpu_avg: number
  cpu_max: number
  mem_avg: number
  mem_max: number
  load_avg: number
}

export interface ContainerSeriesPoint {
  ts: number
  label: string
  mem_avg_mb: number
  mem_max_mb: number
}

export interface ContainerSeriesItem {
  name: string
  points: ContainerSeriesPoint[]
}

export interface ContainerHealthItem {
  name: string
  group_name: string
  status: string
  cpu_pct: number
  mem_used_mb: number
  mem_limit_mb: number
  mem_pct: number
  restart_count: number
  oom_killed: boolean
  started_at: string
}

export interface RealtimeActiveUser {
  emp_no: string
  name: string
  department: string
  last_seen_at: string
  idle_seconds: number
  is_active_2m: boolean
  is_active_5m: boolean
}

export interface RealtimeActivitySummary {
  active_2m: number
  active_5m: number
  active_15m: number
  active_60m: number
  requests_5m: number
  safe_to_restart: boolean
  recent_users: RealtimeActiveUser[]
  updated_at: string
}

export interface SystemMonitorOverview {
  range: MonitorRange
  collector_status: CollectorStatus
  last_collected_at: string | null
  retention_days: number
  latest_host: LatestHostMetrics | null
  host_series: HostSeriesPoint[]
  container_series: ContainerSeriesItem[]
  containers: ContainerHealthItem[]
  realtime_activity?: RealtimeActivitySummary
}

export function getAdminSystemMonitor(range: MonitorRange = '24h'): Promise<SystemMonitorOverview> {
  return request<SystemMonitorOverview>(`/admin/monitor/overview?range=${encodeURIComponent(range)}`, {}, true)
}
