"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { AppShell } from "@/components/app-shell";
import { SettingsNav } from "@/components/settings-nav";
import { useNonMotorCopilot } from "@/components/non-motor/copilot/NonMotorCopilotProvider";
import { ClauseRulesCatalogTab } from "@/components/non-motor/settings/ClauseRulesCatalogTab";
import { NonMotorBrainTab } from "@/components/non-motor/settings/NonMotorBrainTab";
import { RenewalThresholdsTab } from "@/components/non-motor/settings/RenewalThresholdsTab";
import type { NonMotorSettingsPayload } from "@/components/non-motor/types";
import { Badge } from "@/components/ui/badge";
import { PageLoading } from "@/components/ui/page-loading";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api";

type NonMotorTabKey = "rules" | "windows" | "brain";

function resolveTab(raw: string | null): NonMotorTabKey {
  if (raw === "windows" || raw === "brain") return raw;
  return "rules";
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
            Dedicated Non-Motor rules in <code>rl_nonmotor</code> alongside unified Shared Platform configuration.
          </p>
        </div>
        {status && (
          <Badge variant={status.ai_ready ? "success" : "danger"}>
            {status.dedicated_non_motor_keys_count > 0
              ? `${status.dedicated_non_motor_keys_count} Dedicated AI Key · ${status.total_rpd_remaining} RPD left`
              : `Shared AI Reserve · ${status.total_rpd_remaining} RPD left`}
          </Badge>
        )}
      </div>

      <SettingsNav />

      {loading ? (
        <PageLoading />
      ) : activeTab === "windows" ? (
        <RenewalThresholdsTab thresholds={data?.settings?.renewal_thresholds} onUpdated={setData} />
      ) : activeTab === "brain" ? (
        <NonMotorBrainTab />
      ) : (
        <ClauseRulesCatalogTab rules={data?.clause_rules || []} onUpdated={setData} />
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
