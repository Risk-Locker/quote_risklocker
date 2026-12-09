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
  auth_method?: string;
  browser_geo_lat?: number | null;
  browser_geo_lng?: number | null;
  browser_geo_accuracy_m?: number | null;
  gps_address?: string | null;
  gps_ip_distance_km?: number | null;
  revocation_reason?: string | null;
  otp_verified_at?: string | null;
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
  security_engine?: {
    auth_mode: string;
    require_live_geolocation: boolean;
    bot_trap_enabled: boolean;
    google_oauth_configured: boolean;
    resend_configured: boolean;
    mmdb_loaded: boolean;
    ban_cache?: {
      hydrated: boolean;
      last_hydrated_at: string | null;
      total_active: number;
      active_counts: Record<string, number>;
    };
    threat_buffer_keys: number;
    threat_dropped_overflow: number;
  };
};

export type AlertRecipientOption = {
  id: string;
  name: string;
  email: string;
  role: string;
  delivery_email: string;
};

export type SecurityPolicyConfig = {
  auth_mode: "transition" | "google_otp_only";
  require_live_geolocation: boolean;
  geolocation_max_age_seconds: number;
  otp_length: 6 | 8;
  otp_ttl_seconds: number;
  otp_max_attempts: number;
  session_idle_hours: number;
  session_max_hours: number;
  max_active_sessions_per_user: number;
  auto_revoke_on_ip_change: boolean;
  ip_drift_match_mode: "exact" | "subnet_24";
  auto_revoke_on_device_change: boolean;
  auto_ban_unauthorized_google: boolean;
  auto_ban_unauthorized_ip: boolean;
  gps_ip_mismatch_alert_km: number;
  geofence_enabled: boolean;
  geofence_label: string | null;
  geofence_center_lat: number | null;
  geofence_center_lng: number | null;
  geofence_radius_km: number | null;
  geofence_action: "alert_only" | "block";
  bot_trap_enabled: boolean;
  bot_trap_auto_ban_enabled: boolean;
  bot_trap_ban_threshold: number;
  bot_trap_window_seconds: number;
  threat_retention_days: number;
  gps_retention_days: number;
  trusted_ips_json: string[];
  notify_user_on_login: boolean;
  alert_recipient_user_ids_json: string[];
  updated_by?: string | null;
  updated_at?: string | null;
};

export type SecurityBanItem = {
  id: string;
  ban_type: "ip" | "network_prefix" | "google_email" | "device_token_hash";
  ban_value: string;
  is_active: boolean;
  source: string;
  reason: string;
  hit_count: number;
  last_hit_at: string | null;
  banned_at: string | null;
  lifted_at?: string | null;
  lift_reason?: string | null;
};

export type SecurityThreatItem = {
  id: string;
  category: string;
  severity: string;
  owasp_code: string | null;
  rule_id: string;
  ip_address: string;
  method: string | null;
  path: string | null;
  attempted_email: string | null;
  geo_city: string | null;
  geo_country: string | null;
  geo_country_code: string | null;
  geo_isp: string | null;
  latitude: number | null;
  longitude: number | null;
  browser_geo_lat: number | null;
  browser_geo_lng: number | null;
  gps_address?: string | null;
  gps_ip_distance_km: number | null;
  device_type: string | null;
  device_os: string | null;
  device_browser: string | null;
  action_taken: string;
  hit_count: number;
  first_seen_at: string | null;
  last_seen_at: string | null;
};

export type SecurityMapMarker = {
  id: string;
  kind: "active_session" | "recent_login" | "blocked_threat";
  lat: number;
  lng: number;
  accuracy_m?: number | null;
  coord_source: "browser_gps" | "ip_geo";
  gps_address?: string | null;
  title: string;
  subtitle: string | null;
  role?: string;
  category?: string;
  severity?: string;
  owasp_code?: string | null;
  ip_address: string | null;
  city: string | null;
  country: string | null;
  isp: string | null;
  auth_method?: string;
  gps_ip_distance_km?: number | null;
  hit_count?: number;
  action_taken?: string;
  revoked?: boolean;
  revocation_reason?: string | null;
  timestamp: string | null;
};

export type SecurityMapSearchResult = {
  label: string;
  subtitle: string;
  lat: number;
  lng: number;
  bbox?: [number, number, number, number] | null;
};

export type SecurityMapFeed = {
  markers: SecurityMapMarker[];
  geofence: {
    label: string;
    lat: number;
    lng: number;
    radius_km: number;
    action: string;
  } | null;
  google_maps_browser_key?: string | null;
  geocoding_provider?: string | null;
  counts: {
    active_sessions: number;
    recent_logins: number;
    blocked_threats: number;
  };
};
