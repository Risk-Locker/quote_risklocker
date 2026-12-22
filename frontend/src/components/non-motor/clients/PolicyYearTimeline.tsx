"use client";

import Link from "next/link";
import type { Route } from "next";
import { ArrowRight, CheckCircle, Lock } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { NonMotorPolicyProgram } from "./types";

interface PolicyYearTimelineProps {
  program: NonMotorPolicyProgram;
}

export function PolicyYearTimeline({ program }: PolicyYearTimelineProps) {
  return (
    <div className="rounded-[var(--rl-radius-sm)] border border-[#d8dae0] bg-white overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#e2e4ea] bg-[#f8f9fb] px-3.5 py-2.5">
        <div className="min-w-0">
          <div className="text-[13.5px] font-bold text-[#111318] break-words">{program.program_name}</div>
          <div className="text-[11px] text-[#64748b] flex flex-wrap items-center gap-2">
            {program.insurer_name && <span>{program.insurer_name}</span>}
            {program.master_policy_no_norm && (
              <span className="font-mono text-[#475569]">Master No. {program.master_policy_no_norm}</span>
            )}
            {program.risk_location_short && <span>{program.risk_location_short}</span>}
          </div>
        </div>
        <span className="rounded-[4px] border border-[#d8dae0] bg-white px-2 py-0.5 font-mono text-[10.5px] font-semibold text-[#475569]">
          {program.cycles.length} year{program.cycles.length === 1 ? "" : "s"}
        </span>
      </div>

      {program.cycles.length === 0 ? (
        <div className="px-3.5 py-4 text-[12px] text-[#64748b]">No policy years linked yet.</div>
      ) : (
        <div className="divide-y divide-[#e2e4ea]">
          {program.cycles.map((cycle) => {
            const archived = cycle.is_historical_archive;
            const verified = cycle.workflow_stage === "verified_complete";
            const badgeVar = archived
              ? "default"
              : verified
                ? "success"
                : cycle.urgency === "expired" || cycle.urgency === "urgent_30"
                  ? "danger"
                  : cycle.urgency === "issue_window_60" || cycle.urgency === "prepare_90"
                    ? "warning"
                    : "default";

            return (
              <div
                key={cycle.id}
                className="flex flex-wrap items-center justify-between gap-3 px-3.5 py-2.5 hover:bg-[#f8f9fb]"
              >
                <div className="flex items-start gap-3 min-w-0 flex-1">
                  <div className="w-12 shrink-0 rounded-[4px] border border-[#d8dae0] bg-[#f4f5f7] py-1 text-center font-mono text-[12px] font-bold text-[#111318]">
                    {cycle.cycle_year || "—"}
                  </div>
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-mono text-[11.5px] font-bold text-[#111318]">
                        {cycle.policy_no || "Pending Policy No."}
                      </span>
                      <Badge variant={badgeVar}>
                        {archived ? "Archived" : verified ? "Verified" : cycle.urgency_label || "Active"}
                      </Badge>
                      {verified && !archived && (
                        <CheckCircle size={13} weight="fill" className="text-emerald-600" />
                      )}
                      {cycle.final_locked && (
                        <span className="inline-flex items-center gap-0.5 text-[10.5px] font-semibold text-[#475569]">
                          <Lock size={11} weight="bold" /> Locked
                        </span>
                      )}
                    </div>
                    <div className="font-mono text-[11px] text-[#64748b]">
                      {cycle.period_from || "?"} → {cycle.period_to || "?"}
                      {cycle.insurer_name ? ` · ${cycle.insurer_name}` : ""}
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-4 shrink-0">
                  <div className="text-right font-mono text-[11px]">
                    <div className="font-semibold text-[#111318]">{cycle.sum_insured || "—"}</div>
                    <div className="text-[#64748b]">{cycle.total_due || "—"}</div>
                  </div>
                  <Link href={`/non-motor/sessions/${cycle.id}` as Route}>
                    <Button type="button" size="sm" variant="secondary" icon={<ArrowRight size={12} weight="bold" />}>
                      Open
                    </Button>
                  </Link>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
