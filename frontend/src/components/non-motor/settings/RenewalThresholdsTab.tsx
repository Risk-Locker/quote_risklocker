"use client";

import { useEffect, useState } from "react";
import { Check } from "@phosphor-icons/react";
import type { NonMotorSettingsPayload } from "@/components/non-motor/types";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api";

interface Props {
  thresholds?: {
    prepare_days?: number;
    issue_window_days?: number;
    urgent_days?: number;
  };
  onUpdated: (payload: NonMotorSettingsPayload) => void;
}

export function RenewalThresholdsTab({ thresholds, onUpdated }: Props) {
  const { toast } = useToast();
  const [prepDays, setPrepDays] = useState(String(thresholds?.prepare_days ?? 90));
  const [issueDays, setIssueDays] = useState(String(thresholds?.issue_window_days ?? 60));
  const [urgentDays, setUrgentDays] = useState(String(thresholds?.urgent_days ?? 30));
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!thresholds) return;
    setPrepDays(String(thresholds.prepare_days ?? 90));
    setIssueDays(String(thresholds.issue_window_days ?? 60));
    setUrgentDays(String(thresholds.urgent_days ?? 30));
  }, [thresholds]);

  async function handleSave() {
    setSaving(true);
    try {
      const updated = await api<NonMotorSettingsPayload>("/non-motor/settings", {
        method: "PUT",
        body: JSON.stringify({
          key: "renewal_thresholds",
          value: {
            prepare_days: Math.max(1, Number(prepDays) || 90),
            issue_window_days: Math.max(1, Number(issueDays) || 60),
            urgent_days: Math.max(1, Number(urgentDays) || 30),
          },
        }),
      });
      onUpdated(updated);
      toast("Renewal window thresholds saved.", "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to save thresholds.", "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card className="p-5 space-y-4 max-w-xl">
      <div>
        <h2 className="text-[15px] font-bold text-[var(--rl-text-strong)]">Non-Motor Renewal Reminder Windows</h2>
        <p className="text-[12px] text-[var(--rl-text-muted)] mt-0.5">
          Controls when policies appear under Prepare, Due Soon, and Urgent on the Renewal Ledger. Works for any policy length (days, weeks, months, or yearly).
        </p>
      </div>
      <div className="grid grid-cols-3 gap-3">
        <div className="space-y-1">
          <label className="text-[11.5px] font-semibold">Prepare Early (days)</label>
          <Input type="number" value={prepDays} onChange={(e) => setPrepDays(e.target.value)} />
        </div>
        <div className="space-y-1">
          <label className="text-[11.5px] font-semibold">Renewal Window (days)</label>
          <Input type="number" value={issueDays} onChange={(e) => setIssueDays(e.target.value)} />
        </div>
        <div className="space-y-1">
          <label className="text-[11.5px] font-semibold">Urgent Reminder (days)</label>
          <Input type="number" value={urgentDays} onChange={(e) => setUrgentDays(e.target.value)} />
        </div>
      </div>
      <Button size="sm" variant="primary" loading={saving} icon={<Check size={13} weight="bold" />} onClick={() => void handleSave()}>
        Save Reminder Windows
      </Button>
    </Card>
  );
}
