"use client";

import Link from "next/link";
import type { Route } from "next";
import { ArrowRight, ArrowSquareOut, Buildings, CheckCircle, MapPin, PencilSimple, SpinnerGap, Trash, User, Warning } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { SLOT_META, SLOT_ORDER, WORKFLOW_STAGE_META, type NonMotorPicOption, type NonMotorSessionListItem } from "../types";

interface LedgerDealsTableProps {
  sessions: NonMotorSessionListItem[];
  pics: NonMotorPicOption[];
  selectedIds: Set<string>;
  assigningPicId: string | null;
  loading: boolean;
  hasAny: boolean;
  activeFilterCount: number;
  onToggleSelect: (id: string) => void;
  onToggleSelectAll: (visibleIds: string[]) => void;
  onAssignPic: (sessionId: string, picUserId: string | null, picName: string | null) => void;
  onResetFilters: () => void;
  onRename: (item: NonMotorSessionListItem) => void;
  onDelete: (item: NonMotorSessionListItem) => void;
}

function shortInsurerLabel(name?: string | null): string {
  const txt = (name || "").trim();
  if (!txt) return "Pending Insurer";
  return txt.replace(/\s+(Insurance\s+Berhad|General\s+Insurance\s+Berhad|Berhad|Sdn\.?\s*Bhd\.?)$/i, "").trim() || txt;
}

