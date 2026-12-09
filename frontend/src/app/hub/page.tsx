"use client";

import Link from "next/link";
import type { Route } from "next";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  Buildings,
  Car,
  Gear,
  HardDrives,
  Lock,
  ShieldCheck,
  SignOut,
  Users,
} from "@phosphor-icons/react";
import { api } from "@/lib/api";
import {
  clearAuthCache,
  getAccessiblePortals,
  getPortalRole,
  hasPortalAccess,
  useAuth,
} from "@/lib/auth";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { AdminFollowProvider } from "@/components/realtime/AdminFollowProvider";
import { AdminLiveStaffMenu } from "@/components/realtime/AdminLiveStaffMenu";

type NonMotorHealth = {
  status: string;
  database_isolated: boolean;
  schema_stage: string;
  storage_bucket: string;
};

export default function PortalHubPage() {
  const router = useRouter();
  const { user, loading } = useAuth();
  const [signingOut, setSigningOut] = useState(false);
  const [nmHealth, setNmHealth] = useState<NonMotorHealth | null>(null);

  const canMotor = hasPortalAccess(user, "motor");
  const canNonMotor = hasPortalAccess(user, "non_motor");
  const motorRole = getPortalRole(user, "motor");
  const nonMotorRole = getPortalRole(user, "non_motor");
  const isPlatformAdmin = user?.role === "dev" || user?.role === "admin";
  const accessible = getAccessiblePortals(user);

  useEffect(() => {
    if (!loading && !user) {
      router.replace("/login");
    }
  }, [loading, user, router]);

  useEffect(() => {
    if (loading || !user || typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    const forceChoose = params.get("choose") === "1";
    if (!forceChoose && !isPlatformAdmin && accessible.length === 1) {
      router.replace((accessible[0] === "non_motor" ? "/non-motor" : "/upload/marketing-comparison") as Route);
    }
  }, [loading, user, isPlatformAdmin, accessible, router]);

  useEffect(() => {
    if (!loading && user && canNonMotor) {
      api<NonMotorHealth>("/non-motor/health")
        .then((res) => setNmHealth(res))
        .catch(() => setNmHealth(null));
    }
  }, [loading, user, canNonMotor]);

  async function signOut() {
    setSigningOut(true);
    try {
      await api<void>("/auth/logout", { method: "POST" });
    } catch {
      // Ignore expired session errors
    } finally {
      setSigningOut(false);
      clearAuthCache();
      router.replace("/login");
    }
  }

  if (loading || !user) {
    return (
      <main className="grid min-h-screen place-items-center bg-[var(--rl-bg)]">
        <p className="text-sm text-[var(--rl-text-muted)]">Loading workspace access…</p>
      </main>
    );
  }

  return (
    <AdminFollowProvider>
      <div className="min-h-screen bg-[var(--rl-bg)]">
        <header className="w-full border-b border-[var(--rl-border)] bg-[var(--rl-surface)]">
          <div className="mx-auto flex h-[56px] max-w-6xl items-center justify-between px-4 sm:px-6">
            <div className="flex items-center gap-3">
              <img src="/assets/brand/logo-black.png" alt="RiskLocker" className="h-6 w-auto" />
              <span className="hidden sm:inline-block h-4 w-[1px] bg-[var(--rl-border)]" />
              <span className="hidden sm:inline-block text-[12px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                Workspace Hub
              </span>
            </div>

            <div className="flex items-center gap-2.5">
              <AdminLiveStaffMenu />
              <span className="hidden sm:inline text-[13px] font-medium text-[var(--rl-text-strong)]">
                {user.name || user.email}
              </span>
              <Button
                variant="ghost"
                size="sm"
                loading={signingOut}
                icon={<SignOut size={16} weight="bold" />}
                onClick={signOut}
              >
                <span className="hidden sm:inline">Sign out</span>
              </Button>
            </div>
          </div>
        </header>

        <main className="mx-auto max-w-6xl px-4 py-8 sm:px-6 sm:py-10 space-y-8">
          <div className="space-y-1.5">
            <h1 className="text-[28px] font-bold tracking-tight text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
              Welcome, {user.name || user.email.split("@")[0]}
            </h1>
            <p className="text-[14px] text-[var(--rl-text-muted)]">
              Select an authorized workspace portal below. All portals share unified authentication, live monitoring, and security controls while keeping operational databases strictly isolated.
            </p>
          </div>

          {accessible.length === 0 ? (
            <Card className="p-8 text-center max-w-lg mx-auto space-y-3">
              <Lock size={32} weight="bold" className="mx-auto text-[var(--rl-red)]" />
              <h2 className="text-[18px] font-bold text-[var(--rl-text-strong)]">No Portal Access Assigned</h2>
              <p className="text-[13.5px] text-[var(--rl-text-muted)]">
                Your account is authenticated, but Motor and Non-Motor portals are currently hidden for your profile. Contact an administrator to enable portal access.
              </p>
              <div className="pt-2">
                <Button variant="secondary" size="sm" onClick={signOut}>
                  Sign out
                </Button>
              </div>
            </Card>
          ) : (
            <div className="grid gap-5 md:grid-cols-2">
              {canMotor && (
                <Card className="overflow-hidden border border-[var(--rl-border)] flex flex-col justify-between hover:shadow-[var(--rl-shadow-lift)] transition-shadow">
                  <div>
                    <div className="h-1.5 w-full bg-[var(--rl-black)]" />
                    <div className="p-6 space-y-4">
                      <div className="flex items-start justify-between gap-3">
                        <div className="flex items-center gap-3">
                          <div className="grid size-11 place-items-center rounded-[var(--rl-radius)] bg-[var(--rl-black)] text-white">
                            <Car size={22} weight="bold" />
                          </div>
                          <div>
                            <h2 className="text-[18px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
                              Motor Portal
                            </h2>
                            <p className="text-[12.5px] text-[var(--rl-text-muted)]">
                              Motor quotations, marketing comparison, renewal ledger &amp; Design 2 PDFs
                            </p>
                          </div>
                        </div>
                        <Badge variant="default" className="uppercase">
                          {motorRole}
                        </Badge>
                      </div>

                      <div className="grid grid-cols-2 gap-2.5 text-[12.5px]">
                        <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-3 py-2">
                          <div className="text-[10px] font-bold uppercase text-[var(--rl-text-muted)]">Database</div>
                          <div className="font-mono font-semibold text-[var(--rl-text-strong)]">Primary Motor DB</div>
                        </div>
                        <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-3 py-2">
                          <div className="text-[10px] font-bold uppercase text-[var(--rl-text-muted)]">Status</div>
                          <div className="font-semibold text-[var(--rl-success)]">Production Active</div>
                        </div>
                      </div>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--rl-border)] bg-[var(--rl-bg)] px-6 py-3.5">
                    <Link
                      href={"/ledger" as Route}
                      className="text-[13px] font-semibold text-[var(--rl-text-strong)] hover:underline"
                    >
                      Open Motor Ledger
                    </Link>
                    <Link href={"/upload/marketing-comparison" as Route}>
                      <Button variant="primary" size="sm" icon={<ArrowRight size={15} weight="bold" />}>
                        Enter Motor Portal
                      </Button>
                    </Link>
                  </div>
                </Card>
              )}

              {canNonMotor && (
                <Card className="overflow-hidden border border-[var(--rl-border)] flex flex-col justify-between hover:shadow-[var(--rl-shadow-lift)] transition-shadow">
                  <div>
                    <div className="h-1.5 w-full bg-[var(--rl-red)]" />
                    <div className="p-6 space-y-4">
                      <div className="flex items-start justify-between gap-3">
                        <div className="flex items-center gap-3">
                          <div className="grid size-11 place-items-center rounded-[var(--rl-radius)] bg-[var(--rl-red)] text-white">
                            <Buildings size={22} weight="bold" />
                          </div>
                          <div>
                            <h2 className="text-[18px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
                              Non-Motor Portal
                            </h2>
                            <p className="text-[12.5px] text-[var(--rl-text-muted)]">
                              Multi-year policy ledgers, 30+ page schedule analysis &amp; side-by-side comparison
                            </p>
                          </div>
                        </div>
                        <Badge variant="danger" className="uppercase">
                          {nonMotorRole}
                        </Badge>
                      </div>

                      <div className="grid grid-cols-2 gap-2.5 text-[12.5px]">
                        <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-3 py-2">
                          <div className="text-[10px] font-bold uppercase text-[var(--rl-text-muted)]">Database</div>
                          <div className="font-mono font-semibold text-[var(--rl-text-strong)]">
                            {nmHealth?.database_isolated ? "rl_nonmotor (Isolated)" : "rl_nonmotor"}
                          </div>
                        </div>
                        <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-3 py-2">
                          <div className="text-[10px] font-bold uppercase text-[var(--rl-text-muted)]">Stage</div>
                          <div className="font-semibold text-[var(--rl-text-strong)]">
                            {nmHealth ? "UI Blueprint · DB Connected" : "UI Blueprint"}
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--rl-border)] bg-[var(--rl-bg)] px-6 py-3.5">
                    <Link
                      href={"/non-motor/compare" as Route}
                      className="text-[13px] font-semibold text-[var(--rl-text-strong)] hover:underline"
                    >
                      Open Comparison Workbench
                    </Link>
                    <Link href={"/non-motor" as Route}>
                      <Button variant="danger" size="sm" icon={<ArrowRight size={15} weight="bold" />}>
                        Enter Non-Motor Portal
                      </Button>
                    </Link>
                  </div>
                </Card>
              )}
            </div>
          )}

          {isPlatformAdmin && (
            <div className="space-y-3 pt-2">
              <h2 className="text-[12px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                Shared Security &amp; Platform Administration
              </h2>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <Link href={"/settings/security" as Route}>
                  <Card className="p-4 flex items-center gap-3 hover:border-[var(--rl-black)] transition-colors cursor-pointer">
                    <ShieldCheck size={20} weight="bold" className="text-[var(--rl-red)] shrink-0" />
                    <div>
                      <div className="text-[13.5px] font-bold text-[var(--rl-text-strong)]">Security &amp; Live SOC</div>
                      <div className="text-[12px] text-[var(--rl-text-muted)]">Threats, bans, geo &amp; auth policy</div>
                    </div>
                  </Card>
                </Link>
                <Link href={"/settings/users" as Route}>
                  <Card className="p-4 flex items-center gap-3 hover:border-[var(--rl-black)] transition-colors cursor-pointer">
                    <Users size={20} weight="bold" className="text-[var(--rl-text-strong)] shrink-0" />
                    <div>
                      <div className="text-[13.5px] font-bold text-[var(--rl-text-strong)]">Users &amp; Portal Access</div>
                      <div className="text-[12px] text-[var(--rl-text-muted)]">Motor / Non-Motor permissions</div>
                    </div>
                  </Card>
                </Link>
                <Link href={"/settings/backups" as Route}>
                  <Card className="p-4 flex items-center gap-3 hover:border-[var(--rl-black)] transition-colors cursor-pointer">
                    <HardDrives size={20} weight="bold" className="text-[var(--rl-text-strong)] shrink-0" />
                    <div>
                      <div className="text-[13.5px] font-bold text-[var(--rl-text-strong)]">Backups &amp; Staging</div>
                      <div className="text-[12px] text-[var(--rl-text-muted)]">OneDrive sync &amp; restore drills</div>
                    </div>
                  </Card>
                </Link>
                <Link href={"/settings/system-checks" as Route}>
                  <Card className="p-4 flex items-center gap-3 hover:border-[var(--rl-black)] transition-colors cursor-pointer">
                    <Gear size={20} weight="bold" className="text-[var(--rl-text-strong)] shrink-0" />
                    <div>
                      <div className="text-[13.5px] font-bold text-[var(--rl-text-strong)]">System Checks</div>
                      <div className="text-[12px] text-[var(--rl-text-muted)]">Dual-DB &amp; service health</div>
                    </div>
                  </Card>
                </Link>
              </div>
            </div>
          )}
        </main>
      </div>
    </AdminFollowProvider>
  );
}
