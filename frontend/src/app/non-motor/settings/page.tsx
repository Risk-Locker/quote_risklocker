"use client";

import { useCallback, useEffect, useState } from "react";
import { Brain, Gear, Robot, ShieldCheck } from "@phosphor-icons/react";
import { AppShell } from "@/components/app-shell";
import { useNonMotorCopilot } from "@/components/non-motor/copilot/NonMotorCopilotProvider";
import { ClauseRulesCatalogTab } from "@/components/non-motor/settings/ClauseRulesCatalogTab";
import { NonMotorBrainTab } from "@/components/non-motor/settings/NonMotorBrainTab";
import { PlatformShortcutsTab } from "@/components/non-motor/settings/PlatformShortcutsTab";
import { RenewalThresholdsTab } from "@/components/non-motor/settings/RenewalThresholdsTab";
import type { NonMotorSettingsPayload } from "@/components/non-motor/types";
import { Badge } from "@/components/ui/badge";
import { PageLoading } from "@/components/ui/page-loading";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api";

const TABS = [
  { id: "rules", label: "Chargeable Perils & Clauses", icon: ShieldCheck },
  { id: "thresholds", label: "Renewal Windows", icon: Gear },
  { id: "brain", label: "Non-Motor AI & Brain", icon: Brain },
  { id: "platform", label: "Shared Platform", icon: Robot },
] as const;

function NonMotorSettingsContent() {
  const { toast } = useToast();
  const { refreshBrain, status } = useNonMotorCopilot();
  const [tab, setTab] = useState<(typeof TABS)[number]["id"]>("rules");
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
    <section className="mx-auto max-w-5xl space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-[28px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">Non-Motor Settings</h1>
          <p className="mt-1 text-[13.5px] text-[var(--rl-text-muted)]">
            Dedicated Non-Motor configuration inside <code>rl_nonmotor</code> — separate from Motor Studio &amp; Road Tax rules.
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

      <div className="flex flex-wrap gap-1.5 border-b border-[var(--rl-border)] pb-3">
        {TABS.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            onClick={() => setTab(id)}
            className={`inline-flex items-center gap-1.5 rounded-[var(--rl-radius-sm)] px-3 py-1.5 text-[12.5px] font-semibold cursor-pointer ${
              tab === id ? "bg-[var(--rl-black)] text-white" : "border border-[var(--rl-border)] bg-[var(--rl-surface)] text-[var(--rl-text)]"
            }`}
          >
            <Icon size={14} weight="bold" />
            {label}
          </button>
        ))}
      </div>

      {loading ? <PageLoading /> : tab === "rules" ? <ClauseRulesCatalogTab rules={data?.clause_rules || []} onUpdated={setData} /> : tab === "thresholds" ? <RenewalThresholdsTab thresholds={data?.settings?.renewal_thresholds} onUpdated={setData} /> : tab === "brain" ? <NonMotorBrainTab /> : <PlatformShortcutsTab />}
    </section>
  );
}

export default function NonMotorSettingsPage() {
  return (
    <AppShell>
      <NonMotorSettingsContent />
    </AppShell>
  );
}
