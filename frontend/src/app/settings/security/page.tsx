"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import type { Route } from "next";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  ArrowsClockwise,
  Broadcast,
  ClockCounterClockwise,
  GlobeHemisphereWest,
  HardDrives,
  Lock,
  MapTrifold,
  Prohibit,
  ShieldCheck,
  ShieldWarning,
  Users,
} from "@phosphor-icons/react";
import { AppShell } from "@/components/app-shell";
import { SettingsNav } from "@/components/settings-nav";
import { ActiveSessionsTab } from "@/components/security/ActiveSessionsTab";
import { AuditForensicsTab } from "@/components/security/AuditForensicsTab";
import { ContainerRuntimeTab } from "@/components/security/ContainerRuntimeTab";
import { NetworksGeoTab } from "@/components/security/NetworksGeoTab";
import { SecurityMapTab } from "@/components/security/SecurityMapTab";
import { SecurityPoliciesTab } from "@/components/security/SecurityPoliciesTab";
import { ThreatsAndBansTab } from "@/components/security/ThreatsAndBansTab";
import type {
  SecurityAuditEventItem,
  SecurityOverview,
  SecurityRuntimeTelemetry,
  SecuritySessionItem,
} from "@/components/security/types";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Spinner } from "@/components/ui/spinner";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { apiErrorMessage } from "@/lib/errors";
import { isAdminOrDev } from "@/lib/roles";

type SecurityTab = "map" | "sessions" | "threats" | "policies" | "networks" | "audit" | "runtime";

const VALID_TABS = new Set<SecurityTab>([
  "map",
  "sessions",
  "threats",
  "policies",
  "networks",
  "audit",
  "runtime",
]);

const VALID_HOURS = new Set([24, 72, 168, 720]);

const SECURITY_TABS: Array<{ key: SecurityTab; label: string; icon: typeof MapTrifold }> = [
  { key: "map", label: "Live SOC Map", icon: MapTrifold },
  { key: "sessions", label: "Active Sessions & Devices", icon: Users },
  { key: "threats", label: "Threats & Bans", icon: Prohibit },
  { key: "policies", label: "Security Policies", icon: ShieldCheck },
  { key: "networks", label: "Networks & GeoIP", icon: GlobeHemisphereWest },
  { key: "audit", label: "Forensic Audit Log", icon: ClockCounterClockwise },
  { key: "runtime", label: "Docker & Container", icon: HardDrives },
];

function parseTabParam(raw: string | null): SecurityTab {
  if (raw && VALID_TABS.has(raw as SecurityTab)) {
    return raw as SecurityTab;
  }
  return "map";
}

function parseHoursParam(raw: string | null): number {
  const num = Number(raw);
  return VALID_HOURS.has(num) ? num : 72;
}

