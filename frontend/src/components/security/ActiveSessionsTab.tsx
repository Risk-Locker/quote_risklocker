"use client";

import { useState } from "react";
import {
  Desktop,
  DeviceMobile,
  DeviceTablet,
  Eye,
  GlobeHemisphereWest,
  MagnifyingGlass,
  Prohibit,
  Robot,
  Warning,
} from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useAdminFollow } from "@/components/realtime/AdminFollowProvider";
import { formatMalaysiaDateTime } from "@/lib/date-format";
import type { SecuritySessionItem } from "./types";

type ActiveSessionsTabProps = {
  sessions: SecuritySessionItem[];
  statusFilter: "active" | "revoked" | "all";
  onStatusFilterChange: (next: "active" | "revoked" | "all") => void;
  searchQuery: string;
  onSearchQueryChange: (next: string) => void;
  onRevokeSession: (session: SecuritySessionItem) => Promise<void>;
  loading: boolean;
};

function DeviceIcon({ type }: { type: string | null }) {
  if (type === "mobile") return <DeviceMobile size={16} weight="bold" />;
  if (type === "tablet") return <DeviceTablet size={16} weight="bold" />;
  if (type === "bot") return <Robot size={16} weight="bold" />;
  return <Desktop size={16} weight="bold" />;
}

function formatDateTime(iso: string | null): string {
  return formatMalaysiaDateTime(iso);
}

