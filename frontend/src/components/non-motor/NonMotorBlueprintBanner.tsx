"use client";

import { useEffect, useState } from "react";
import { Database, ShieldCheck } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { Badge } from "@/components/ui/badge";

type NonMotorHealthResponse = {
  status: string;
  portal: string;
  database_isolated: boolean;
  schema_stage: string;
  storage_bucket: string;
};

export function NonMotorBlueprintBanner() {
  const [health, setHealth] = useState<NonMotorHealthResponse | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    api<NonMotorHealthResponse>("/non-motor/health")
      .then((res) => {
        if (active) setHealth(res);
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] px-3.5 py-2 text-[12px]">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="danger">UI Blueprint Preview</Badge>
        <span className="text-[var(--rl-text)] font-medium">
          Interactive layout &amp; workflow preview using sample accounts. Backend comparison tables will be tailored once real 30+ page PDFs are reviewed.
        </span>
      </div>
      <div className="flex items-center gap-2 text-[11.5px] font-mono">
        {health?.database_isolated ? (
          <span className="inline-flex items-center gap-1.5 text-[var(--rl-success)] font-semibold">
            <Database size={14} weight="bold" />
            Isolated DB Connected ({health.storage_bucket})
          </span>
        ) : failed ? (
          <span className="inline-flex items-center gap-1.5 text-[var(--rl-text-muted)]">
            <ShieldCheck size={14} weight="bold" />
            Isolated Non-Motor Boundary Active
          </span>
        ) : (
          <span className="text-[var(--rl-text-muted)]">Checking isolated DB…</span>
        )}
      </div>
    </div>
  );
}
