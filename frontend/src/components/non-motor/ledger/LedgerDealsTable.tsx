"use client";

import Link from "next/link";
import type { Route } from "next";
import { ArrowRight, CheckCircle, FilePdf, PencilSimple, Trash, Warning } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { SLOT_META, SLOT_ORDER, WORKFLOW_STAGE_META, type NonMotorSessionListItem } from "../types";

interface LedgerDealsTableProps {
  sessions: NonMotorSessionListItem[];
  loading: boolean;
  hasAny: boolean;
  search: string;
  onRename: (item: NonMotorSessionListItem) => void;
  onDelete: (item: NonMotorSessionListItem) => void;
}

export function LedgerDealsTable({ sessions, loading, hasAny, search, onRename, onDelete }: LedgerDealsTableProps) {
  if (loading) {
    return <div className="grid place-items-center py-16"><Spinner size={26} /></div>;
  }
  if (!hasAny && !search.trim()) {
    return (
      <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-8 text-center space-y-3">
        <h2 className="text-[18px] font-bold text-[var(--rl-text-strong)]">No Non-Motor deals yet</h2>
        <p className="text-[13px] text-[var(--rl-text-muted)] max-w-lg mx-auto">
          Drop an Existing Policy PDF above or click <strong>New Deal</strong> to start tracking a commercial renewal against its baseline Policy No.
        </p>
      </div>
    );
  }
  if (sessions.length === 0) {
    return (
      <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-8 text-center text-[13px] text-[var(--rl-text-muted)]">
        No deals match this filter.
      </div>
    );
  }

  return (
    <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] shadow-card overflow-x-auto">
      <table className="w-full text-left border-collapse text-[12px]">
        <thead>
          <tr className="border-b border-[var(--rl-border)] bg-[var(--rl-bg)]/70 text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
            <th className="py-2.5 px-3.5">Policy No. &amp; Insured</th>
            <th className="py-2.5 px-3">Flexible Period &amp; Expiry</th>
            <th className="py-2.5 px-3">Risk &amp; PIAM</th>
            <th className="py-2.5 px-3">Sum Insured / Total Due</th>
            <th className="py-2.5 px-3">3-Doc Pipeline</th>
            <th className="py-2.5 px-3">Stage &amp; Alerts</th>
            <th className="py-2.5 px-3.5 text-right">Actions</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[var(--rl-border)]/70 tabular-nums">
          {sessions.map((item) => {
            const stMeta = WORKFLOW_STAGE_META[item.workflow_stage || "draft"] || WORKFLOW_STAGE_META.draft;
            const urgVar = item.urgency === "expired" || item.urgency === "urgent_30" ? "danger" : item.urgency === "issue_window_60" || item.urgency === "prepare_90" ? "warning" : "default";
            return (
              <tr key={item.id} className="hover:bg-[var(--rl-bg)]/45 transition-colors align-top">
                <td className="py-3 px-3.5 max-w-[260px]">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      {item.existing_policy_no ? (
                        <Link href={`/non-motor/sessions/${item.id}` as Route} className="rounded border border-[var(--rl-black)]/20 bg-[var(--rl-bg)] px-1.5 py-0.5 font-mono text-[11px] font-bold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]">
                          {item.existing_policy_no}
                        </Link>
                      ) : (
                        <span className="rounded border border-dashed border-[var(--rl-border)] px-1.5 py-0.5 font-mono text-[10.5px] text-[var(--rl-text-muted)]">Pending Policy No.</span>
                      )}
                      {item.policy_class && <Badge variant="default">{item.policy_class}</Badge>}
                    </div>
                    <Link href={`/non-motor/sessions/${item.id}` as Route} className="block font-bold text-[13px] text-[var(--rl-text-strong)] hover:underline truncate">
                      {item.insured_name || item.title}
                    </Link>
                    {item.insurer_name && <div className="text-[11px] text-[var(--rl-text-muted)] truncate">{item.insurer_name}</div>}
                  </div>
                </td>

                <td className="py-3 px-3 whitespace-nowrap">
                  <div className="space-y-1">
                    {item.existing_period_from || item.existing_period_to ? (
                      <div className="font-mono text-[11px] font-semibold text-[var(--rl-text-strong)]">{item.existing_period_from || "?"} → {item.existing_period_to || "?"}</div>
                    ) : <span className="text-[var(--rl-text-muted)]">—</span>}
                    <div className="flex flex-wrap items-center gap-1">
                      {item.existing_duration_label && <span className="rounded bg-[var(--rl-bg)] border border-[var(--rl-border)] px-1.5 py-0.2 font-mono text-[10px]">{item.existing_duration_label}</span>}
                      {item.urgency_label && item.urgency !== "unknown" && <Badge variant={urgVar}>{item.urgency_label}</Badge>}
                    </div>
                  </div>
                </td>

                <td className="py-3 px-3 max-w-[230px]">
                  <div className="space-y-0.5">
                    <div className="text-[11.5px] text-[var(--rl-text-strong)] line-clamp-2">
                      {item.location_no ? <span className="font-mono font-bold mr-1">Loc {item.location_no}</span> : null}
                      {item.risk_location_short || "—"}
                    </div>
                    <div className="text-[11px] text-[var(--rl-text-muted)] truncate">
                      {[item.occupied_as, item.piam_code ? `PIAM ${item.piam_code}` : null].filter(Boolean).join(" · ")}
                    </div>
                  </div>
                </td>

                <td className="py-3 px-3 whitespace-nowrap font-mono text-[11px]">
                  <div className="space-y-0.5">
                    <div className="text-[var(--rl-text-strong)] font-semibold">SI: {item.existing_total_sum_insured || "—"}</div>
                    <div className="text-[var(--rl-text-muted)]">
                      Due: {item.existing_total_due || "—"}
                      {item.renewal_total_due && item.renewal_total_due !== item.existing_total_due ? ` → ${item.renewal_total_due}` : ""}
                    </div>
                  </div>
                </td>

                <td className="py-3 px-3">
                  <div className="flex flex-col gap-1 min-w-[140px]">
                    {SLOT_ORDER.map((slot) => {
                      const d = item.slots[slot];
                      const meta = SLOT_META[slot];
                      return (
                        <div key={slot} className="flex items-center justify-between gap-1.5 text-[10.5px]">
                          <span className="font-semibold text-[var(--rl-text-muted)]">{meta.step} {meta.shortLabel}</span>
                          {d ? (
                            <span className="inline-flex items-center gap-1 font-mono text-[var(--rl-text-strong)]">
                              {d.extraction_status === "ready" ? <CheckCircle size={11} weight="fill" className="text-[var(--rl-success)]" /> : <FilePdf size={11} weight="bold" className="text-[var(--rl-red)]" />}
                              {d.page_count}p
                            </span>
                          ) : <span className="text-[var(--rl-text-muted)]/60">—</span>}
                        </div>
                      );
                    })}
                  </div>
                </td>

                <td className="py-3 px-3 whitespace-nowrap">
                  <div className="flex flex-col items-start gap-1">
                    <Badge variant={stMeta.variant}>{stMeta.label}</Badge>
                    {(item.open_warnings_count || 0) > 0 && (
                      <span className="inline-flex items-center gap-1 rounded bg-[var(--rl-red-light)] px-1.5 py-0.5 text-[10px] font-bold text-[var(--rl-red)]">
                        <Warning size={11} weight="fill" />
                        {item.open_warnings_count} alert{item.open_warnings_count === 1 ? "" : "s"}
                      </span>
                    )}
                    {(item.mismatch_count || 0) > 0 && (
                      <span className="text-[10.5px] font-mono text-amber-800">{item.mismatch_count} field diff{item.mismatch_count === 1 ? "" : "s"}</span>
                    )}
                  </div>
                </td>

                <td className="py-3 px-3.5 text-right whitespace-nowrap">
                  <div className="inline-flex items-center gap-1">
                    <button type="button" title="Rename deal" onClick={() => onRename(item)} className="rounded p-1.5 text-[var(--rl-text-muted)] hover:bg-[var(--rl-bg)] hover:text-[var(--rl-text-strong)] cursor-pointer"><PencilSimple size={14} weight="bold" /></button>
                    <button type="button" title="Move to Non-Motor Trash" onClick={() => onDelete(item)} className="rounded p-1.5 text-[var(--rl-text-muted)] hover:bg-[var(--rl-red-light)] hover:text-[var(--rl-red)] cursor-pointer"><Trash size={14} weight="bold" /></button>
                    <Link href={`/non-motor/sessions/${item.id}` as Route}><Button variant="primary" size="sm" icon={<ArrowRight size={13} weight="bold" />}>Open</Button></Link>
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
