"use client";

import { useCallback, useEffect, useState } from "react";
import { EnvelopeOpen, Prohibit, ShieldCheck, ShieldWarning } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useToast } from "@/components/ui/toast";
import { formatMalaysiaDateTime } from "@/lib/date-format";
import type { SecurityBanItem, SecurityThreatItem } from "./types";

export function ThreatsAndBansTab({ refreshNonce = 0 }: { refreshNonce?: number }) {
  const { toast } = useToast();
  const [threats, setThreats] = useState<SecurityThreatItem[]>([]);
  const [bans, setBans] = useState<SecurityBanItem[]>([]);
  const [categoryFilter, setCategoryFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  // Manual ban form
  const [banType, setBanType] = useState<SecurityBanItem["ban_type"]>("ip");
  const [banValue, setBanValue] = useState("");
  const [banReason, setBanReason] = useState("");
  const [banBusy, setBanBusy] = useState(false);

  const [banToRevoke, setBanToRevoke] = useState<SecurityBanItem | null>(null);
  const [revokeBusy, setRevokeBusy] = useState(false);

  const [unblockEmail, setUnblockEmail] = useState("");
  const [unblockBusy, setUnblockBusy] = useState(false);
  const [showLifted, setShowLifted] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams({ category: categoryFilter, hours: "168" });
      if (search.trim()) qs.set("search", search.trim());
      const [tRes, bRes] = await Promise.all([
        api<{ threats: SecurityThreatItem[] }>(`/security/threats?${qs.toString()}`),
        api<{ bans: SecurityBanItem[] }>(`/security/bans?active_only=${showLifted ? "false" : "true"}`),
      ]);
      setThreats(tRes.threats || []);
      setBans(bRes.bans || []);
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [categoryFilter, search, showLifted]);

  useEffect(() => {
    void loadData();
  }, [loadData, refreshNonce]);

  async function handleManualBan(e: React.FormEvent) {
    e.preventDefault();
    if (!banValue.trim() || !banReason.trim()) return;
    setBanBusy(true);
    setError("");
    try {
      await api("/security/bans", {
        method: "POST",
        body: JSON.stringify({ ban_type: banType, ban_value: banValue.trim(), reason: banReason.trim() }),
      });
      toast("Permanent security ban added.", "success");
      setBanValue("");
      setBanReason("");
      await loadData();
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setBanBusy(false);
    }
  }

  async function quickBanIp(ip: string, ruleId: string) {
    setError("");
    try {
      await api("/security/bans", {
        method: "POST",
        body: JSON.stringify({
          ban_type: "ip",
          ban_value: ip,
          reason: `Banned from SOC threat feed (${ruleId})`,
        }),
      });
      toast(`Permanently banned IP ${ip}.`, "success");
      await loadData();
    } catch (err) {
      setError(apiErrorMessage(err));
    }
  }

  async function handleUnblockEmail(targetEmail: string) {
    const clean = targetEmail.trim().toLowerCase();
    if (!clean || !clean.includes("@")) {
      setError("Enter a valid email address to unblock.");
      return;
    }
    setUnblockBusy(true);
    setError("");
    try {
      const res = await api<{ unblocked_count: number }>("/security/bans/unblock-email", {
        method: "POST",
        body: JSON.stringify({
          email: clean,
          lift_reason: "Email and linked device/IP blocks lifted from Security & Access Monitor",
        }),
      });
      if (res.unblocked_count > 0) {
        toast(`Freed ${clean} (${res.unblocked_count} block rule(s) lifted).`, "success");
      } else {
        toast(`No active blocks found for ${clean}.`, "info");
      }
      setUnblockEmail("");
      await loadData();
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setUnblockBusy(false);
    }
  }

  async function handleUnblockEmailSubmit(e: React.FormEvent) {
    e.preventDefault();
    await handleUnblockEmail(unblockEmail);
  }

  async function confirmRevokeBan() {
    if (!banToRevoke) return;
    setRevokeBusy(true);
    try {
      await api(`/security/bans/${banToRevoke.id}/revoke`, {
        method: "POST",
        body: JSON.stringify({ lift_reason: "Unbanned from Security & Access Monitor" }),
      });
      toast(`Unbanned ${banToRevoke.ban_value}.`, "success");
      setBanToRevoke(null);
      await loadData();
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setRevokeBusy(false);
    }
  }

  return (
    <div className="grid gap-5">
      {error ? (
        <div className="rounded-[var(--rl-radius-sm)] bg-[var(--rl-red-light)] px-3 py-2 text-[13px] font-semibold text-[var(--rl-red)]">
          {error}
        </div>
      ) : null}

      <Card className="p-5 grid gap-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-[15px] font-bold text-[var(--rl-text-strong)] flex items-center gap-2">
              <Prohibit size={18} weight="bold" className="text-[var(--rl-red)]" />
              {showLifted ? `Security Ban History (${bans.length})` : `Active Permanent Security Bans (${bans.length})`}
              {loading ? <span className="text-[11px] font-medium text-[var(--rl-text-muted)]">Syncing...</span> : null}
            </h3>
            <p className="text-[12.5px] text-[var(--rl-text-muted)]">
              Enforced in O(1) RAM before route handlers across all workers. Unbanning a blocked Google email automatically frees its linked device/IP blocks too.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-1.5 text-[12px] font-medium text-[var(--rl-text-muted)] cursor-pointer">
              <input
                type="checkbox"
                checked={showLifted}
                onChange={(e) => setShowLifted(e.target.checked)}
                className="h-3.5 w-3.5"
              />
              <span>Show Unbanned History</span>
            </label>
          </div>
        </div>

        <form
          onSubmit={handleUnblockEmailSubmit}
          className="flex flex-wrap items-end gap-3 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-3"
        >
          <label className="grid gap-1 flex-1 min-w-[240px]">
            <span className="text-[12px] font-semibold text-[var(--rl-text-strong)]">
              Free / Unblock Email (Lifts Email + Linked Device/IP Bans in One Click)
            </span>
            <Input
              type="email"
              placeholder="e.g. staff.member@gmail.com"
              value={unblockEmail}
              onChange={(e) => setUnblockEmail(e.target.value)}
              required
            />
          </label>
          <Button
            type="submit"
            variant="secondary"
            loading={unblockBusy}
            icon={<EnvelopeOpen size={15} weight="bold" />}
          >
            Free Email
          </Button>
        </form>

        <form onSubmit={handleManualBan} className="grid gap-3 sm:grid-cols-4 items-end">
          <label className="grid gap-1">
            <span className="text-[12px] font-semibold text-[var(--rl-text-strong)]">Ban Type</span>
            <Select value={banType} onChange={(e) => setBanType(e.target.value as SecurityBanItem["ban_type"])}>
              <option value="ip">IP Address</option>
              <option value="network_prefix">Network Subnet (/24)</option>
              <option value="google_email">Google Email</option>
              <option value="device_token_hash">Device Hash</option>
            </Select>
          </label>
          <label className="grid gap-1">
            <span className="text-[12px] font-semibold text-[var(--rl-text-strong)]">Target Value</span>
            <Input placeholder="e.g. 203.0.113.5 or attacker@gmail.com" value={banValue} onChange={(e) => setBanValue(e.target.value)} required />
          </label>
          <label className="grid gap-1">
            <span className="text-[12px] font-semibold text-[var(--rl-text-strong)]">Reason</span>
            <Input placeholder="Reason for permanent block" value={banReason} onChange={(e) => setBanReason(e.target.value)} required />
          </label>
          <Button type="submit" variant="danger" loading={banBusy}>
            Add Ban
          </Button>
        </form>

        <div className="overflow-x-auto">
          <table className="w-full text-[13px] min-w-[760px]">
            <thead>
              <tr className="border-b border-[var(--rl-border)]">
                <th className="py-2 px-2 text-left text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">Type / Target</th>
                <th className="py-2 px-2 text-left text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">Reason &amp; Source</th>
                <th className="py-2 px-2 text-left text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">Hits</th>
                <th className="py-2 px-2 text-left text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">Banned At</th>
                <th className="py-2 px-2 text-left text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">Action</th>
              </tr>
            </thead>
            <tbody>
              {bans.length === 0 ? (
                <tr>
                  <td colSpan={5} className="py-4 text-center text-[var(--rl-text-muted)]">
                    No active permanent bans recorded.
                  </td>
                </tr>
              ) : (
                bans.map((b) => (
                  <tr key={b.id} className="border-b border-[var(--rl-border)]/70">
                    <td className="py-2.5 px-2">
                      <Badge variant="danger">{b.ban_type}</Badge>
                      <div className="mt-1 font-mono font-semibold text-[var(--rl-text-strong)]">{b.ban_value}</div>
                    </td>
                    <td className="py-2.5 px-2">
                      <div className="text-[var(--rl-text-strong)]">{b.reason}</div>
                      <div className="text-[11px] text-[var(--rl-text-muted)]">Source: {b.source}</div>
                    </td>
                    <td className="py-2.5 px-2 font-mono">{b.hit_count}</td>
                    <td className="py-2.5 px-2 text-[12px] text-[var(--rl-text-muted)]">
                      {b.banned_at ? formatMalaysiaDateTime(b.banned_at) : "—"}
                    </td>
                    <td className="py-2.5 px-2">
                      {b.is_active ? (
                        <Button size="sm" variant="secondary" icon={<ShieldCheck size={14} />} onClick={() => setBanToRevoke(b)}>
                          Unban
                        </Button>
                      ) : (
                        <span className="text-[11.5px] text-[var(--rl-text-muted)]">
                          Unbanned {b.lifted_at ? formatMalaysiaDateTime(b.lifted_at) : ""}
                        </span>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </Card>

      <Card className="p-5 grid gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="text-[15px] font-bold text-[var(--rl-text-strong)] flex items-center gap-2">
            <ShieldWarning size={18} weight="bold" className="text-[var(--rl-red)]" />
            WAF, Bot Honeypot &amp; Unauthorized Attempt Feed ({threats.length})
          </h3>
          <div className="flex flex-wrap items-center gap-2">
            <Select value={categoryFilter} onChange={(e) => setCategoryFilter(e.target.value)} className="w-[180px]">
              <option value="all">All Categories</option>
              <option value="honeypot">Honeypot Traps</option>
              <option value="owasp_waf">OWASP Top 10 WAF</option>
              <option value="scanner_ua">Scanner User-Agents</option>
              <option value="unauthorized_oauth">Unauthorized Google</option>
              <option value="otp_bruteforce">OTP Brute-Force</option>
              <option value="session_hijack_ip">Session Hijack / Drift</option>
            </Select>
            <Input
              placeholder="Search IP, path, email..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-[220px]"
            />
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-[13px] min-w-[880px]">
            <thead>
              <tr className="border-b border-[var(--rl-border)]">
                <th className="py-2 px-2 text-left text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">Rule / OWASP</th>
                <th className="py-2 px-2 text-left text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">Source IP / Geo</th>
                <th className="py-2 px-2 text-left text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">Target / Attempted</th>
                <th className="py-2 px-2 text-left text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">Hits</th>
                <th className="py-2 px-2 text-left text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">Last Seen</th>
                <th className="py-2 px-2 text-left text-[11px] font-semibold uppercase text-[var(--rl-text-muted)]">Action</th>
              </tr>
            </thead>
            <tbody>
              {threats.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-4 text-center text-[var(--rl-text-muted)]">
                    No threats recorded in the selected window.
                  </td>
                </tr>
              ) : (
                threats.map((t) => (
                  <tr key={t.id} className="border-b border-[var(--rl-border)]/70 align-top">
                    <td className="py-2.5 px-2">
                      <div className="flex items-center gap-1.5">
                        <Badge variant={t.severity === "critical" || t.severity === "high" ? "danger" : "warning"}>
                          {t.category}
                        </Badge>
                        {t.owasp_code ? <span className="text-[11px] font-mono text-[var(--rl-text-muted)]">{t.owasp_code}</span> : null}
                      </div>
                      <div className="mt-1 font-semibold text-[var(--rl-text-strong)]">{t.rule_id}</div>
                    </td>
                    <td className="py-2.5 px-2 max-w-[260px]">
                      <div className="font-mono font-semibold text-[var(--rl-text-strong)]">{t.ip_address}</div>
                      {t.gps_address ? (
                        <div className="text-[11.5px] font-medium text-[var(--rl-text-strong)]">{t.gps_address}</div>
                      ) : null}
                      <div className="text-[11.5px] text-[var(--rl-text-muted)]">
                        {[t.geo_city, t.geo_country].filter(Boolean).join(", ") || "Geo pending"} {t.geo_isp ? `· ${t.geo_isp}` : ""}
                      </div>
                    </td>
                    <td className="py-2.5 px-2 max-w-[260px]">
                      <div className="font-mono text-[12px] truncate text-[var(--rl-text-strong)]">
                        {t.method ? `${t.method} ` : ""}{t.path || "—"}
                      </div>
                      {t.attempted_email ? (
                        <div className="text-[11.5px] text-[var(--rl-red)] font-medium">{t.attempted_email}</div>
                      ) : null}
                      <div className="text-[11px] text-[var(--rl-text-muted)]">{t.action_taken}</div>
                    </td>
                    <td className="py-2.5 px-2 font-mono">{t.hit_count}</td>
                    <td className="py-2.5 px-2 text-[12px] text-[var(--rl-text-muted)]">
                      {t.last_seen_at ? formatMalaysiaDateTime(t.last_seen_at) : "—"}
                    </td>
                    <td className="py-2.5 px-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        {t.attempted_email ? (
                          <Button
                            size="sm"
                            variant="secondary"
                            loading={unblockBusy}
                            icon={<EnvelopeOpen size={13} />}
                            onClick={() => void handleUnblockEmail(t.attempted_email!)}
                          >
                            Free Email
                          </Button>
                        ) : null}
                        <Button size="sm" variant="danger" onClick={() => void quickBanIp(t.ip_address, t.rule_id)}>
                          Ban IP
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </Card>

      <ConfirmDialog
        open={Boolean(banToRevoke)}
        onOpenChange={(open) => !open && setBanToRevoke(null)}
        title="Revoke Security Ban"
        message={`Lift permanent block on ${banToRevoke?.ban_value}?`}
        confirmLabel="Unban"
        loading={revokeBusy}
        onConfirm={confirmRevokeBan}
      />
    </div>
  );
}