function SettingsSecurityContent() {
  const { user } = useAuth();
  const { toast } = useToast();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const isAdmin = isAdminOrDev(user?.role);

  const activeTab = parseTabParam(searchParams.get("tab"));
  const mapHours = parseHoursParam(searchParams.get("hours"));

  const [refreshNonce, setRefreshNonce] = useState(0);
  const [overview, setOverview] = useState<SecurityOverview | null>(null);
  const [sessions, setSessions] = useState<SecuritySessionItem[]>([]);
  const [statusFilter, setStatusFilter] = useState<"active" | "revoked" | "all">("active");
  const [sessionSearch, setSessionSearch] = useState("");
  const [events, setEvents] = useState<SecurityAuditEventItem[]>([]);
  const [eventsTotal, setEventsTotal] = useState(0);
  const [auditCategory, setAuditCategory] = useState<"all" | "auth" | "mutations" | "admin">("all");
  const [auditSearch, setAuditSearch] = useState("");
  const [auditOffset, setAuditOffset] = useState(0);
  const [runtime, setRuntime] = useState<SecurityRuntimeTelemetry | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [confirmPanicOpen, setConfirmPanicOpen] = useState(false);
  const [panicLoading, setPanicLoading] = useState(false);

  const updateUrlParams = useCallback(
    (patch: { tab?: SecurityTab; hours?: number }) => {
      const next = new URLSearchParams(searchParams.toString());
      if (patch.tab !== undefined) {
        if (patch.tab === "map") next.delete("tab");
        else next.set("tab", patch.tab);
      }
      if (patch.hours !== undefined) {
        if (patch.hours === 72) next.delete("hours");
        else next.set("hours", String(patch.hours));
      }
      const qs = next.toString();
      const target = (qs ? `${pathname}?${qs}` : pathname) as Route;
      router.replace(target, { scroll: false });
    },
    [pathname, router, searchParams],
  );

  const loadAll = useCallback(async () => {
    if (!isAdmin) return;
    setLoading(true);
    setError("");
    try {
      const sessionParams = new URLSearchParams({ status: statusFilter, limit: "100" });
      if (sessionSearch.trim()) sessionParams.set("search", sessionSearch.trim());

      const auditParams = new URLSearchParams({
        category: auditCategory,
        limit: "50",
        offset: String(auditOffset),
      });
      if (auditSearch.trim()) auditParams.set("search", auditSearch.trim());

      const [ovRes, sessRes, auditRes, rtRes] = await Promise.all([
        api<SecurityOverview>("/security/overview"),
        api<{ sessions: SecuritySessionItem[] }>(`/security/sessions?${sessionParams.toString()}`),
        api<{ events: SecurityAuditEventItem[]; total: number }>(`/security/audit-events?${auditParams.toString()}`),
        api<SecurityRuntimeTelemetry>("/security/runtime"),
      ]);
      setOverview(ovRes);
      setSessions(sessRes.sessions);
      setEvents(auditRes.events);
      setEventsTotal(auditRes.total);
      setRuntime(rtRes);
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [isAdmin, statusFilter, sessionSearch, auditCategory, auditSearch, auditOffset]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  function handleUnifiedRefresh() {
    setRefreshNonce((n) => n + 1);
    void loadAll();
  }

  async function handleRevokeSession(session: SecuritySessionItem) {
    setError("");
    try {
      await api(`/security/sessions/${session.id}/revoke`, { method: "POST" });
      toast(`Revoked session for ${session.user_email}.`, "success");
      handleUnifiedRefresh();
    } catch (err) {
      const msg = apiErrorMessage(err);
      setError(msg);
      toast(msg, "error");
    }
  }

  async function handleRevokeAllOthers() {
    setPanicLoading(true);
    setError("");
    try {
      const res = await api<{ revoked_sessions: number }>("/security/sessions/revoke-all-others", { method: "POST" });
      toast(`Emergency lockdown: revoked ${res.revoked_sessions} other session(s).`, "success");
      setConfirmPanicOpen(false);
      handleUnifiedRefresh();
    } catch (err) {
      const msg = apiErrorMessage(err);
      setError(msg);
      toast(msg, "error");
    } finally {
      setPanicLoading(false);
    }
  }

  if (user && !isAdmin) {
    return (
      <AppShell>
        <Card className="p-8 text-center max-w-md mx-auto mt-10">
          <Lock size={28} className="mx-auto text-[var(--rl-text-muted)] mb-2" />
          <h1 className="text-base font-bold text-[var(--rl-text-strong)]">Administrators Only</h1>
          <p className="mt-1 text-[13px] text-[var(--rl-text-muted)]">
            Security &amp; Access Monitor is restricted to Dev and Admin accounts.
          </p>
        </Card>
      </AppShell>
    );
  }

  const kpis = overview?.kpis;

  return (
    <AppShell>
      <section className="grid gap-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-[28px] font-bold tracking-tight text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
              Security &amp; Access Monitor
            </h1>
            <p className="text-[13.5px] text-[var(--rl-text-muted)]">
              Live GPS sessions, Google Maps SOC, WAF &amp; ban enforcement, security policies, and forensic audit trail.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="secondary"
              size="sm"
              icon={<ArrowsClockwise size={15} weight="bold" />}
              loading={loading}
              onClick={handleUnifiedRefresh}
            >
              Refresh
            </Button>
            <Button
              variant="danger"
              size="sm"
              icon={<ShieldWarning size={15} weight="bold" />}
              onClick={() => setConfirmPanicOpen(true)}
            >
              Revoke All Other Sessions
            </Button>
          </div>
        </div>

        <SettingsNav />

        {error ? (
          <div className="rounded-[var(--rl-radius-sm)] bg-[var(--rl-red-light)] px-3.5 py-2.5 text-[13px] font-semibold text-[var(--rl-red)]">
            {error}
          </div>
        ) : null}

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
          <Card className="px-4 py-3">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Active Sessions</div>
            <div className="mt-1 text-[20px] font-bold tabular-nums text-[var(--rl-text-strong)]">{kpis?.active_sessions ?? "—"}</div>
            <div className="text-[11px] tabular-nums text-[var(--rl-text-muted)]">{kpis?.online_users_5m ?? 0} online (5m)</div>
          </Card>
          <Card className="px-4 py-3">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Unique IPs / Subnets</div>
            <div className="mt-1 text-[20px] font-bold tabular-nums text-[var(--rl-text-strong)]">
              {kpis ? `${kpis.unique_active_ips} / ${kpis.unique_active_networks}` : "—"}
            </div>
            <div className="text-[11px] text-[var(--rl-text-muted)]">Distinct active networks</div>
          </Card>
          <Card className="px-4 py-3">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Cities / Areas</div>
            <div className="mt-1 text-[20px] font-bold tabular-nums text-[var(--rl-text-strong)]">{kpis?.unique_active_cities ?? "—"}</div>
            <div className="text-[11px] text-[var(--rl-text-muted)]">GeoIP resolved areas</div>
          </Card>
          <Card className="px-4 py-3">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Live SSE Streams</div>
            <div className="mt-1 text-[20px] font-bold tabular-nums text-[var(--rl-text-strong)]">{kpis?.live_sse_streams ?? "—"}</div>
            <div className="text-[11px] text-[var(--rl-text-muted)]">Connected browser tabs</div>
          </Card>
          <Card className="px-4 py-3">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Failed / Blocked (24h)</div>
            <div className={`mt-1 text-[20px] font-bold tabular-nums ${(kpis?.failed_logins_24h ?? 0) > 0 ? "text-[var(--rl-red)]" : "text-[var(--rl-text-strong)]"}`}>
              {kpis?.failed_logins_24h ?? "—"}
            </div>
            <div className="text-[11px] tabular-nums text-[var(--rl-text-muted)]">{kpis?.total_audit_events_24h ?? 0} total events</div>
          </Card>
          <Card className="px-4 py-3">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Risk Signals</div>
            <div className={`mt-1 text-[20px] font-bold tabular-nums ${(kpis?.anomaly_sessions ?? 0) > 0 ? "text-[var(--rl-red)]" : "text-[var(--rl-success)]"}`}>
              {kpis?.anomaly_sessions ?? "—"}
            </div>
            <div className="text-[11px] text-[var(--rl-text-muted)]">IP drift / multi-network</div>
          </Card>
        </div>

        <div className="flex items-center justify-between gap-4 border-b border-[var(--rl-border)]">
          <nav className="flex max-w-full gap-5 overflow-x-auto" aria-label="Security monitor sections" role="tablist">
            {SECURITY_TABS.map((tab) => {
              const Icon = tab.icon;
              const isActive = activeTab === tab.key;
              return (
                <button
                  key={tab.key}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  onClick={() => updateUrlParams({ tab: tab.key })}
                  className={`inline-flex items-center gap-1.5 border-b-2 py-2.5 text-[13px] font-semibold whitespace-nowrap transition-colors ${
                    isActive
                      ? "border-[var(--rl-red)] text-[var(--rl-text-strong)]"
                      : "border-transparent text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                  }`}
                >
                  <Icon size={15} weight={isActive ? "fill" : "bold"} />
                  <span>{tab.label}</span>
                </button>
              );
            })}
          </nav>
          <span className="hidden xl:inline-flex items-center gap-1.5 text-[12px] text-[var(--rl-text-muted)] shrink-0">
            <Broadcast size={14} weight="bold" className="text-[var(--rl-success)]" />
            SSE + WAF + GPS SOC active
          </span>
        </div>

        {activeTab === "map" && (
          <SecurityMapTab
            refreshNonce={refreshNonce}
            hours={mapHours}
            onHoursChange={(nextHours) => updateUrlParams({ hours: nextHours })}
          />
        )}

        {activeTab === "threats" && <ThreatsAndBansTab refreshNonce={refreshNonce} />}

        {activeTab === "policies" && <SecurityPoliciesTab refreshNonce={refreshNonce} />}

        {activeTab === "sessions" && (
          <ActiveSessionsTab
            sessions={sessions}
            statusFilter={statusFilter}
            onStatusFilterChange={setStatusFilter}
            searchQuery={sessionSearch}
            onSearchQueryChange={setSessionSearch}
            onRevokeSession={handleRevokeSession}
            loading={loading}
          />
        )}

        {activeTab === "networks" && <NetworksGeoTab overview={overview} />}

        {activeTab === "audit" && (
          <AuditForensicsTab
            events={events}
            total={eventsTotal}
            category={auditCategory}
            onCategoryChange={(cat) => {
              setAuditCategory(cat);
              setAuditOffset(0);
            }}
            searchQuery={auditSearch}
            onSearchQueryChange={(q) => {
              setAuditSearch(q);
              setAuditOffset(0);
            }}
            offset={auditOffset}
            limit={50}
            onPageChange={setAuditOffset}
            loading={loading}
          />
        )}

        {activeTab === "runtime" && <ContainerRuntimeTab runtime={runtime} />}

        <ConfirmDialog
          open={confirmPanicOpen}
          onOpenChange={setConfirmPanicOpen}
          title="Emergency Session Lockdown"
          message="This will immediately revoke ALL active sessions across the system except your current session, forcing every other user (and any hijacked browser) to sign in again."
          confirmLabel="Revoke All Other Sessions"
          loading={panicLoading}
          onConfirm={handleRevokeAllOthers}
        />
      </section>
    </AppShell>
  );
}

export default function SettingsSecurityPage() {
  return (
    <Suspense
      fallback={
        <AppShell>
          <div className="flex min-h-[300px] items-center justify-center">
            <Spinner />
          </div>
        </AppShell>
      }
    >
      <SettingsSecurityContent />
    </Suspense>
  );
}