export function LedgerDealsTable({
  sessions, pics, selectedIds, assigningPicId, loading, hasAny, activeFilterCount,
  onToggleSelect, onToggleSelectAll, onAssignPic, onResetFilters, onRename, onDelete,
}: LedgerDealsTableProps) {
  if (loading) {
    return <div className="grid place-items-center py-16"><Spinner size={26} /></div>;
  }
  if (!hasAny && activeFilterCount === 0) {
    return (
      <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-10 text-center space-y-2.5">
        <h2 className="text-[17px] font-bold text-[var(--rl-text-strong)]">No Non-Motor deals yet</h2>
        <p className="text-[13px] text-[var(--rl-text-muted)] max-w-lg mx-auto">
          Drop an Existing Policy PDF above or click <strong>New Deal</strong> to initiate a Policy-No-anchored renewal tracker.
        </p>
      </div>
    );
  }
  if (sessions.length === 0) {
    return (
      <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-8 text-center space-y-2.5">
        <div className="text-[13.5px] font-semibold text-[var(--rl-text-strong)]">No deals match your current timeline or filters</div>
        {activeFilterCount > 0 && (
          <Button type="button" variant="secondary" size="sm" onClick={onResetFilters}>
            Reset {activeFilterCount} Active Filter{activeFilterCount === 1 ? "" : "s"}
          </Button>
        )}
      </div>
    );
  }

  const visibleIds = sessions.map((s) => s.id);
  const allChecked = visibleIds.length > 0 && visibleIds.every((id) => selectedIds.has(id));

  return (
    <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] shadow-card overflow-x-auto">
      <table className="w-full text-left border-collapse text-[12px]">
        <thead>
          <tr className="border-b border-[var(--rl-border)] bg-[var(--rl-bg)]/70 text-[10.5px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
            <th className="py-2.5 pl-3 pr-1 w-8">
              <input
                type="checkbox"
                aria-label="Select all visible deals"
                checked={allChecked}
                onChange={() => onToggleSelectAll(visibleIds)}
                className="h-3.5 w-3.5 accent-[var(--rl-black)] cursor-pointer"
              />
            </th>
            <th className="py-2.5 px-3">Policy No. &amp; Insured Company</th>
            <th className="py-2.5 px-3">Insurer</th>
            <th className="py-2.5 px-3">Expiry &amp; Policy Period</th>
            <th className="py-2.5 px-3">Risk Site &amp; PIAM</th>
            <th className="py-2.5 px-3 text-right">Sum Insured / Total Due</th>
            <th className="py-2.5 px-3">3-Doc Pipeline &amp; Stage</th>
            <th className="py-2.5 px-3.5 text-right">Actions</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[var(--rl-border)]/70 tabular-nums">
          {sessions.map((item) => {
            const stMeta = WORKFLOW_STAGE_META[item.workflow_stage || "draft"] || WORKFLOW_STAGE_META.draft;
            const urgVar = item.urgency === "expired" || item.urgency === "urgent_30" ? "danger" : item.urgency === "issue_window_60" || item.urgency === "prepare_90" ? "warning" : "default";
            const totalDueDiff = item.renewal_total_due && item.existing_total_due && item.renewal_total_due !== item.existing_total_due;

            return (
              <tr key={item.id} className="group hover:bg-[var(--rl-bg)]/55 transition-colors align-top">
                <td className="py-3 pl-3 pr-1 w-8">
                  <input
                    type="checkbox"
                    aria-label={`Select ${item.insured_name || item.title}`}
                    checked={selectedIds.has(item.id)}
                    onChange={() => onToggleSelect(item.id)}
                    className="mt-1 h-3.5 w-3.5 accent-[var(--rl-black)] cursor-pointer"
                  />
                </td>
                <td className="py-3 px-3 max-w-[270px]">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      {item.existing_policy_no ? (
                        <Link href={`/non-motor/sessions/${item.id}` as Route} className="rounded border border-[var(--rl-black)]/25 bg-[var(--rl-bg)] px-1.5 py-0.5 font-mono text-[11px] font-bold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]">
                          {item.existing_policy_no}
                        </Link>
                      ) : (
                        <span className="rounded border border-dashed border-[var(--rl-border)] px-1.5 py-0.5 font-mono text-[10.5px] text-[var(--rl-text-muted)]">Pending Policy No.</span>
                      )}
                      {item.policy_class && <Badge variant="default">{item.policy_class}</Badge>}
                    </div>
                    <Link href={`/non-motor/sessions/${item.id}` as Route} className="block font-bold text-[13px] text-[var(--rl-text-strong)] hover:text-[var(--rl-red)] transition-colors truncate" title={item.insured_name || item.title}>
                      {item.insured_name || item.title}
                    </Link>
                    {item.interested_parties && (
                      <div className="text-[10.5px] text-[var(--rl-text-muted)] truncate" title={item.interested_parties}>
                        Interested: {item.interested_parties}
                      </div>
                    )}
                    {(item.renewal_quote_no || item.renewal_policy_no) && (
                      <div className="font-mono text-[10.5px] text-[var(--rl-text-muted)] truncate">
                        {[item.renewal_quote_no ? `Q: ${item.renewal_quote_no}` : null, item.renewal_policy_no ? `P: ${item.renewal_policy_no}` : null].filter(Boolean).join(" · ")}
                      </div>
                    )}
                    {(item.next_session_id || item.previous_session_id) && (
                      <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                        {item.previous_session_id && (
                          <Link href={`/non-motor/sessions/${item.previous_session_id}` as Route} className="text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] underline">
                            ← Prior Year
                          </Link>
                        )}
                        {item.next_session_id && (
                          <Link href={`/non-motor/sessions/${item.next_session_id}` as Route} className="inline-flex items-center gap-0.5 font-semibold text-emerald-700 hover:underline">
                            Next Cycle <ArrowSquareOut size={10} weight="bold" />
                          </Link>
                        )}
                      </div>
                    )}
                  </div>
                </td>

                <td className="py-3 px-3 whitespace-nowrap">
                  <span
                    title={item.insurer_name || "Pending Insurer"}
                    className={`inline-flex items-center gap-1.5 rounded-[4px] border px-2 py-0.5 text-[11px] font-semibold ${
                      item.insurer_name
                        ? "border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)]"
                        : "border-dashed border-[var(--rl-border)] text-[var(--rl-text-muted)]"
                    }`}
                  >
                    <Buildings size={12} weight="bold" className="text-[var(--rl-text-muted)]" />
                    {shortInsurerLabel(item.insurer_name)}
                  </span>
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

                <td className="py-3 px-3 max-w-[240px]">
                  <div className="space-y-0.5">
                    <div className="flex items-start gap-1 text-[11.5px] text-[var(--rl-text-strong)]" title={item.risk_location_short || undefined}>
                      <MapPin size={12} weight="bold" className="text-[var(--rl-text-muted)] shrink-0 mt-0.5" />
                      <span className="line-clamp-2">
                        {item.location_no ? <span className="font-mono font-bold mr-1">Loc {item.location_no} ·</span> : null}
                        {item.risk_location_short || "—"}
                      </span>
                    </div>
                    {(item.occupied_as || item.piam_code || (item.risk_locations_count ?? 1) > 1) && (
                      <div className="flex flex-wrap items-center gap-1 text-[10.5px] text-[var(--rl-text-muted)] pl-4">
                        {(item.risk_locations_count ?? 1) > 1 && (
                          <span className="rounded bg-[var(--rl-bg)] border border-[var(--rl-border)] px-1.5 py-0.2 font-mono text-[10px] font-bold text-[var(--rl-text-strong)]">
                            {item.risk_locations_count} sites
                          </span>
                        )}
                        <span className="truncate">
                          {[item.occupied_as, item.piam_code ? `PIAM ${item.piam_code}` : null].filter(Boolean).join(" · ")}
                        </span>
                      </div>
                    )}
                  </div>
                </td>

                <td className="py-3 px-3 whitespace-nowrap text-right font-mono text-[11px]">
                  <div className="space-y-0.5">
                    <div className="text-[var(--rl-text-strong)] font-semibold">{item.existing_total_sum_insured || "—"}</div>
                    <div className="text-[var(--rl-text-muted)]">
                      {item.existing_total_due || "—"}
                      {totalDueDiff && <span className="text-[var(--rl-red)] font-bold"> → {item.renewal_total_due}</span>}
                    </div>
                  </div>
                </td>

                <td className="py-3 px-3">
                  <div className="flex flex-col items-start gap-1.5 min-w-[175px]">
                    <div className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-border)] bg-[var(--rl-bg)]/60 p-0.5">
                      {SLOT_ORDER.map((slot) => {
                        const d = item.slots?.[slot];
                        const meta = SLOT_META[slot];
                        const ready = d?.extraction_status === "ready";
                        const busy = d?.extraction_status === "extracting";
                        return (
                          <span
                            key={slot}
                            title={`${meta.label}: ${d ? `${d.original_filename} (${d.extraction_status})` : "Empty"}`}
                            className={`inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                              ready
                                ? "bg-emerald-50 text-emerald-800 border border-emerald-200"
                                : busy
                                  ? "bg-amber-50 text-amber-800 border border-amber-200"
                                  : d
                                    ? "bg-white text-[var(--rl-text-strong)] border border-[var(--rl-border)]"
                                    : "text-[var(--rl-text-muted)]/60"
                            }`}
                          >
                            {ready && <CheckCircle size={10} weight="fill" />}
                            {busy && <SpinnerGap size={10} className="animate-spin" />}
                            {meta.step}
                            {(d?.revision_number ?? 1) > 1 && (
                              <span className="ml-0.5 rounded bg-amber-100 px-1 text-[9px] font-bold text-amber-900">
                                R{d?.revision_number}
                              </span>
                            )}
                          </span>
                        );
                      })}
                    </div>
                    <div className="flex flex-wrap items-center gap-1">
                      <Badge variant={stMeta.variant}>{stMeta.label}</Badge>
                      {(item.open_warnings_count || 0) > 0 && (
                        <span className="inline-flex items-center gap-0.5 rounded bg-[var(--rl-red-light)] px-1.5 py-0.5 text-[10px] font-bold text-[var(--rl-red)]">
                          <Warning size={10} weight="fill" />
                          {item.open_warnings_count}
                        </span>
                      )}
                      {(item.mismatch_count || 0) > 0 && (
                        <span className="rounded bg-amber-50 border border-amber-200 px-1.5 py-0.2 font-mono text-[10px] font-semibold text-amber-800">
                          {item.mismatch_count} issue{item.mismatch_count === 1 ? "" : "s"}
                        </span>
                      )}
                      <label className="inline-flex items-center gap-1 rounded border border-[var(--rl-border)] bg-[var(--rl-bg)]/60 px-1.5 py-0.5 text-[10px] text-[var(--rl-text-strong)]">
                        <User size={10} weight="bold" className="text-[var(--rl-text-muted)]" />
                        <select
                          aria-label={`Assign PIC for ${item.insured_name || item.title}`}
                          disabled={assigningPicId === item.id}
                          value={item.assigned_pic_user_id || ""}
                          onChange={(e) => {
                            const val = e.target.value;
                            const found = pics.find((p) => p.id === val);
                            void onAssignPic(item.id, val || null, found?.name || null);
                          }}
                          className="bg-transparent text-[10.5px] font-medium focus:outline-none cursor-pointer max-w-[110px]"
                        >
                          <option value="">Unassigned</option>
                          {item.assigned_pic_user_id && !pics.some((p) => p.id === item.assigned_pic_user_id) && (
                            <option value={item.assigned_pic_user_id}>{item.assigned_pic_name || "Assigned"}</option>
                          )}
                          {pics.map((p) => (
                            <option key={p.id} value={p.id}>
                              {p.name}
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>
                  </div>
                </td>

                <td className="py-3 px-3.5 text-right whitespace-nowrap">
                  <div className="inline-flex items-center gap-1">
                    <button type="button" title="Rename deal" onClick={() => onRename(item)} className="rounded p-1.5 text-[var(--rl-text-muted)] hover:bg-white hover:text-[var(--rl-text-strong)] cursor-pointer"><PencilSimple size={14} weight="bold" /></button>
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
