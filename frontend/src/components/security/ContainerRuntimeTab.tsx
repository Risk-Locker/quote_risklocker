"use client";

import { CheckCircle, Copy, Database, HardDrives, Pulse, TerminalWindow, WarningCircle } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useToast } from "@/components/ui/toast";
import { formatMalaysiaTime } from "@/lib/date-format";
import type { SecurityRuntimeTelemetry } from "./types";

type ContainerRuntimeTabProps = {
  runtime: SecurityRuntimeTelemetry | null;
};

function formatUptime(seconds: number): string {
  const hrs = Math.floor(seconds / 3600);
  const mins = Math.floor((seconds % 3600) / 60);
  const secs = seconds % 60;
  return `${hrs}h ${mins}m ${secs}s`;
}

export function ContainerRuntimeTab({ runtime }: ContainerRuntimeTabProps) {
  const { toast } = useToast();

  if (!runtime) {
    return (
      <Card className="p-6 text-[13px] text-[var(--rl-text-muted)]">
        Loading container and runtime telemetry...
      </Card>
    );
  }

  const c = runtime.container;

  async function copyHostCommand() {
    try {
      await navigator.clipboard.writeText("sudo bash commands/audit-host-security.sh");
      toast("VPS host audit command copied.", "success");
    } catch {
      toast("Copy failed — run: sudo bash commands/audit-host-security.sh", "error");
    }
  }

  return (
    <div className="grid gap-5">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card className="p-4">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Container / Hostname</div>
          <div className="mt-1 font-mono text-[15px] font-bold text-[var(--rl-text-strong)] truncate">{c.hostname}</div>
          <div className="mt-1.5 flex items-center gap-2">
            <Badge variant={c.in_docker ? "info" : "default"}>{c.in_docker ? "Docker Container" : "Host Process"}</Badge>
            <Badge variant={c.is_root ? "danger" : "success"}>{c.is_root ? "ROOT (Hardening needed)" : `Non-root (${c.user})`}</Badge>
          </div>
        </Card>

        <Card className="p-4">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Runtime & Uptime</div>
          <div className="mt-1 text-[15px] font-bold text-[var(--rl-text-strong)]">{formatUptime(c.uptime_seconds)}</div>
          <div className="mt-1 text-[12px] text-[var(--rl-text-muted)]">
            Python {c.python_version} · PID {c.pid} · Env: {c.app_env}
          </div>
        </Card>

        <Card className="p-4">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Live SSE Streams</div>
          <div className="mt-1 text-[20px] font-bold text-[var(--rl-text-strong)]">{runtime.sse_connections.length}</div>
          <div className="mt-1 text-[12px] text-[var(--rl-text-muted)]">Connected real-time clients</div>
        </Card>

        <Card className="p-4">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Memory & Postgres Clients</div>
          <div className="mt-1 text-[15px] font-bold text-[var(--rl-text-strong)]">
            {c.memory_mb !== null ? `${c.memory_mb} MB` : "N/A"} · {runtime.db_connections.length} DB conns
          </div>
          <div className="mt-1 text-[12px] text-[var(--rl-text-muted)]">{c.platform}</div>
        </Card>
      </div>

      <Card className="p-5 grid gap-3">
        <h3 className="text-[15px] font-bold text-[var(--rl-text-strong)] flex items-center gap-2">
          <HardDrives size={18} weight="bold" />
          Security Posture Controls
        </h3>
        <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
          {runtime.posture_checks.map((chk) => (
            <div key={chk.key} className="flex items-start gap-2.5 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] p-3">
              {chk.ok ? (
                <CheckCircle size={18} weight="fill" className="shrink-0 text-[var(--rl-success)] mt-0.5" />
              ) : (
                <WarningCircle size={18} weight="fill" className="shrink-0 text-[var(--rl-warning)] mt-0.5" />
              )}
              <div className="min-w-0">
                <div className="text-[13px] font-semibold text-[var(--rl-text-strong)]">{chk.label}</div>
                <div className="text-[12px] text-[var(--rl-text-muted)]">{chk.detail}</div>
              </div>
            </div>
          ))}
        </div>
        {runtime.security_engine ? (
          <div className="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-5 rounded-[var(--rl-radius-sm)] bg-[var(--rl-bg)] p-3 text-[12px]">
            <div>
              <span className="text-[var(--rl-text-muted)]">Auth Mode:</span>{" "}
              <strong className="font-mono text-[var(--rl-text-strong)]">{runtime.security_engine.auth_mode}</strong>
            </div>
            <div>
              <span className="text-[var(--rl-text-muted)]">Google OAuth:</span>{" "}
              <strong className="text-[var(--rl-text-strong)]">{runtime.security_engine.google_oauth_configured ? "Ready" : "Missing"}</strong>
            </div>
            <div>
              <span className="text-[var(--rl-text-muted)]">BanCache Active:</span>{" "}
              <strong className="font-mono text-[var(--rl-text-strong)]">{runtime.security_engine.ban_cache?.total_active ?? 0}</strong>
            </div>
            <div>
              <span className="text-[var(--rl-text-muted)]">Threat RAM Queue:</span>{" "}
              <strong className="font-mono text-[var(--rl-text-strong)]">{runtime.security_engine.threat_buffer_keys}</strong>
            </div>
            <div>
              <span className="text-[var(--rl-text-muted)]">Offline MMDB:</span>{" "}
              <strong className="text-[var(--rl-text-strong)]">{runtime.security_engine.mmdb_loaded ? "Loaded" : "Fallback API"}</strong>
            </div>
          </div>
        ) : null}
      </Card>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card className="p-5 grid gap-3 content-start">
          <h3 className="text-[15px] font-bold text-[var(--rl-text-strong)] flex items-center gap-2">
            <Pulse size={18} weight="bold" />
            Active SSE Real-Time Streams ({runtime.sse_connections.length})
          </h3>
          {runtime.sse_connections.length === 0 ? (
            <p className="text-[13px] text-[var(--rl-text-muted)]">No active SSE streams right now.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-[12px]">
                <thead>
                  <tr className="border-b border-[var(--rl-border)]">
                    <th className="py-2 pr-3 text-left text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">User</th>
                    <th className="py-2 pr-3 text-left text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">IP</th>
                    <th className="py-2 text-left text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">Connected</th>
                  </tr>
                </thead>
                <tbody>
                  {runtime.sse_connections.map((sub) => (
                    <tr key={sub.sub_id} className="border-b border-[var(--rl-border)]/70">
                      <td className="py-2 pr-3 font-medium text-[var(--rl-text-strong)]">{sub.user_email || sub.user_id}</td>
                      <td className="py-2 pr-3 font-mono">{sub.ip_address || "unknown"}</td>
                      <td className="py-2 text-[var(--rl-text-muted)]">{formatMalaysiaTime(sub.connected_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card className="p-5 grid gap-3 content-start">
          <h3 className="text-[15px] font-bold text-[var(--rl-text-strong)] flex items-center gap-2">
            <Database size={18} weight="bold" />
            Active Postgres Connections ({runtime.db_connections.length})
          </h3>
          {runtime.db_connections.length === 0 ? (
            <p className="text-[13px] text-[var(--rl-text-muted)]">No Postgres connection telemetry available in this runtime.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-[12px]">
                <thead>
                  <tr className="border-b border-[var(--rl-border)]">
                    <th className="py-2 pr-3 text-left text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">PID / App</th>
                    <th className="py-2 pr-3 text-left text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">Client IP</th>
                    <th className="py-2 text-left text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">State</th>
                  </tr>
                </thead>
                <tbody>
                  {runtime.db_connections.map((conn) => (
                    <tr key={conn.pid} className="border-b border-[var(--rl-border)]/70">
                      <td className="py-2 pr-3">
                        <span className="font-mono font-semibold">{conn.pid}</span> · {conn.application}
                      </td>
                      <td className="py-2 pr-3 font-mono">{conn.client_addr}</td>
                      <td className="py-2"><Badge variant="info">{conn.state}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>

      <Card className="p-5 grid gap-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="text-[15px] font-bold text-[var(--rl-text-strong)] flex items-center gap-2">
            <TerminalWindow size={18} weight="bold" />
            Container Processes ({runtime.processes.length}) & Host Audit Script
          </h3>
          <Button variant="secondary" size="sm" icon={<Copy size={14} weight="bold" />} onClick={copyHostCommand}>
            Copy VPS Host Audit Command
          </Button>
        </div>
        <p className="text-[12px] text-[var(--rl-text-muted)]">
          For host-level Docker exec logs, SSH logins, local ARP/MAC neighbor tables, and Nginx top IPs, SSH into the VPS and run{" "}
          <code className="font-mono bg-[var(--rl-bg)] px-1.5 py-0.5 rounded">sudo bash commands/audit-host-security.sh</code>.
        </p>
        <div className="overflow-x-auto">
          <table className="w-full text-[12px]">
            <thead>
              <tr className="border-b border-[var(--rl-border)]">
                <th className="py-2 pr-3 text-left text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">PID</th>
                <th className="py-2 pr-3 text-left text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">Process</th>
                <th className="py-2 text-left text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">Command</th>
              </tr>
            </thead>
            <tbody>
              {runtime.processes.map((proc) => (
                <tr key={proc.pid} className="border-b border-[var(--rl-border)]/70">
                  <td className="py-2 pr-3 font-mono">{proc.pid}</td>
                  <td className="py-2 pr-3 font-semibold text-[var(--rl-text-strong)]">{proc.name}</td>
                  <td className="py-2 font-mono text-[var(--rl-text-muted)] break-all">{proc.cmdline}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
