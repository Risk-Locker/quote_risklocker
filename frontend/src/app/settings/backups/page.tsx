"use client";

import { useEffect, useState } from "react";
import {
  ArrowsClockwise,
  CheckCircle,
  CloudArrowUp,
  Database,
  HardDrives,
  ShieldCheck,
  TerminalWindow,
  WarningCircle,
} from "@phosphor-icons/react";
import { AppShell } from "@/components/app-shell";
import { SettingsNav } from "@/components/settings-nav";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { formatMalaysiaDateTime } from "@/lib/date-format";

type BackupStatusResponse = {
  health: "ready" | "local_only" | "stale" | "error" | "uninitialized";
  summary: string;
  status_file_present: boolean;
  backup_script_available: boolean;
  onedrive_connected: boolean;
  rclone_remote: string;
  last_attempt_at?: string | null;
  last_local_backup_at?: string | null;
  local_backup_age_hours?: number | null;
  last_onedrive_sync_at?: string | null;
  last_storage_sync_at?: string | null;
  last_restore_verified_at?: string | null;
  last_restore_status?: string | null;
  last_restore_motor_migrations?: number | null;
  last_restore_nonmotor_migrations?: number | null;
  local_dump_count: number;
  local_backup_bytes: number;
  motor_dump_bytes: number;
  nonmotor_dump_bytes: number;
  last_error?: string;
  staging: {
    provisioned: boolean;
    running: boolean;
    script_available: boolean;
  };
  app_stage_label?: string;
  outbound_emails_disabled?: boolean;
};

