"use client";

import Link from "next/link";
import type { Route } from "next";
import { ArrowRight, ArrowSquareOut, Buildings, CheckCircle, FileText, MapPin, PencilSimple, SpinnerGap, Trash, Warning } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { SLOT_META, SLOT_ORDER, WORKFLOW_STAGE_META, type NonMotorPicOption, type NonMotorSessionListItem } from "../types";

interface LedgerDealsTableProps {
  sessions: NonMotorSessionListItem[];
  pics?: NonMotorPicOption[];
  selectedIds: Set<string>;
  assigningPicId?: string | null;
  loading: boolean;
  hasAny: boolean;
  activeFilterCount: number;
  onToggleSelect: (id: string) => void;
  onToggleSelectAll: (visibleIds: string[]) => void;
  onAssignPic?: (sessionId: string, picUserId: string | null, picName: string | null) => void;
  onResetFilters: () => void;
  onRename: (item: NonMotorSessionListItem) => void;
  onDelete: (item: NonMotorSessionListItem) => void;
}

function shortInsurerLabel(name?: string | null): string {
  const txt = (name || "").trim();
  if (!txt) return "Pending";
  return txt.replace(/\s+(Insurance\s+Berhad|General\s+Insurance\s+Berhad|Berhad|Sdn\.?\s*Bhd\.?)$/i, "").trim() || txt;
}

