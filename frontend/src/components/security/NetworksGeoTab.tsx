"use client";

import { Broadcast, Desktop, GlobeHemisphereWest, Info } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import type { SecurityOverview } from "./types";

type NetworksGeoTabProps = {
  overview: SecurityOverview | null;
};

export function NetworksGeoTab({ overview }: NetworksGeoTabProps) {
  const networks = overview?.networks ?? [];
  const locations = overview?.locations ?? [];
  const devices = overview?.devices ?? [];

  return (
    <div className="grid gap-5">
      <Card className="p-4 border-l-4 border-l-[var(--rl-black)] bg-[var(--rl-surface)]">
        <div className="flex items-start gap-3">
          <Info size={20} weight="bold" className="mt-0.5 shrink-0 text-[var(--rl-text-strong)]" />
          <div className="text-[13px] text-[var(--rl-text)]">
            <p className="font-semibold text-[var(--rl-text-strong)]">Network, City GeoIP & Device Fingerprinting Scope</p>
            <p className="mt-1 text-[var(--rl-text-muted)]">
              Over the public internet, routers strip Layer-2 hardware MAC addresses before packets leave the user&apos;s local Wi-Fi/LAN.
              To identify distinct networks and devices reliably, RiskLocker tracks <strong>real client IP</strong>, <strong>/24 network subnet</strong>,{" "}
              <strong>ISP/ASN</strong>, <strong>city/region GeoIP</strong>, and a <strong>browser/OS device fingerprint hash</strong>.
              For VPS-level local Docker bridge MAC/ARP tables and Nginx access logs, run <code className="font-mono text-[12px] bg-[var(--rl-bg)] px-1.5 py-0.5 rounded">sudo bash commands/audit-host-security.sh</code> on your server.
            </p>
          </div>
        </div>
      </Card>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card className="p-5 grid gap-4 content-start">
          <div className="flex items-center justify-between">
            <h3 className="text-[16px] font-bold text-[var(--rl-text-strong)] flex items-center gap-2">
              <Broadcast size={18} weight="bold" />
              Active Networks & Subnets ({networks.length})
            </h3>
          </div>
          {networks.length === 0 ? (
            <p className="text-[13px] text-[var(--rl-text-muted)]">No active network sessions.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-[13px]">
                <thead>
                  <tr className="border-b border-[var(--rl-border)]">
                    <th className="py-2 pr-3 text-left text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Subnet / Prefix</th>
                    <th className="py-2 pr-3 text-left text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">ISP & Area</th>
                    <th className="py-2 pr-3 text-left text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Users</th>
                    <th className="py-2 text-right text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Sessions</th>
                  </tr>
                </thead>
                <tbody>
                  {networks.map((net) => (
                    <tr key={net.network_prefix} className="border-b border-[var(--rl-border)]/70 align-top">
                      <td className="py-2.5 pr-3">
                        <div className="font-mono text-[12px] font-semibold text-[var(--rl-text-strong)]">{net.network_prefix}</div>
                        <div className="text-[11px] font-mono text-[var(--rl-text-muted)] mt-0.5">{net.ips.join(", ")}</div>
                      </td>
                      <td className="py-2.5 pr-3">
                        <div className="font-medium text-[var(--rl-text-strong)]">{net.isp}</div>
                        <div className="text-[12px] text-[var(--rl-text-muted)]">{net.city}, {net.country}</div>
                      </td>
                      <td className="py-2.5 pr-3 text-[12px] text-[var(--rl-text)]">
                        {net.users.join(", ")}
                      </td>
                      <td className="py-2.5 text-right">
                        <Badge variant="info">{net.session_count}</Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <div className="grid gap-5 content-start">
          <Card className="p-5 grid gap-4">
            <h3 className="text-[16px] font-bold text-[var(--rl-text-strong)] flex items-center gap-2">
              <GlobeHemisphereWest size={18} weight="bold" />
              Cities & Locations ({locations.length})
            </h3>
            {locations.length === 0 ? (
              <p className="text-[13px] text-[var(--rl-text-muted)]">No location data recorded for active sessions yet.</p>
            ) : (
              <div className="grid gap-2.5">
                {locations.map((loc) => (
                  <div
                    key={`${loc.city}-${loc.region}-${loc.country}`}
                    className="flex items-center justify-between gap-3 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] px-3 py-2.5"
                  >
                    <div className="min-w-0">
                      <div className="text-[13px] font-semibold text-[var(--rl-text-strong)]">
                        {[loc.city, loc.region, loc.country].filter(Boolean).join(", ")}
                      </div>
                      <div className="text-[12px] text-[var(--rl-text-muted)] truncate">
                        {loc.users.join(", ")}
                      </div>
                    </div>
                    <Badge variant="default">{loc.session_count} active</Badge>
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card className="p-5 grid gap-4">
            <h3 className="text-[16px] font-bold text-[var(--rl-text-strong)] flex items-center gap-2">
              <Desktop size={18} weight="bold" />
              Device & Browser Mix
            </h3>
            {devices.length === 0 ? (
              <p className="text-[13px] text-[var(--rl-text-muted)]">No active devices.</p>
            ) : (
              <div className="grid gap-2">
                {devices.map((dev) => (
                  <div
                    key={`${dev.device_type}-${dev.os}-${dev.browser}`}
                    className="flex items-center justify-between rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] px-3 py-2 text-[13px]"
                  >
                    <span className="font-medium text-[var(--rl-text-strong)]">
                      {dev.browser} · {dev.os} <span className="text-[var(--rl-text-muted)]">({dev.device_type})</span>
                    </span>
                    <Badge variant="info">{dev.count}</Badge>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