function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return "0 KB";
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export default function SettingsBackupsPage() {
  const [status, setStatus] = useState<BackupStatusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const { toast } = useToast();

  async function load() {
    setError("");
    try {
      const data = await api<BackupStatusResponse>("/system/backups/status");
      setStatus(data);
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function handleRunBackup() {
    setRunning(true);
    setError("");
    try {
      const res = await api<{ ok: boolean; message: string; status: BackupStatusResponse }>("/system/backups/run", {
        method: "POST",
      });
      setStatus(res.status);
      toast(res.message || "Backup completed.", "success");
    } catch (err) {
      const msg = apiErrorMessage(err);
      setError(msg);
      toast(msg, "error");
    } finally {
      setRunning(false);
    }
  }

  const healthVariant =
    status?.health === "ready"
      ? "success"
      : status?.health === "local_only"
        ? "warning"
        : status?.health === "error" || status?.health === "stale"
          ? "danger"
          : "default";

  return (
    <AppShell>
      <section className="grid gap-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-[30px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
              Backups &amp; Staging
            </h1>
            <p className="text-[14px] text-[var(--rl-text-muted)]">
              Automated encrypted PostgreSQL snapshots, Microsoft OneDrive 1 TB sync, weekly restore drills, and on-demand staging.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Button variant="secondary" icon={<ArrowsClockwise size={16} weight="bold" />} onClick={() => void load()}>
              Refresh
            </Button>
            <Button
              variant="primary"
              loading={running}
              disabled={!status?.backup_script_available}
              icon={<CloudArrowUp size={16} weight="bold" />}
              onClick={() => void handleRunBackup()}
            >
              Run Backup Now
            </Button>
          </div>
        </div>

        <SettingsNav />

        {error ? (
          <div className="flex items-start gap-2 rounded-[var(--rl-radius-sm)] bg-[var(--rl-red-light)] px-3.5 py-2.5 text-[13px] font-medium text-[var(--rl-red)]">
            <WarningCircle size={17} weight="fill" className="mt-0.5 shrink-0" />
            <span>{error}</span>
          </div>
        ) : null}

        {loading && !status ? (
          <Card className="p-6 text-[14px] text-[var(--rl-text-muted)]">Loading backup telemetry…</Card>
        ) : status ? (
          <div className="grid gap-5 lg:grid-cols-2">
            <Card className="p-5 grid gap-4">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <HardDrives size={20} weight="bold" className="text-[var(--rl-text-strong)]" />
                  <h2 className="text-[16px] font-bold text-[var(--rl-text-strong)]">
                    Database Backup Ring Buffer
                  </h2>
                </div>
                <Badge variant={healthVariant}>
                  {status.health === "ready"
                    ? "Local + OneDrive Ready"
                    : status.health === "local_only"
                      ? "Local Active · OneDrive Pending"
                      : status.health.toUpperCase()}
                </Badge>
              </div>
              <p className="text-[13px] text-[var(--rl-text-muted)]">{status.summary}</p>

              <div className="grid gap-2.5 sm:grid-cols-2 text-[13px]">
                <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-3">
                  <div className="text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">Last Local Dump</div>
                  <div className="mt-1 font-mono text-[13px] font-semibold text-[var(--rl-text-strong)]">
                    {status.last_local_backup_at ? formatMalaysiaDateTime(status.last_local_backup_at) : "Not recorded"}
                  </div>
                </div>
                <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-3">
                  <div className="text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">Motor / Non-Motor Dumps</div>
                  <div className="mt-1 font-mono text-[13px] font-semibold text-[var(--rl-text-strong)]">
                    {formatBytes(status.motor_dump_bytes)} / {formatBytes(status.nonmotor_dump_bytes)}
                  </div>
                </div>
                <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-3">
                  <div className="text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">48h Local Ring Files</div>
                  <div className="mt-1 font-mono text-[13px] font-semibold text-[var(--rl-text-strong)]">
                    {status.local_dump_count} files ({formatBytes(status.local_backup_bytes)})
                  </div>
                </div>
                <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-3">
                  <div className="text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">Weekly Restore Drill</div>
                  <div className="mt-1 font-mono text-[13px] font-semibold text-[var(--rl-text-strong)]">
                    {status.last_restore_verified_at
                      ? `${formatMalaysiaDateTime(status.last_restore_verified_at)} (${status.last_restore_status || "ok"})`
                      : "Pending first drill"}
                  </div>
                </div>
              </div>
            </Card>

            <Card className="p-5 grid gap-4">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <CloudArrowUp size={20} weight="bold" className="text-[var(--rl-text-strong)]" />
                  <h2 className="text-[16px] font-bold text-[var(--rl-text-strong)]">
                    Microsoft OneDrive 1 TB (AES-256 Encrypted)
                  </h2>
                </div>
                <Badge variant={status.onedrive_connected ? "success" : "warning"}>
                  {status.onedrive_connected ? "Connected" : "One-Time Link Needed"}
                </Badge>
              </div>

              <div className="grid gap-2.5 sm:grid-cols-2 text-[13px]">
                <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-3">
                  <div className="text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">Last DB Cloud Sync</div>
                  <div className="mt-1 font-mono text-[13px] font-semibold text-[var(--rl-text-strong)]">
                    {status.last_onedrive_sync_at ? formatMalaysiaDateTime(status.last_onedrive_sync_at) : "Not synced yet"}
                  </div>
                </div>
                <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-3">
                  <div className="text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">Last PDF Storage Sync</div>
                  <div className="mt-1 font-mono text-[13px] font-semibold text-[var(--rl-text-strong)]">
                    {status.last_storage_sync_at ? formatMalaysiaDateTime(status.last_storage_sync_at) : "Scheduled nightly 02:15 MYT"}
                  </div>
                </div>
              </div>

              {!status.onedrive_connected ? (
                <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-3.5 text-[12.5px] space-y-2">
                  <div className="font-semibold text-[var(--rl-text-strong)] flex items-center gap-1.5">
                    <TerminalWindow size={15} weight="bold" />
                    Link Your 1 TB OneDrive (One-Time 60-Second Step)
                  </div>
                  <p className="text-[var(--rl-text-muted)]">
                    1. On your Windows PC, run <code className="font-mono text-[var(--rl-text-strong)]">rclone authorize &quot;onedrive&quot;</code> and sign in.
                  </p>
                  <p className="text-[var(--rl-text-muted)]">
                    2. On the VPS, run <code className="font-mono text-[var(--rl-text-strong)]">rclone config</code> to add remote{" "}
                    <code className="font-mono text-[var(--rl-text-strong)]">rl_onedrive</code> and crypt wrapper{" "}
                    <code className="font-mono text-[var(--rl-text-strong)]">{status.rclone_remote}</code>, then click{" "}
                    <strong>Run Backup Now</strong>.
                  </p>
                </div>
              ) : (
                <div className="flex items-center gap-2 text-[13px] font-medium text-[var(--rl-success)]">
                  <CheckCircle size={17} weight="fill" />
                  <span>Client-side AES-256 encryption active before upload to OneDrive.</span>
                </div>
              )}
            </Card>

            <Card className="p-5 grid gap-3 lg:col-span-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Database size={20} weight="bold" className="text-[var(--rl-text-strong)]" />
                  <h2 className="text-[16px] font-bold text-[var(--rl-text-strong)]">
                    On-Demand Isolated Staging Environment (3.7 GB VPS Mode)
                  </h2>
                </div>
                <div className="flex items-center gap-2">
                  <Badge variant={status.staging.running ? "warning" : "default"}>
                    {status.staging.running ? "Running (:3010 / :8110)" : "Stopped (0 MB RAM)"}
                  </Badge>
                  <Badge variant="success">
                    <ShieldCheck size={12} weight="bold" className="mr-1 inline" />
                    Emails Neutered
                  </Badge>
                </div>
              </div>
              <p className="text-[13px] text-[var(--rl-text-muted)]">
                Staging runs on separate PostgreSQL databases (<code className="font-mono">rl_motor_staging</code> and{" "}
                <code className="font-mono">rl_nonmotor_staging</code>), uses the isolated{" "}
                <code className="font-mono">risklocker-staging-pdfs</code> bucket, and sets{" "}
                <code className="font-mono">DISABLE_OUTBOUND_EMAILS=true</code> so tests never touch live data or email staff.
              </p>
              <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-3.5 py-2.5 font-mono text-[12px] text-[var(--rl-text-strong)]">
                sudo bash deploy/staging-ctl.sh refresh &amp;&amp; sudo bash deploy/staging-ctl.sh start &nbsp;|&nbsp; sudo bash deploy/staging-ctl.sh stop
              </div>
            </Card>
          </div>
        ) : null}
      </section>
    </AppShell>
  );
}
