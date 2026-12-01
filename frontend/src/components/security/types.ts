export type SecurityKpis = {
  active_sessions: number;
  online_users_5m: number;
  unique_active_ips: number;
  unique_active_networks: number;
  unique_active_cities: number;
  live_sse_streams: number;
  failed_logins_24h: number;
  total_audit_events_24h: number;
  anomaly_sessions: number;
};

export type NetworkGroup = {
  network_prefix: string;
  ips: string[];
  isp: string;
  city: string;
  country: string;
  session_count: number;
  users: string[];
};

export type LocationGroup = {
  city: string;
  region: string | null;
  country: string;
  country_code: string | null;
  session_count: number;
  users: string[];
};

export type DeviceBreakdown = {
  device_type: string;
  os: string;
  browser: string;
  count: number;
};

export type SecurityOverview = {
  kpis: SecurityKpis;
  networks: NetworkGroup[];
  locations: LocationGroup[];
  devices: DeviceBreakdown[];
};

export type SecuritySessionItem = {
  id: string;
  user_id: string;
  user_name: string;
  user_email: string;
  user_role: string;
  ip_address: string | null;
  last_ip: string | null;
  ip_drift_count: number;
  network_prefix: string | null;
  geo_city: string | null;
  geo_region: string | null;
  geo_country: string | null;
  geo_country_code: string | null;
  geo_isp: string | null;
  geo_asn: string | null;
  device_type: string | null;
  device_os: string | null;
  device_browser: string | null;
  device_fingerprint: string | null;
  user_agent: string | null;
  created_at: string | null;
  last_activity_at: string | null;
  idle_expires_at: string | null;
  absolute_expires_at: string | null;
  revoked_at: string | null;
  is_online: boolean;
  is_active: boolean;
  is_current: boolean;
  can_revoke: boolean;
  risk_flags: string[];
};

export type SecurityAuditEventItem = {
  id: string;
  created_at: string | null;
  actor_id: string | null;
  actor_name: string | null;
  actor_email: string | null;
  actor_role: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  session_id: string | null;
  ip_address: string | null;
  geo_city: string | null;
  geo_country: string | null;
  user_agent: string | null;
  details: Record<string, unknown>;
};

export type SecurityRuntimeTelemetry = {
  container: {
    hostname: string;
    pid: number;
    user: string;
    uid: number | null;
    is_root: boolean;
    in_docker: boolean;
    python_version: string;
    platform: string;
    app_env: string;
    started_at: string;
    uptime_seconds: number;
    memory_mb: number | null;
  };
  sse_connections: Array<{
    sub_id: number;
    user_id: string;
    user_email: string | null;
    session_id: string | null;
    ip_address: string | null;
    connected_at: string;
  }>;
  db_connections: Array<{
    pid: number;
    user: string | null;
    application: string;
    client_addr: string;
    state: string;
    backend_start: string | null;
    state_change: string | null;
  }>;
  processes: Array<{
    pid: number;
    name: string;
    cmdline: string;
    uid: number | null;
  }>;
  tcp_sockets: Array<{
    proto: string;
    local: string;
    remote: string;
    state: string;
  }>;
  posture_checks: Array<{
    key: string;
    label: string;
    ok: boolean;
    detail: string;
  }>;
};
