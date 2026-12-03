export type Level = 'ok' | 'warn' | 'down' | 'unknown' | 'info'

export interface ServiceAccess { service_id: string; access_level: 'read' | 'manage' }
export interface User {
  id: string; email: string; name: string; role: string; role_label: string; is_active: boolean
  must_change_password: boolean; locked: boolean; last_login_at: string | null; created_at: string
  service_access: ServiceAccess[]
}
export interface Me extends User { permissions: string[]; all_services: boolean }
export interface TokenOut { access_token: string; expires_in: number; user: Me }
export interface Role { id: string; name: string; label: string; description: string; all_services: boolean; permissions: string[] }

export interface Page<T> { items: T[]; total: number; page: number; size: number }

export interface Service {
  id: string; key: string; name: string; description: string; status: 'active' | 'paused' | 'archived'
  is_pilot: boolean; data_sensitivity: 'low' | 'medium' | 'high' | 'very_high'; created_at: string; updated_at: string
  open_errors: number; my_access: 'read' | 'manage'
}
export interface Environment { id?: string; name: 'production' | 'staging' | 'development'; base_url: string; health_url: string; server_label: string; notes: string }
export interface Credential { id: string; name: string; kind: string; secret_last4: string; rotated_at: string | null; created_at: string }
export interface ServiceDetail extends Service {
  environments: Environment[]; credentials: Credential[]; errors_24h: number; last_error_at: string | null
}

export type Severity = 'critical' | 'high' | 'medium' | 'low' | 'info'
export interface ErrorGroup {
  id: string; service_id: string; service_key: string; service_name: string; title: string; exception_type: string
  location: string; severity: Severity; severity_source: 'rule' | 'admin'; severity_reason: string
  status: 'open' | 'resolved' | 'muted'; first_seen_at: string; last_seen_at: string; event_count: number
  source: string; kind: string; last_release: string
}
export interface ErrorEvent {
  id: string; event_id: string; occurred_at: string; received_at: string; severity: string; source: string; kind: string
  error_type: string; location: string; occurrence_count: number; message: string; stacktrace: string
  request_method: string; request_path: string; http_status: number | null; processing_ms: number | null
  release: string; browser: string; os: string; context: Record<string, unknown>; masked: boolean; pii_suspect: boolean
}
export interface ErrorDetail extends ErrorGroup {
  external_ref: string; fingerprint: string; environment: string | null; stored_count: number
  status_changed_at: string | null; status_changed_by: string | null; events: ErrorEvent[]
}
export interface ErrorStats {
  days: number; total_groups: number; open_groups: number; events_in_period: number; events_today: number
  by_status: Record<string, number>; by_severity: Record<Severity, number>; open_by_severity: Record<Severity, number>
  by_source: Record<string, number>
  by_service: { service_id: string; key: string; name: string; open: number; total: number }[]
  daily: { day: string; events: number }[]
}
export interface Trend { bucket: 'hour' | 'day'; points: { t: string; count: number }[] }

export type SvcState = 'ok' | 'degraded' | 'down' | 'unknown'
export interface Metric {
  recorded_at: string; requests: number; errors_5xx: number; p50_ms: number | null; p95_ms: number | null
  cpu_percent: number | null; mem_percent: number | null; disk_percent: number | null; proc_rss_mb: number | null
  db_ok: boolean | null; db_latency_ms: number | null; unavailable: string[]; platform: string
}
export interface SvcMonitor {
  state: SvcState; reasons: string[]; last_report_at: string | null; instances_total: number; instances_reporting: number
  metric: Metric | null
  last_check: { name: string; ok: boolean; source: string; checked_at: string; latency_ms: number | null; status_code: number | null } | null
}
export interface MonitorRow extends SvcMonitor {
  id: string; key: string; name: string; status: string; is_pilot: boolean; errors_today: number
  latest_error: { id: string; title: string; severity: Severity; last_seen_at: string; status: string } | null
}
export interface Overview {
  services_total: number; services_ok: number; services_degraded: number; services_down: number; services_unknown: number
  errors_today: number; open_errors: number; open_by_severity: Record<Severity, number>
}
export interface ServiceMonitorDetail extends SvcMonitor {
  instances: { id: string; host_label: string; sdk: string; release: string; started_at: string | null; last_report_at: string | null
    sdk_stats: Record<string, number> | null; db: { ok: boolean; latency_ms?: number; error?: string } | null }[]
  series: { t: string; requests: number; errors_5xx: number; p95_ms: number | null; cpu: number | null; mem: number | null; disk: number | null; db_ms: number | null }[]
  health: { checked_at: string; source: string; name: string; ok: boolean; status_code: number | null; latency_ms: number | null; detail: string }[]
}

export interface Check { ok: boolean; latency_ms?: number; detail?: string; version?: string | null }
export interface SystemStatus {
  app: { version: string; env: string; uptime_seconds: number; phase: number }
  database: Check; redis: Check
  worker: { ok: boolean; workers: number; names?: string[]; detail: string }
  ops_room: { mode: string; ok: boolean; detail: string }
  emergency_stop: boolean
  counts: { services: number; admins: number; notifications: Record<string, number>; approvals_pending: number }
  features: Record<string, string>
}
export interface Setting { key: string; label: string; value: boolean | number | string; description: string; kind: string; locked: boolean; updated_at: string | null }
export interface AuditLog { id: string; created_at: string; actor_label: string; action: string; outcome: string; target_type: string; target_id: string; ip: string | null; details: Record<string, unknown> }
export interface OpsRoomStatus {
  mode: string; contract: string; health: { mode: string; ok: boolean; detail: string }
  recent: { id: string; kind: string; status: string; attempts: number; last_error: string; created_at: string; sent_at: string | null }[]
}