export function ActiveSessionsTab({
  sessions,
  statusFilter,
  onStatusFilterChange,
  searchQuery,
  onSearchQueryChange,
  onRevokeSession,
  loading,
}: ActiveSessionsTabProps) {
  const [confirmTarget, setConfirmTarget] = useState<SecuritySessionItem | null>(null);
  const [revoking, setRevoking] = useState(false);
  const { isObserverRole, followedUserId, followUser, stopFollowing } = useAdminFollow();

  async function handleConfirmRevoke() {
    if (!confirmTarget) return;
    setRevoking(true);
    try {
      await onRevokeSession(confirmTarget);
      setConfirmTarget(null);
    } finally {
      setRevoking(false);
    }
  }

  return (
    <Card className="p-5 grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3 flex-1 min-w-[240px]">
          <div className="relative flex-1 max-w-sm">
            <MagnifyingGlass
              size={16}
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]"
            />
            <Input
              value={searchQuery}
              onChange={(e) => onSearchQueryChange(e.target.value)}
              placeholder="Search user, IP, city, ISP, browser..."
              className="pl-9"
            />
          </div>
          <div className="w-44">
            <Select
              value={statusFilter}
              onChange={(e) => onStatusFilterChange(e.target.value as "active" | "revoked" | "all")}
              aria-label="Filter session status"
            >
              <option value="active">Active Sessions</option>
              <option value="revoked">Revoked / Expired</option>
              <option value="all">All Sessions</option>
            </Select>
          </div>
        </div>
        <span className="text-[12px] font-semibold text-[var(--rl-text-muted)]">
          Showing {sessions.length} session{sessions.length === 1 ? "" : "s"}
        </span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[920px]">
          <thead>
            <tr className="border-b border-[var(--rl-border)]">
              <th className="px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">User & Status</th>
              <th className="px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">IP & Network</th>
              <th className="px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">City / Area & ISP</th>
              <th className="px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Device & Fingerprint</th>
              <th className="px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Activity</th>
              <th className="px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Risk & Action</th>
            </tr>
          </thead>
          <tbody>
            {loading && sessions.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-3 py-8 text-center text-[13px] text-[var(--rl-text-muted)]">
                  Loading sessions...
                </td>
              </tr>
            ) : sessions.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-3 py-8 text-center text-[13px] text-[var(--rl-text-muted)]">
                  No sessions matched your filter.
                </td>
              </tr>
            ) : (
              sessions.map((s) => {
                const ipGeoText = [s.geo_city, s.geo_region, s.geo_country].filter(Boolean).join(", ");
                const primaryLocation = s.gps_address || ipGeoText || "Unknown Location";
                return (
                  <tr key={s.id} className="border-b border-[var(--rl-border)]/70 align-top hover:bg-[var(--rl-bg)]/50">
                    <td className="px-3 py-3 text-[13px]">
                      <div className="font-semibold text-[var(--rl-text-strong)] flex items-center gap-2">
                        <span>{s.user_name}</span>
                        {s.is_current && <Badge variant="info">This session</Badge>}
                      </div>
                      <div className="text-[12px] text-[var(--rl-text-muted)]">{s.user_email}</div>
                      <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                        <Badge variant={s.user_role === "dev" || s.user_role === "admin" ? "success" : "default"}>
                          {s.user_role}
                        </Badge>
                        {s.is_online ? (
                          <Badge variant="success">Online now</Badge>
                        ) : s.is_active ? (
                          <Badge variant="warning">Idle</Badge>
                        ) : (
                          <Badge variant="danger">{s.revoked_at ? (s.revocation_reason ? `Revoked (${s.revocation_reason})` : "Revoked") : "Expired"}</Badge>
                        )}
                        {s.auth_method ? (
                          <Badge variant={s.auth_method === "google_oauth_otp" ? "info" : "default"}>
                            {s.auth_method === "google_oauth_otp" ? "Google+OTP" : s.auth_method}
                          </Badge>
                        ) : null}
                      </div>
                    </td>

                    <td className="px-3 py-3 text-[13px]">
                      <div className="font-mono text-[12px] font-semibold text-[var(--rl-text-strong)]">
                        {s.last_ip || s.ip_address || "unknown"}
                      </div>
                      {s.ip_address && s.last_ip && s.ip_address !== s.last_ip && (
                        <div className="text-[11px] font-mono text-[var(--rl-warning)]">
                          Login IP: {s.ip_address}
                        </div>
                      )}
                      <div className="mt-1 text-[11px] font-mono text-[var(--rl-text-muted)]">
                        Subnet: {s.network_prefix || "unknown"}
                      </div>
                    </td>

                    <td className="px-3 py-3 text-[13px] max-w-[300px]">
                      <div className="flex items-start gap-1.5 font-medium text-[var(--rl-text-strong)]">
                        <GlobeHemisphereWest size={14} className="shrink-0 mt-0.5 text-[var(--rl-text-muted)]" />
                        <span>{primaryLocation}</span>
                      </div>
                      {s.gps_address && ipGeoText ? (
                        <div className="mt-1 text-[11.5px] text-[var(--rl-text-muted)]">
                          IP GeoIP: {ipGeoText}
                        </div>
                      ) : null}
                      <div className="mt-0.5 text-[12px] text-[var(--rl-text-muted)]">
                        {s.geo_isp || "Unknown ISP"} {s.geo_asn ? `(${s.geo_asn})` : ""}
                      </div>
                      {s.browser_geo_lat != null && s.browser_geo_lng != null && (
                        <div className="mt-1 text-[11px]">
                          <a
                            href={`https://maps.google.com/?q=${s.browser_geo_lat},${s.browser_geo_lng}`}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="font-mono font-semibold text-[var(--rl-success)] underline underline-offset-2"
                          >
                            GPS Pin ({s.browser_geo_lat.toFixed(4)}, {s.browser_geo_lng.toFixed(4)})
                          </a>
                          {s.gps_ip_distance_km != null && (
                            <span className="ml-1.5 text-[var(--rl-text-muted)]">
                              · {s.gps_ip_distance_km.toFixed(1)} km from IP
                            </span>
                          )}
                        </div>
                      )}
                    </td>

                    <td className="px-3 py-3 text-[13px]">
                      <div className="flex items-center gap-1.5 font-medium text-[var(--rl-text-strong)]">
                        <DeviceIcon type={s.device_type} />
                        <span>{s.device_browser || "Unknown"} · {s.device_os || "Unknown"}</span>
                      </div>
                      <div className="mt-1 text-[11px] font-mono text-[var(--rl-text-muted)]">
                        FP: {s.device_fingerprint || "—"}
                      </div>
                    </td>

                    <td className="px-3 py-3 text-[12px] text-[var(--rl-text-muted)]">
                      <div><strong className="text-[var(--rl-text-strong)]">Last:</strong> {formatDateTime(s.last_activity_at)}</div>
                      <div className="mt-0.5"><strong>Login:</strong> {formatDateTime(s.created_at)}</div>
                    </td>

                    <td className="px-3 py-3 text-[12px]">
                      <div className="grid gap-1.5">
                        {s.risk_flags.length > 0 ? (
                          <div className="flex flex-wrap gap-1">
                            {s.risk_flags.map((flag) => (
                              <Badge key={flag} variant="danger" className="gap-1">
                                <Warning size={12} weight="bold" />
                                {flag}
                              </Badge>
                            ))}
                          </div>
                        ) : (
                          <span className="text-[11px] text-[var(--rl-text-muted)]">Normal</span>
                        )}
                        {(s.can_revoke || (isObserverRole && s.is_active && !s.is_current)) && (
                          <div className="flex flex-wrap items-center gap-1.5">
                            {isObserverRole && s.is_active && !s.is_current && (
                              <Button
                                variant={followedUserId === s.user_id ? "secondary" : "primary"}
                                size="sm"
                                icon={<Eye size={14} weight="bold" />}
                                onClick={() => {
                                  if (followedUserId === s.user_id) {
                                    stopFollowing();
                                  } else {
                                    followUser(s.user_id);
                                  }
                                }}
                              >
                                {followedUserId === s.user_id ? "Following" : "Follow"}
                              </Button>
                            )}
                            {s.can_revoke && (
                              <Button
                                variant="danger"
                                size="sm"
                                icon={<Prohibit size={14} weight="bold" />}
                                onClick={() => setConfirmTarget(s)}
                              >
                                Revoke
                              </Button>
                            )}
                          </div>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      <ConfirmDialog
        open={Boolean(confirmTarget)}
        onOpenChange={(open) => {
          if (!open) setConfirmTarget(null);
        }}
        title="Revoke Session Immediately?"
        message={
          confirmTarget
            ? `This will immediately sign out ${confirmTarget.user_email} from IP ${confirmTarget.last_ip || confirmTarget.ip_address || "unknown"} (${confirmTarget.geo_city || "Unknown location"}) and drop any live SSE stream.`
            : ""
        }
        confirmLabel="Revoke Session"
        loading={revoking}
        onConfirm={handleConfirmRevoke}
      />
    </Card>
  );
}