export function LedgerDealsTable({
  sessions, pics = [], selectedIds, assigningPicId = null, loading, hasAny, activeFilterCount,
  onToggleSelect, onToggleSelectAll, onAssignPic, onResetFilters, onRename, onDelete,
}: LedgerDealsTableProps) {
  if (loading) {
    return <div className="grid place-items-center py-16"><Spinner size={26} /></div>;
  }
  if (!hasAny && activeFilterCount === 0) {
    return (
      <div className="rounded-[var(--rl-radius)] border border-[#d8dae0] bg-white p-10 text-center space-y-2.5">
        <h2 className="text-[17px] font-bold text-[#111318]">No Non-Motor deals yet</h2>
        <p className="text-[13px] text-[#64748b] max-w-lg mx-auto">
          Click <strong>New Policy Deal</strong> above to create a policy, drop its PDFs, and run AI checks.
        </p>
      </div>
    );
  }
  if (sessions.length === 0) {
    return (
      <div className="rounded-[var(--rl-radius)] border border-[#d8dae0] bg-white p-8 text-center space-y-2.5">
        <div className="text-[13.5px] font-semibold text-[#111318]">No deals match your current timeline or filters</div>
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
    <div className="rounded-[var(--rl-radius)] border border-[#d8dae0] bg-white max-h-[calc(100dvh-260px)] min-h-[360px] overflow-auto overscroll-contain scroll-pt-10">
      <table className="w-full text-left border-collapse text-[11.5px] tabular-nums">
        <thead>
          <tr className="text-[10px] font-bold uppercase tracking-wider text-[#475569]">
            <th className="sticky top-0 z-10 bg-[#f2f3f6] shadow-[inset_0_-1px_0_#d8dae0] py-2 px-1 border-r border-[#dcdce2] w-6 text-center">
              <input
                type="checkbox"
                aria-label="Select all visible deals"
                checked={allChecked}
                onChange={() => onToggleSelectAll(visibleIds)}
                className="h-3.5 w-3.5 accent-[#111318] cursor-pointer"
              />
            </th>
            <th className="sticky top-0 z-10 bg-[#f2f3f6] shadow-[inset_0_-1px_0_#d8dae0] py-2 px-1 border-r border-[#dcdce2]">Policy No. &amp; Cycle</th>
            <th className="sticky top-0 z-10 bg-[#f2f3f6] shadow-[inset_0_-1px_0_#d8dae0] py-2 px-1 border-r border-[#dcdce2]">Insured</th>
            <th className="sticky top-0 z-10 bg-[#f2f3f6] shadow-[inset_0_-1px_0_#d8dae0] py-2 px-1 border-r border-[#dcdce2]">Insurer</th>
            <th className="sticky top-0 z-10 bg-[#f2f3f6] shadow-[inset_0_-1px_0_#d8dae0] py-2 px-1 border-r border-[#dcdce2]">Period &amp; Expiry</th>
            <th className="sticky top-0 z-10 bg-[#f2f3f6] shadow-[inset_0_-1px_0_#d8dae0] py-2 px-1 border-r border-[#dcdce2]">Situation of Risk</th>
            <th className="sticky top-0 z-10 bg-[#f2f3f6] shadow-[inset_0_-1px_0_#d8dae0] py-2 px-1 border-r border-[#dcdce2] text-right">Sum / Due</th>
            <th className="sticky top-0 z-10 bg-[#f2f3f6] shadow-[inset_0_-1px_0_#d8dae0] py-2 px-1 border-r border-[#dcdce2]">Docs &amp; Stage</th>
            <th className="sticky top-0 right-0 z-20 bg-[#f2f3f6] shadow-[inset_0_-1px_0_#d8dae0,-4px_0_8px_-4px_rgba(0,0,0,0.06)] py-2 px-1 text-right">Actions</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[#e2e4ea]">
          {sessions.map((item) => {
            const stMeta = WORKFLOW_STAGE_META[item.workflow_stage || "draft"] || WORKFLOW_STAGE_META.draft;
            const urgVar = item.urgency === "expired" || item.urgency === "urgent_30" ? "danger" : item.urgency === "issue_window_60" || item.urgency === "prepare_90" ? "warning" : "default";
            const totalDueDiff = item.renewal_total_due && item.existing_total_due && item.renewal_total_due !== item.existing_total_due;

            return (
              <tr key={item.id} className="group hover:bg-[#f8f9fb] transition-colors align-top">
                <td className="py-2 px-1 border-r border-[#e5e7eb] text-center">
                  <input
                    type="checkbox"
                    aria-label={`Select ${item.insured_name || item.title}`}
                    checked={selectedIds.has(item.id)}
                    onChange={() => onToggleSelect(item.id)}
                    className="mt-1 h-3.5 w-3.5 accent-[#111318] cursor-pointer"
                  />
                </td>

                <td className="py-2 px-1 border-r border-[#e5e7eb] space-y-1 max-w-[126px]">
                  <div className="flex flex-wrap items-center gap-1">
                    {item.existing_policy_no ? (
                      <Link
                        href={`/non-motor/sessions/${item.id}` as Route}
                        className="inline-flex items-center gap-1 max-w-[112px] rounded-[4px] border border-[#111318]/30 bg-[#f4f5f7] px-1.5 py-0.5 font-mono text-[10.5px] font-bold text-[#111318] hover:border-[#111318]"
                        title={item.existing_policy_no}
                      >
                        <FileText size={10} weight="bold" className="text-[#475569] shrink-0" />
                        <span className="truncate">{item.existing_policy_no}</span>
                      </Link>
                    ) : (
                      <span className="rounded-[4px] border border-dashed border-[#cbd5e1] px-1.5 py-0.5 font-mono text-[10.5px] text-[#64748b] whitespace-nowrap">
                        Pending Policy No.
                      </span>
                    )}
                    {item.policy_class && <Badge variant="default">{item.policy_class}</Badge>}
                  </div>

                  {(item.renewal_quote_no || item.renewal_policy_no) && (
                    <div className="font-mono text-[10.5px] text-[#475569] space-y-0.5 break-words">
                      {item.renewal_quote_no && <div>Quote: {item.renewal_quote_no}</div>}
                      {item.renewal_policy_no && <div className="font-semibold text-[#111318]">New Pol: {item.renewal_policy_no}</div>}
                    </div>
                  )}

                  {(item.previous_session_id || item.next_session_id) && (
                    <div className="flex flex-wrap items-center gap-2 text-[10.5px]">
                      {item.previous_session_id && (
                        <Link href={`/non-motor/sessions/${item.previous_session_id}` as Route} className="text-[#64748b] hover:text-[#111318] underline">
                          ← Prior Year
                        </Link>
                      )}
                      {item.next_session_id && (
                        <Link href={`/non-motor/sessions/${item.next_session_id}` as Route} className="inline-flex items-center gap-0.5 font-semibold text-emerald-700 hover:underline">
                          Next Year <ArrowSquareOut size={10} weight="bold" />
                        </Link>
                      )}
                    </div>
                  )}
                </td>

                <td className="py-2 px-1 border-r border-[#e5e7eb] space-y-1 min-w-0 max-w-[108px]">
                  <Link
                    href={`/non-motor/sessions/${item.id}` as Route}
                    className="block font-bold text-[11.5px] text-[#111318] hover:underline line-clamp-2 break-words"
                    title={item.insured_name || item.title}
                  >
                    {item.insured_name || item.title}
                  </Link>
                  {item.interested_parties && (
                    <div className="text-[11px] text-[#64748b] line-clamp-2 break-words" title={item.interested_parties}>
                      Interested: {item.interested_parties}
                    </div>
                  )}
                  {item.client_id && (
                    <Link
                      href={`/non-motor/clients?client=${encodeURIComponent(item.client_id)}` as Route}
                      className="inline-block text-[10.5px] font-semibold text-[#64748b] hover:text-[#111318] underline"
                    >
                      View Client History
                    </Link>
                  )}
                </td>

                <td className="py-2 px-1 border-r border-[#e5e7eb]">
                  <span
                    title={item.insurer_name || "Pending Insurer"}
                    className="inline-flex items-center gap-1 max-w-[76px] rounded-[4px] border border-[#d8dae0] bg-[#f8f9fb] px-1 py-0.5 text-[10px] font-semibold text-[#111318]"
                  >
                    <Buildings size={11} weight="bold" className="text-[#64748b] shrink-0" />
                    <span className="truncate">{shortInsurerLabel(item.insurer_name)}</span>
                  </span>
                </td>

                <td className="py-2 px-1 border-r border-[#e5e7eb] space-y-1 max-w-[88px]">
                  {item.existing_period_from || item.existing_period_to ? (
                    <div className="font-mono text-[10.5px] font-semibold text-[#111318] leading-tight">
                      <div className="whitespace-nowrap">{item.existing_period_from || "?"}</div>
                      <div className="whitespace-nowrap">→ {item.existing_period_to || "?"}</div>
                    </div>
                  ) : (
                    <span className="text-[#64748b]">—</span>
                  )}
                  <div className="flex flex-wrap items-center gap-1">
                    {item.existing_duration_label && (
                      <span className="rounded bg-[#f4f5f7] border border-[#d8dae0] px-1.5 py-0.2 font-mono text-[10px] text-[#475569]">
                        {item.existing_duration_label}
                      </span>
                    )}
                    {item.is_historical_archive || item.urgency === "archived" ? (
                      <span className="rounded-[4px] border border-[#d8dae0] bg-[#f4f5f7] px-1.5 py-0.5 text-[10px] font-semibold text-[#64748b]">
                        {item.cycle_year ? `Archived · ${item.cycle_year}` : "Archived"}
                      </span>
                    ) : (
                      item.urgency_label && item.urgency !== "unknown" && <Badge variant={urgVar}>{item.urgency_label}</Badge>
                    )}
                  </div>
                </td>

                <td className="py-2 px-1 border-r border-[#e5e7eb] space-y-1 min-w-0 max-w-[104px]">
                  <div className="flex items-start gap-1 text-[11px] text-[#111318]" title={item.risk_location_short || undefined}>
                    <MapPin size={12} weight="bold" className="text-[#64748b] shrink-0 mt-0.5" />
                    <span className="line-clamp-2 break-words">
                      {item.location_no ? <span className="font-mono font-bold mr-1">Loc {item.location_no} ·</span> : null}
                      {item.risk_location_short || "—"}
                    </span>
                  </div>
                  {(item.occupied_as || item.piam_code || (item.risk_locations_count ?? 1) > 1) && (
                    <div className="flex flex-wrap items-center gap-1 text-[10.5px] text-[#64748b] pl-4">
                      {(item.risk_locations_count ?? 1) > 1 && (
                        <span className="rounded bg-[#f4f5f7] border border-[#d8dae0] px-1.5 py-0.2 font-mono text-[10px] font-bold text-[#111318]">
                          {item.risk_locations_count} sites
                        </span>
                      )}
                      <span className="break-words">{[item.occupied_as, item.piam_code ? `PIAM ${item.piam_code}` : null].filter(Boolean).join(" · ")}</span>
                    </div>
                  )}
                </td>

                <td className="py-2 px-1 border-r border-[#e5e7eb] text-right font-mono text-[10px] space-y-0.5">
                  <div className="text-[#111318] font-semibold whitespace-nowrap">{item.existing_total_sum_insured || "—"}</div>
                  <div className="text-[#64748b] whitespace-nowrap">{item.existing_total_due || "—"}</div>
                  {totalDueDiff && <div className="text-[#111318] font-bold whitespace-nowrap">→ {item.renewal_total_due}</div>}
                </td>

                <td className="py-2 px-1 border-r border-[#e5e7eb] max-w-[116px]">
                  <div className="flex flex-col items-start gap-1.5">
                    <Link
                      href={`/non-motor/sessions/${item.id}` as Route}
                      className="inline-flex items-center gap-1 rounded-[4px] border border-[#d8dae0] bg-[#f4f5f7] p-0.5 hover:border-[#111318]"
                      title="Open policy workspace"
                    >
                      {SLOT_ORDER.map((slot) => {
                        const d = item.slots?.[slot];
                        const meta = SLOT_META[slot];
                        const st = d?.extraction_status;
                        const ready = st === "ready";
                        const busy = st === "extracting";
                        const failed = st === "failed";
                        const waiting = st === "uploaded";
                        const tip = `${meta.label}: ${
                          !d
                            ? "Empty"
                            : failed
                              ? `${d.original_filename} (Failed — click to retry)`
                              : waiting
                                ? `${d.original_filename} (Uploaded — click to read)`
                                : `${d.original_filename} (${st})`
                        }`;
                        return (
                          <span
                            key={slot}
                            title={tip}
                            className={`inline-flex items-center gap-0.5 rounded px-1 py-0.5 text-[9.5px] font-semibold ${
                              ready
                                ? "bg-white text-[#111318] border border-[#cbd5e1]"
                                : failed
                                  ? "bg-[#fef2f2] text-[#ed1c24] border border-[#ed1c24]/50"
                                  : busy
                                    ? "bg-[#f8f9fa] text-[#111318] border border-[#d8dae0]"
                                    : waiting
                                      ? "bg-[#fffbeb] text-[#92400e] border border-[#fde68a]"
                                      : "text-[#94a3b8]"
                            }`}
                          >
                            {ready && <CheckCircle size={10} weight="fill" className="text-[var(--rl-success)]" />}
                            {busy && <SpinnerGap size={10} className="animate-spin text-[#ed1c24]" />}
                            {failed && <Warning size={10} weight="fill" className="text-[#ed1c24]" />}
                            {waiting && <span className="h-1.5 w-1.5 rounded-full bg-[#d97706]" />}
                            {meta.step}
                            {(d?.revision_number ?? 1) > 1 && (
                              <span className="ml-0.5 rounded-[3px] bg-[#111318] px-1 text-[9px] font-bold text-white">R{d?.revision_number}</span>
                            )}
                          </span>
                        );
                      })}
                    </Link>
                    <div className="flex flex-wrap items-center gap-1">
                      <Badge variant={stMeta.variant}>{stMeta.label}</Badge>
                      {(item.open_warnings_count || 0) > 0 && (
                        <span className="inline-flex items-center gap-0.5 rounded-[4px] bg-white border border-[var(--rl-red)]/50 px-1.5 py-0.5 text-[10px] font-bold text-[#ed1c24]">
                          <Warning size={10} weight="fill" />
                          {item.open_warnings_count}
                        </span>
                      )}
                      {(item.mismatch_count || 0) > 0 && (
                        <span className="rounded-[4px] bg-white border border-[#d8dae0] px-1.5 py-0.2 font-mono text-[10px] font-semibold text-[#111318]">
                          {item.mismatch_count} diff{item.mismatch_count === 1 ? "" : "s"}
                        </span>
                      )}
                    </div>
                    {onAssignPic && pics.length > 0 && (
                      <select
                        aria-label={`Assign PIC for ${item.insured_name || item.title}`}
                        disabled={assigningPicId === item.id}
                        value={item.assigned_pic_user_id || ""}
                        onChange={(e) => {
                          const val = e.target.value;
                          const matched = pics.find((p) => p.id === val);
                          onAssignPic(item.id, val || null, matched ? matched.name : null);
                        }}
                        className="h-6 max-w-[96px] rounded-[4px] border border-[#d8dae0] bg-[#f8f9fb] px-1 text-[10px] font-medium text-[#111318] cursor-pointer disabled:opacity-50"
                      >
                        <option value="">PIC…</option>
                        {pics.map((p) => (
                          <option key={p.id} value={p.id}>{p.name}</option>
                        ))}
                      </select>
                    )}
                  </div>
                </td>

                <td className="sticky right-0 z-10 bg-white group-hover:bg-[#f8f9fb] shadow-[-4px_0_8px_-4px_rgba(0,0,0,0.06)] py-2 px-1 text-right whitespace-nowrap">
                  <div className="inline-flex items-center gap-0.5">
                    <button
                      type="button"
                      aria-label={`Rename ${item.insured_name || item.title}`}
                      title="Rename deal"
                      onClick={() => onRename(item)}
                      className="rounded p-1 text-[#64748b] hover:bg-[#f4f5f7] hover:text-[#111318] cursor-pointer"
                    >
                      <PencilSimple size={13} weight="bold" />
                    </button>
                    <button
                      type="button"
                      aria-label={`Move ${item.insured_name || item.title} to Trash`}
                      title="Move to Non-Motor Trash"
                      onClick={() => onDelete(item)}
                      className="rounded p-1 text-[#64748b] hover:bg-[var(--rl-bg)] hover:text-[#ed1c24] cursor-pointer"
                    >
                      <Trash size={13} weight="bold" />
                    </button>
                    <Link href={`/non-motor/sessions/${item.id}` as Route}>
                      <Button variant="primary" size="sm" className="min-h-[28px] px-2 text-[11.5px]" icon={<ArrowRight size={11} weight="bold" />}>Open</Button>
                    </Link>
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
