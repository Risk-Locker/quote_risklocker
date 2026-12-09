"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Bell, FloppyDisk, ShieldCheck, WarningCircle } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useToast } from "@/components/ui/toast";
import type { AlertRecipientOption, SecurityPolicyConfig } from "./types";

export function SecurityPoliciesTab({ refreshNonce = 0 }: { refreshNonce?: number }) {
  const { toast } = useToast();
  const [policy, setPolicy] = useState<SecurityPolicyConfig | null>(null);
  const [availableRecipients, setAvailableRecipients] = useState<AlertRecipientOption[]>([]);
  const [trustedText, setTrustedText] = useState("");
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const prevRefreshRef = useRef(refreshNonce);

  const loadPolicy = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await api<{
        policy: SecurityPolicyConfig;
        available_recipients?: AlertRecipientOption[];
      }>("/security/policies");
      setPolicy(res.policy);
      setAvailableRecipients(res.available_recipients || []);
      setTrustedText((res.policy.trusted_ips_json || []).join("\n"));
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadPolicy();
  }, [loadPolicy]);

  useEffect(() => {
    if (refreshNonce !== prevRefreshRef.current) {
      prevRefreshRef.current = refreshNonce;
      void loadPolicy();
    }
  }, [refreshNonce, loadPolicy]);

  async function savePolicy(e: React.FormEvent) {
    e.preventDefault();
    if (!policy) return;
    setSaving(true);
    setError("");
    try {
      const trustedList = trustedText
        .split(/[\n,]+/)
        .map((s) => s.trim())
        .filter(Boolean);
      const { updated_by: _ub, updated_at: _ua, ...mutablePolicy } = policy;
      void _ub;
      void _ua;
      const res = await api<{
        policy: SecurityPolicyConfig;
        available_recipients?: AlertRecipientOption[];
      }>("/security/policies", {
        method: "PATCH",
        body: JSON.stringify({
          ...mutablePolicy,
          trusted_ips_json: trustedList,
        }),
      });
      setPolicy(res.policy);
      if (res.available_recipients) {
        setAvailableRecipients(res.available_recipients);
      }
      setTrustedText((res.policy.trusted_ips_json || []).join("\n"));
      toast("Security policies saved and synced across all backend workers.", "success");
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  if (!policy) {
    return (
      <Card className="p-6 text-[13px] text-[var(--rl-text-muted)]">
        {loading ? "Loading DB-driven security policies…" : error || "Unable to load policy configuration."}
      </Card>
    );
  }

  const update = <K extends keyof SecurityPolicyConfig>(key: K, val: SecurityPolicyConfig[K]) => {
    setPolicy((prev) => (prev ? { ...prev, [key]: val } : prev));
  };

  const selectedRecipientIds = policy.alert_recipient_user_ids_json || [];
  const selectedSet = new Set(selectedRecipientIds);
  const perLoginEmails = 1 + (policy.notify_user_on_login ? 1 : 0) + selectedRecipientIds.length;
  const maxDailyLogins = Math.floor(100 / Math.max(1, perLoginEmails));

  const toggleRecipient = (userId: string) => {
    const next = selectedSet.has(userId)
      ? selectedRecipientIds.filter((id) => id !== userId)
      : [...selectedRecipientIds, userId];
    update("alert_recipient_user_ids_json", next);
  };

  return (
    <form onSubmit={savePolicy} className="grid gap-5">
      {error ? (
        <div className="flex items-start gap-2 rounded-[var(--rl-radius-sm)] bg-[var(--rl-red-light)] px-3.5 py-2.5 text-[13px] font-semibold text-[var(--rl-red)]">
          <WarningCircle size={16} weight="fill" className="shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      ) : null}

      <Card className="p-5 grid gap-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-[15px] font-bold text-[var(--rl-text-strong)] flex items-center gap-2">
              <ShieldCheck size={18} weight="bold" />
              Authentication Mode &amp; Geolocation Policy
            </h3>
            <p className="text-[12.5px] text-[var(--rl-text-muted)]">
              Changes take effect immediately across all workers. Switching to strict Google+OTP requires Dev Google &amp; Outlook emails set.
            </p>
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <label className="grid gap-1">
            <span className="text-[12px] font-semibold text-[var(--rl-text-strong)]">Auth Cutover Mode</span>
            <Select value={policy.auth_mode} onChange={(e) => update("auth_mode", e.target.value as SecurityPolicyConfig["auth_mode"])}>
              <option value="transition">Transition (Google+OTP &amp; Legacy Password)</option>
              <option value="google_otp_only">Strict Google OAuth + Outlook OTP Only</option>
            </Select>
          </label>

          <label className="grid gap-1">
            <span className="text-[12px] font-semibold text-[var(--rl-text-strong)]">OTP Length</span>
            <Select value={String(policy.otp_length)} onChange={(e) => update("otp_length", Number(e.target.value) as 6 | 8)}>
              <option value="8">8 Digits (Recommended)</option>
              <option value="6">6 Digits</option>
            </Select>
          </label>

          <label className="grid gap-1">
            <span className="text-[12px] font-semibold text-[var(--rl-text-strong)]">OTP Lifetime (Seconds)</span>
            <Input type="number" min={30} max={300} value={policy.otp_ttl_seconds} onChange={(e) => update("otp_ttl_seconds", Number(e.target.value))} />
          </label>

          <label className="grid gap-1">
            <span className="text-[12px] font-semibold text-[var(--rl-text-strong)]">OTP Max Attempts</span>
            <Input type="number" min={1} max={10} value={policy.otp_max_attempts} onChange={(e) => update("otp_max_attempts", Number(e.target.value))} />
          </label>
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 pt-2">
          <label className="flex items-center gap-2 text-[13px] font-medium cursor-pointer">
            <input type="checkbox" checked={policy.require_live_geolocation} onChange={(e) => update("require_live_geolocation", e.target.checked)} className="h-4 w-4" />
            <span>Require live browser geolocation before OAuth</span>
          </label>
          <label className="flex items-center gap-2 text-[13px] font-medium cursor-pointer">
            <input type="checkbox" checked={policy.auto_revoke_on_ip_change} onChange={(e) => update("auto_revoke_on_ip_change", e.target.checked)} className="h-4 w-4" />
            <span>Auto-revoke session on IP change</span>
          </label>
          <label className="flex items-center gap-2 text-[13px] font-medium cursor-pointer">
            <input type="checkbox" checked={policy.auto_revoke_on_device_change} onChange={(e) => update("auto_revoke_on_device_change", e.target.checked)} className="h-4 w-4" />
            <span>Auto-revoke session on device fingerprint change</span>
          </label>
          <label className="flex items-center gap-2 text-[13px] font-medium cursor-pointer">
            <input type="checkbox" checked={policy.auto_ban_unauthorized_google} onChange={(e) => update("auto_ban_unauthorized_google", e.target.checked)} className="h-4 w-4" />
            <span>Auto-ban unauthorized Google accounts &amp; devices</span>
          </label>
          <label className="flex items-center gap-2 text-[13px] font-medium cursor-pointer">
            <input type="checkbox" checked={policy.auto_ban_unauthorized_ip} onChange={(e) => update("auto_ban_unauthorized_ip", e.target.checked)} className="h-4 w-4" />
            <span>Also auto-ban IP on unauthorized Google login</span>
          </label>
          <label className="flex items-center gap-2 text-[13px] font-medium cursor-pointer">
            <input type="checkbox" checked={policy.bot_trap_enabled} onChange={(e) => update("bot_trap_enabled", e.target.checked)} className="h-4 w-4" />
            <span>Enable OWASP WAF &amp; /wp-admin Honeypot Shield</span>
          </label>
        </div>
      </Card>

      <Card className="p-5 grid gap-4">
        <h3 className="text-[15px] font-bold text-[var(--rl-text-strong)]">Session Lifetime, Geofence &amp; Trusted Office Networks</h3>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <label className="grid gap-1">
            <span className="text-[12px] font-semibold text-[var(--rl-text-strong)]">Session Idle Timeout (Hours)</span>
            <Input type="number" min={1} max={72} value={policy.session_idle_hours} onChange={(e) => update("session_idle_hours", Number(e.target.value))} />
          </label>
          <label className="grid gap-1">
            <span className="text-[12px] font-semibold text-[var(--rl-text-strong)]">Session Hard Max (Hours)</span>
            <Input type="number" min={1} max={720} value={policy.session_max_hours} onChange={(e) => update("session_max_hours", Number(e.target.value))} />
          </label>
          <label className="grid gap-1">
            <span className="text-[12px] font-semibold text-[var(--rl-text-strong)]">Max Active Sessions / Staff</span>
            <Input type="number" min={1} max={10} value={policy.max_active_sessions_per_user} onChange={(e) => update("max_active_sessions_per_user", Number(e.target.value))} />
          </label>
          <label className="grid gap-1">
            <span className="text-[12px] font-semibold text-[var(--rl-text-strong)]">IP Drift Tolerance</span>
            <Select value={policy.ip_drift_match_mode} onChange={(e) => update("ip_drift_match_mode", e.target.value as SecurityPolicyConfig["ip_drift_match_mode"])}>
              <option value="exact">Exact IP Match (Strict)</option>
              <option value="subnet_24">/24 Subnet Tolerance</option>
            </Select>
          </label>
        </div>

        <div className="grid gap-4 border-t border-[var(--rl-border)] pt-4">
          <label className="flex items-center gap-2 text-[13px] font-semibold cursor-pointer">
            <input type="checkbox" checked={policy.geofence_enabled} onChange={(e) => update("geofence_enabled", e.target.checked)} className="h-4 w-4" />
            <span>Enable Configurable Office / Region Geofence Overlay</span>
          </label>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <label className="grid gap-1">
              <span className="text-[12px] font-semibold">Geofence Label</span>
              <Input value={policy.geofence_label || ""} placeholder="e.g. Setia Tropika HQ" onChange={(e) => update("geofence_label", e.target.value || null)} />
            </label>
            <label className="grid gap-1">
              <span className="text-[12px] font-semibold">Center Lat</span>
              <Input type="number" step="0.000001" value={policy.geofence_center_lat ?? ""} placeholder="1.5469" onChange={(e) => update("geofence_center_lat", e.target.value ? Number(e.target.value) : null)} />
            </label>
            <label className="grid gap-1">
              <span className="text-[12px] font-semibold">Center Lng</span>
              <Input type="number" step="0.000001" value={policy.geofence_center_lng ?? ""} placeholder="103.7128" onChange={(e) => update("geofence_center_lng", e.target.value ? Number(e.target.value) : null)} />
            </label>
            <label className="grid gap-1">
              <span className="text-[12px] font-semibold">Radius (km)</span>
              <Input type="number" step="0.5" min={0.5} value={policy.geofence_radius_km ?? ""} placeholder="15" onChange={(e) => update("geofence_radius_km", e.target.value ? Number(e.target.value) : null)} />
            </label>
            <label className="grid gap-1">
              <span className="text-[12px] font-semibold">Outside Action</span>
              <Select value={policy.geofence_action} onChange={(e) => update("geofence_action", e.target.value as SecurityPolicyConfig["geofence_action"])}>
                <option value="alert_only">Alert Only (Safe)</option>
                <option value="block">Block Login</option>
              </Select>
            </label>
          </div>
        </div>

        <label className="grid gap-1.5 border-t border-[var(--rl-border)] pt-4">
          <span className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">
            Trusted Office IPs / CIDRs (Immune from Auto-Ban, one per line)
          </span>
          <textarea
            rows={3}
            value={trustedText}
            onChange={(e) => setTrustedText(e.target.value)}
            placeholder="203.0.113.10/32"
            className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-2.5 font-mono text-[12.5px] text-[var(--rl-text-strong)]"
          />
        </label>
      </Card>

      <Card className="p-5 grid gap-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="text-[15px] font-bold text-[var(--rl-text-strong)] flex items-center gap-2">
              <Bell size={18} weight="bold" />
              Email Notification Recipients &amp; Daily Quota
            </h3>
            <p className="text-[12.5px] text-[var(--rl-text-muted)]">
              Choose exactly which users (any role, including Staff) receive sign-in notifications and blocked intrusion alerts. Leave empty to send OTPs + user confirmations only.
            </p>
          </div>
          {selectedRecipientIds.length > 0 ? (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => update("alert_recipient_user_ids_json", [])}
            >
              Clear all
            </Button>
          ) : null}
        </div>

        <label className="flex items-center gap-2.5 text-[13px] font-medium text-[var(--rl-text-strong)] cursor-pointer">
          <input
            type="checkbox"
            checked={policy.notify_user_on_login}
            onChange={(e) => update("notify_user_on_login", e.target.checked)}
            className="h-4 w-4"
          />
          <span>Also send sign-in confirmation email to the user who signed in</span>
        </label>

        <div className="grid gap-2 border-t border-[var(--rl-border)] pt-4">
          <div className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">
            Additional Alert Recipients ({selectedRecipientIds.length} selected)
          </div>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {availableRecipients.map((u) => {
              const checked = selectedSet.has(u.id);
              return (
                <label
                  key={u.id}
                  className={`flex items-start gap-2.5 rounded-[var(--rl-radius-sm)] border p-3 cursor-pointer transition-colors ${
                    checked
                      ? "border-[var(--rl-text-strong)] bg-[var(--rl-bg)]"
                      : "border-[var(--rl-border)] bg-[var(--rl-surface)] hover:border-[var(--rl-text-muted)]"
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => toggleRecipient(u.id)}
                    className="mt-0.5 h-4 w-4 shrink-0"
                  />
                  <div className="min-w-0 flex-1 grid gap-0.5">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span className="truncate text-[13px] font-semibold text-[var(--rl-text-strong)]">
                        {u.name}
                      </span>
                      <Badge variant={u.role === "dev" ? "danger" : "default"}>
                        {u.role}
                      </Badge>
                    </div>
                    <span className="truncate font-mono text-[11.5px] text-[var(--rl-text-muted)]">
                      {u.delivery_email}
                    </span>
                  </div>
                </label>
              );
            })}
          </div>
        </div>

        <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-3.5 text-[12.5px] text-[var(--rl-text)] grid gap-1">
          <div className="flex flex-wrap items-center justify-between gap-2 font-semibold text-[var(--rl-text-strong)]">
            <span>
              Estimated quota usage: {perLoginEmails} email{perLoginEmails === 1 ? "" : "s"} per staff sign-in
            </span>
            <span className="font-mono">
              Up to ~{maxDailyLogins} logins / day (100/day Resend cap)
            </span>
          </div>
          <p className="text-[12px] text-[var(--rl-text-muted)]">
            Breakdown: 1 OTP{policy.notify_user_on_login ? " + 1 user confirmation" : ""} + {selectedRecipientIds.length} alert recipient{selectedRecipientIds.length === 1 ? "" : "s"}. If a selected recipient signs in themselves, their email is deduplicated and sent only once (never twice).
          </p>
        </div>

        <div className="flex justify-end pt-1">
          <Button type="submit" loading={saving} icon={<FloppyDisk size={16} weight="bold" />}>
            Save Security Policies
          </Button>
        </div>
      </Card>
    </form>
  );
}
