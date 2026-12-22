"use client";

import Link from "next/link";
import type { Route } from "next";
import { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Wrench } from "@phosphor-icons/react";
import { AppShell } from "@/components/app-shell";
import { SettingsNav } from "@/components/settings-nav";
import { useNonMotorCopilot } from "@/components/non-motor/copilot/NonMotorCopilotProvider";
import { NonMotorBrainTab } from "@/components/non-motor/settings/NonMotorBrainTab";
import { RenewalThresholdsTab } from "@/components/non-motor/settings/RenewalThresholdsTab";
import type { NonMotorSettingsPayload } from "@/components/non-motor/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { PageLoading } from "@/components/ui/page-loading";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api";

type NonMotorTabKey = "windows" | "brain" | "rules_moved";

function resolveTab(raw: string | null): NonMotorTabKey {
  if (raw === "brain") return "brain";
  if (raw === "rules") return "rules_moved";
  return "windows";
}

function NonMotorSettingsInner() {
  const { toast } = useToast();
  const { refreshBrain, status } = useNonMotorCopilot();
  const searchParams = useSearchParams();
  const activeTab = resolveTab(searchParams.get("tab"));
  const [data, setData] = useState<NonMotorSettingsPayload | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setData(await api<NonMotorSettingsPayload>("/non-motor/settings"));
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to load Non-Motor Settings.", "error");
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    void load();
    void refreshBrain();
  }, [load, refreshBrain]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-[28px] font-semibold tracking-tight text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
            Non-Motor Settings
          </h1>
          <p className="mt-1 text-[13.5px] text-[var(--rl-text-muted)]">
            Manage Non-Motor renewal alert windows and AI Copilot knowledge.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link href={"/non-motor/studio" as Route}>
            <Button size="sm" variant="secondary" icon={<Wrench size={13} weight="bold" />}>
              Open Non-Motor Studio
            </Button>
          </Link>
          {status && (
            <Badge variant={status.ai_ready ? "success" : "danger"}>
              {status.dedicated_non_motor_keys_count > 0
                ? `${status.dedicated_non_motor_keys_count} Dedicated AI Key · ${status.total_rpd_remaining} daily AI checks left`
                : `Shared AI Pool · ${status.total_rpd_remaining} daily AI checks left`}
            </Badge>
          )}
        </div>
      </div>

      <SettingsNav />

      {loading ? (
        <PageLoading />
      ) : activeTab === "brain" ? (
        <NonMotorBrainTab />
      ) : activeTab === "rules_moved" ? (
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white p-5 space-y-3 max-w-2xl">
          <h2 className="text-[15px] font-bold text-[var(--rl-text-strong)]">Perils & Clauses moved to Non-Motor Studio</h2>
          <p className="text-[13px] text-[var(--rl-text-muted)]">
            Manage class-separated insurance templates, perils, clauses, and learned insurer hints in Non-Motor Studio.
          </p>
          <Link href={"/non-motor/studio?tab=clauses" as Route}>
            <Button size="sm" variant="primary" icon={<Wrench size={13} weight="bold" />}>
              Go to Per-Class Perils & Clauses
            </Button>
          </Link>
        </div>
      ) : (
        <RenewalThresholdsTab thresholds={data?.settings?.renewal_thresholds} onUpdated={setData} />
      )}
    </div>
  );
}

export default function NonMotorSettingsPage() {
  return (
    <AppShell>
      <Suspense fallback={<PageLoading />}>
        <NonMotorSettingsInner />
      </Suspense>
    </AppShell>
  );
}
