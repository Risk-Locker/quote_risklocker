"use client";

import React, { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import {
  ArrowSquareOut,
  ArrowsLeftRight,
  ChatCircleDots,
  CircleDashed,
  MagnifyingGlass,
  PaperPlaneTilt,
  Plus,
  ShieldCheck,
  Stamp,
  Trash,
  UploadSimple,
  UserSwitch,
  X,
} from "@phosphor-icons/react";
import type {
  QuoteInsurerOption,
  QuoteStaffOption,
  QuoteTaskItem,
  TenureRow,
} from "../types";

interface ToQuoteCellProps {
  tenure: TenureRow;
  isCompact: boolean;
  staffOptions: QuoteStaffOption[];
  insurerOptions: QuoteInsurerOption[];
  onUpsertTask: (
    tenureId: string,
    companyId: string,
    payload: { assigned_user_id?: string | null; status?: "pending" | "uploaded" | "skipped" },
  ) => Promise<void>;
  onRemoveTask: (tenureId: string, companyId: string) => Promise<void>;
}

type PendingPhaseKey =
  | "pending_upload"
  | "pending_check"
  | "pending_mtc"
  | "pending_followup"
  | "pending_policy"
  | "done"
  | "closed"
  | "skipped";

function resolveTaskPhase(task: QuoteTaskItem, tenureStage?: string | null): PendingPhaseKey {
  const raw = (task.pending_phase || "").trim();
  if (
    raw === "pending_upload" ||
    raw === "pending_check" ||
    raw === "pending_mtc" ||
    raw === "pending_followup" ||
    raw === "pending_policy" ||
    raw === "done" ||
    raw === "closed" ||
    raw === "skipped"
  ) {
    return raw;
  }
  if (task.status === "policy_issued") return "done";
  if (task.status === "closed") return "closed";
  if (task.status === "skipped") return "skipped";
  if (task.status === "uploaded") return "pending_check";
  if (task.status === "checked") {
    const st = (tenureStage || "").trim();
    if (st === "Client Approved" || st === "Issue Policy") return "pending_policy";
    if (st === "Material to Client" || st === "Follow Up") return "pending_followup";
    return "pending_mtc";
  }
  return "pending_upload";
}

interface PhaseVisualSpec {
  shortTag: string;
  label: string;
  pillClass: string;
  badgeClass: string;
}

const PHASE_SPECS: Record<PendingPhaseKey, PhaseVisualSpec> = {
  pending_upload: {
    shortTag: "Upload",
    label: "Pending Upload",
    pillClass: "bg-amber-50/55 text-amber-900 border border-amber-200/60 hover:bg-amber-100/75",
    badgeClass: "bg-amber-50 text-amber-800 border border-amber-200",
  },
  pending_check: {
    shortTag: "Check",
    label: "Pending Check",
    pillClass: "bg-sky-50/85 text-sky-950 border border-sky-200/75 hover:bg-sky-100/80",
    badgeClass: "bg-sky-50 text-sky-800 border border-sky-200",
  },
  pending_mtc: {
    shortTag: "MTC",
    label: "Pending MTC",
    pillClass: "bg-indigo-50/85 text-indigo-950 border border-indigo-200/75 hover:bg-indigo-100/80",
    badgeClass: "bg-indigo-50 text-indigo-800 border border-indigo-200",
  },
  pending_followup: {
    shortTag: "Follow",
    label: "Pending Follow Up",
    pillClass: "bg-amber-50/85 text-amber-950 border border-amber-200/80 hover:bg-amber-100/85",
    badgeClass: "bg-amber-50 text-amber-900 border border-amber-200",
  },
  pending_policy: {
    shortTag: "Policy?",
    label: "Pending Policy",
    pillClass: "bg-orange-50/90 text-orange-950 border border-orange-200/85 hover:bg-orange-100/85",
    badgeClass: "bg-orange-50 text-orange-900 border border-orange-200",
  },
  done: {
    shortTag: "Issued",
    label: "Policy Issued",
    pillClass: "bg-[#1b1717] text-white border border-[#1b1717] hover:bg-black",
    badgeClass: "bg-[#1b1717] text-white border border-[#1b1717]",
  },
  closed: {
    shortTag: "Closed",
    label: "Closed",
    pillClass: "bg-neutral-100 text-neutral-600 border border-neutral-200",
    badgeClass: "bg-neutral-100 text-neutral-600 border border-neutral-200",
  },
  skipped: {
    shortTag: "Skipped",
    label: "Skipped",
    pillClass: "bg-neutral-100 text-neutral-500 border border-neutral-200",
    badgeClass: "bg-neutral-100 text-neutral-500 border border-neutral-200",
  },
};

function renderPhaseIcon(phase: PendingPhaseKey) {
  switch (phase) {
    case "done":
      return <ShieldCheck size={10} weight="fill" className="text-emerald-400 shrink-0" />;
    case "pending_policy":
      return <Stamp size={10} weight="bold" className="text-orange-600 shrink-0" />;
    case "pending_followup":
      return <ChatCircleDots size={10} weight="bold" className="text-amber-600 shrink-0" />;
    case "pending_mtc":
      return <PaperPlaneTilt size={10} weight="bold" className="text-indigo-600 shrink-0" />;
    case "pending_check":
      return <MagnifyingGlass size={10} weight="bold" className="text-sky-600 shrink-0" />;
    case "pending_upload":
      return <UploadSimple size={10} weight="bold" className="text-amber-600 shrink-0" />;
    default:
      return <CircleDashed size={10} weight="bold" className="text-neutral-500 shrink-0" />;
  }
}

function isTaskHandedOver(task: QuoteTaskItem): boolean {
  if (typeof task.reassigned_after_upload === "boolean") {
    return task.reassigned_after_upload;
  }
  if (!task.uploaded_by_id || !["uploaded", "checked", "policy_issued"].includes(task.status)) {
    return false;
  }
  if (task.assigned_user_id) {
    return task.assigned_user_id !== task.uploaded_by_id;
  }
  return Boolean(task.assignment_overridden);
}

function getTaskSubtitle(task: QuoteTaskItem, tenureStage?: string | null): string {
  const phase = resolveTaskPhase(task, tenureStage);
  const spec = PHASE_SPECS[phase];
  const handedOver = isTaskHandedOver(task);
  const parts: string[] = [task.pending_phase_label || spec.label];
  if (handedOver && task.uploaded_by_name) {
    parts.push(`Up: ${task.uploaded_by_name} → Reassigned: ${task.assigned_user_name || "Unassigned"}`);
  } else if (task.uploaded_by_name) {
    parts.push(`Up: ${task.uploaded_by_name}`);
  }
  if (task.checked_by_name && !task.auto_checked_by_policy) {
    parts.push(`Chk: ${task.checked_by_name}`);
  }
  if (phase === "done" && task.policy_issued_by_name) {
    parts.push(`Issuer: ${task.policy_issued_by_name}`);
  }
  if (!(handedOver && task.uploaded_by_name)) {
    parts.push(task.assigned_user_name ? `PIC: ${task.assigned_user_name}` : "PIC: Unassigned");
  }
  return parts.join(" · ");
}

export function ToQuoteCell({
  tenure,
  isCompact,
  staffOptions,
  insurerOptions,
  onUpsertTask,
  onRemoveTask,
}: ToQuoteCellProps) {
  const [open, setOpen] = useState(false);
  const [busyCompanyId, setBusyCompanyId] = useState<string | null>(null);
  const [savedCompanyId, setSavedCompanyId] = useState<string | null>(null);
  const [confirmRemoveTask, setConfirmRemoveTask] = useState<QuoteTaskItem | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [newCompanyId, setNewCompanyId] = useState("");
  const [newUserId, setNewUserId] = useState("");
  const [coords, setCoords] = useState<{ top: number; left: number }>({ top: 0, left: 0 });
  const triggerRef = useRef<HTMLDivElement>(null);
  const popoverRef = useRef<HTMLDivElement>(null);
  const savedTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const qt = tenure.quote_tasks;
  const allTasks = qt?.tasks || [];
  const visibleTasks = allTasks.filter((t) => t.status !== "skipped");
  const skippedTasks = allTasks.filter((t) => t.status === "skipped");

  const activeCompanyIds = new Set(visibleTasks.map((t) => t.company_id));
  const addableInsurers = insurerOptions.filter((ins) => !activeCompanyIds.has(ins.id));

  const updatePosition = () => {
    const el = triggerRef.current;
    if (!el || typeof window === "undefined") return;
    const rect = el.getBoundingClientRect();
    const popW = 344;
    const left = Math.max(12, Math.min(rect.left, window.innerWidth - popW - 12));
    const popH = 380;
    const top =
      rect.bottom + 6 + popH > window.innerHeight - 12
        ? Math.max(12, rect.top - popH - 6)
        : rect.bottom + 6;
    setCoords({ top, left });
  };

  useEffect(() => {
    if (!open) {
      setConfirmRemoveTask(null);
      return;
    }
    updatePosition();
    const handleOut = (e: MouseEvent) => {
      const target = e.target as Node;
      if (triggerRef.current?.contains(target) || popoverRef.current?.contains(target)) return;
      setOpen(false);
    };
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (confirmRemoveTask) {
          setConfirmRemoveTask(null);
        } else {
          setOpen(false);
        }
      }
    };
    document.addEventListener("mousedown", handleOut);
    document.addEventListener("keydown", handleKey);
    window.addEventListener("resize", updatePosition);
    return () => {
      document.removeEventListener("mousedown", handleOut);
      document.removeEventListener("keydown", handleKey);
      window.removeEventListener("resize", updatePosition);
    };
  }, [open, confirmRemoveTask]);

  useEffect(() => {
    return () => {
      if (savedTimerRef.current) clearTimeout(savedTimerRef.current);
    };
  }, []);

  const flashSaved = (companyId: string) => {
    setSavedCompanyId(companyId);
    if (savedTimerRef.current) clearTimeout(savedTimerRef.current);
    savedTimerRef.current = setTimeout(() => setSavedCompanyId(null), 1800);
  };

  const handleAssignChange = async (task: QuoteTaskItem, nextUid: string) => {
    setBusyCompanyId(task.company_id);
    setErrorMsg(null);
    try {
      await onUpsertTask(tenure.id, task.company_id, {
        assigned_user_id: nextUid || null,
      });
      flashSaved(task.company_id);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Could not save staff assignment.");
    } finally {
      setBusyCompanyId(null);
    }
  };

  const handleRemove = async (companyId: string) => {
    setBusyCompanyId(companyId);
    setErrorMsg(null);
    try {
      await onRemoveTask(tenure.id, companyId);
      setConfirmRemoveTask(null);
      flashSaved(companyId);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Could not remove insurer slot.");
    } finally {
      setBusyCompanyId(null);
    }
  };

  const handleAddCustom = async () => {
    if (!newCompanyId) return;
    setBusyCompanyId(newCompanyId);
    setErrorMsg(null);
    try {
      await onUpsertTask(tenure.id, newCompanyId, {
        assigned_user_id: newUserId || null,
        status: "pending",
      });
      flashSaved(newCompanyId);
      setNewCompanyId("");
      setNewUserId("");
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Could not assign insurer.");
    } finally {
      setBusyCompanyId(null);
    }
  };

  const handleRestoreSkipped = async (companyId: string) => {
    setBusyCompanyId(companyId);
    setErrorMsg(null);
    try {
      await onUpsertTask(tenure.id, companyId, { status: "pending" });
      flashSaved(companyId);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Could not restore insurer slot.");
    } finally {
      setBusyCompanyId(null);
    }
  };

  return (
    <div ref={triggerRef} className="min-w-0 space-y-1">
      {visibleTasks.length === 0 ? (
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-transparent hover:border-[#cfd0d7] hover:bg-white px-2 py-0.5 text-[11px] font-medium text-neutral-400 hover:text-neutral-900 cursor-pointer transition-colors group/tq"
          title="No active quote template for this policy date — click to assign insurers & staff"
        >
          <span className="group-hover/tq:hidden">—</span>
          <span className="hidden group-hover/tq:inline-flex items-center gap-1 font-semibold text-[10.5px]">
            <Plus size={10} weight="bold" />
            <span>Assign</span>
          </span>
        </button>
      ) : (
        <div className="space-y-0.5">
          {visibleTasks.map((task) => {
            const phase = resolveTaskPhase(task, tenure.stage);
            const spec = PHASE_SPECS[phase];
            const isPolicy = phase === "done";
            const handedOver = isTaskHandedOver(task);
            const ownerActor =
              phase === "done"
                ? task.assigned_user_name || task.policy_issued_by_name || task.display_actor || task.uploaded_by_name
                : phase === "closed"
                  ? task.assigned_user_name
                  : task.assigned_user_name || (phase === "pending_upload" ? null : task.uploaded_by_name || task.display_actor);

            const rightTag =
              phase === "closed"
                ? ownerActor || "Closed"
                : ownerActor
                  ? `${ownerActor} · ${spec.shortTag}`
                  : phase === "pending_upload"
                    ? `Unassigned · ${spec.shortTag}`
                    : spec.shortTag;

            return (
              <button
                key={task.company_id}
                type="button"
                onClick={() => setOpen((v) => !v)}
                className={`w-full flex items-center justify-between gap-1.5 rounded-[var(--rl-radius-sm)] px-1.5 py-0.5 text-left transition-colors cursor-pointer ${spec.pillClass}`}
                title={`${task.company_name} — ${getTaskSubtitle(task, tenure.stage)}${task.remark ? ` — Remark: ${task.remark}` : ""} — click to manage or reassign`}
              >
                <span className="inline-flex items-center gap-1 min-w-0">
                  {renderPhaseIcon(phase)}
                  <span className={`font-bold truncate ${isCompact ? "text-[10px]" : "text-[10.5px]"}`}>
                    {task.compact_name || task.short_name}
                  </span>
                  {task.remark && (
                    <span
                      className={`inline-block size-1.5 rounded-full shrink-0 ${
                        isPolicy ? "bg-amber-300" : "bg-amber-500"
                      }`}
                      aria-label={`Has remark: ${task.remark}`}
                    />
                  )}
                </span>
                <span
                  className={`inline-flex items-center gap-0.5 text-[9px] font-semibold truncate max-w-[112px] shrink-0 ${
                    isPolicy ? "text-neutral-200" : "opacity-85"
                  }`}
                >
                  {handedOver && (
                    <ArrowsLeftRight
                      size={9}
                      weight="bold"
                      className={`shrink-0 ${isPolicy ? "text-violet-300" : "text-violet-600"}`}
                    />
                  )}
                  <span className="truncate">{rightTag}</span>
                </span>
              </button>
            );
          })}
          <button
            type="button"
            onClick={() => setOpen((v) => !v)}
            className="inline-flex items-center gap-0.5 text-[9.5px] font-semibold text-neutral-400 hover:text-neutral-900 px-1 cursor-pointer"
          >
            <UserSwitch size={10} weight="bold" />
            <span>Manage ({visibleTasks.length})</span>
          </button>
        </div>
      )}

      {open &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            ref={popoverRef}
            style={{ top: `${coords.top}px`, left: `${coords.left}px`, width: "344px" }}
            className="fixed z-50 rounded-[var(--rl-radius)] border border-[#d1d1d6] bg-white shadow-xl p-3 text-xs space-y-2.5"
          >
            <div className="flex items-start justify-between border-b border-neutral-200 pb-1.5 gap-2">
              <div className="min-w-0">
                <div className="font-bold text-[#1b1717] text-[12px] truncate">
                  To Quote · {tenure.vehicle_no}
                </div>
                {qt && (
                  <div className="text-[10px] text-[#6e6e73] truncate">
                    {qt.scenario_label} · {qt.bucket_label}
                    {qt.applied_rule_label ? ` · ${qt.applied_rule_label}` : ""}
                  </div>
                )}
              </div>
              <button
                type="button"
                onClick={() => setOpen(false)}
                className="p-1 rounded hover:bg-neutral-100 text-neutral-500 cursor-pointer shrink-0"
                aria-label="Close To Quote manager"
              >
                <X size={13} weight="bold" />
              </button>
            </div>

            <div className="space-y-1.5 max-h-[220px] overflow-y-auto">
              {errorMsg && (
                <div
                  role="alert"
                  className="rounded border border-rose-200 bg-rose-50 px-2 py-1 text-[10.5px] font-medium text-rose-800"
                >
                  {errorMsg}
                </div>
              )}
              {confirmRemoveTask && (
                <div
                  role="alertdialog"
                  aria-label={`Confirm remove ${confirmRemoveTask.compact_name || confirmRemoveTask.short_name}`}
                  className="rounded-[var(--rl-radius-sm)] border border-rose-200 bg-rose-50/90 p-2.5 space-y-2"
                >
                  <div className="text-[11px] font-bold text-rose-900">
                    Remove {confirmRemoveTask.compact_name || confirmRemoveTask.short_name} from {tenure.vehicle_no}?
                  </div>
                  <p className="text-[10px] leading-relaxed text-rose-800">
                    This removes {confirmRemoveTask.compact_name || confirmRemoveTask.short_name} from{" "}
                    <strong>To Quote</strong>, <strong>Comparison</strong>,{" "}
                    <strong>Quotes &amp; Activity</strong>, and <strong>Sum Insured</strong>, moves its uploaded quote to{" "}
                    <strong>Trash</strong> (recoverable), and logs this in the <strong>Change Log</strong>.
                  </p>
                  <div className="flex items-center justify-end gap-1.5">
                    <button
                      type="button"
                      disabled={busyCompanyId === confirmRemoveTask.company_id}
                      onClick={() => setConfirmRemoveTask(null)}
                      className="h-6 px-2 rounded border border-neutral-300 bg-white text-[10.5px] font-semibold text-neutral-700 hover:bg-neutral-50 cursor-pointer disabled:opacity-50"
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      disabled={busyCompanyId === confirmRemoveTask.company_id}
                      onClick={() => void handleRemove(confirmRemoveTask.company_id)}
                      className="h-6 px-2.5 rounded bg-rose-600 hover:bg-rose-700 text-white text-[10.5px] font-bold cursor-pointer disabled:opacity-50"
                    >
                      {busyCompanyId === confirmRemoveTask.company_id ? "Removing..." : "Remove Insurer"}
                    </button>
                  </div>
                </div>
              )}
              {visibleTasks.length === 0 ? (
                <div className="text-[11px] text-neutral-500 py-1 space-y-1">
                  <div>
                    No quote insurers assigned for this policy date yet. Pick an insurer and staff member below.
                  </div>
                  <div className="text-[10px] text-neutral-400">
                    Or configure date windows &amp; special client rules in{" "}
                    <Link
                      href="/settings/quote-assignments"
                      onClick={() => setOpen(false)}
                      className="font-semibold text-neutral-700 underline hover:text-black"
                    >
                      Settings → Quote Assignments
                    </Link>
                    .
                  </div>
                </div>
              ) : (
                visibleTasks.map((task) => {
                  const busy = busyCompanyId === task.company_id;
                  const saved = savedCompanyId === task.company_id;
                  const phase = resolveTaskPhase(task, tenure.stage);
                  const canRemove = task.status !== "policy_issued" && phase !== "done";
                  const requiresRemoveConfirm =
                    ["uploaded", "checked"].includes(task.status) || Boolean(task.uploaded_session_id);
                  const spec = PHASE_SPECS[phase];
                  const handedOver = isTaskHandedOver(task);
                  return (
                    <div
                      key={task.company_id}
                      className="flex items-center justify-between gap-1.5 rounded-[var(--rl-radius-sm)] border border-neutral-200 px-2 py-1.5"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5 font-bold text-[11px] text-[#1b1717] truncate">
                          {renderPhaseIcon(phase)}
                          <span className="truncate">{task.compact_name || task.short_name}</span>
                          <span className={`rounded px-1 py-0.2 text-[9px] font-semibold shrink-0 ${spec.badgeClass}`}>
                            {task.pending_phase_label || spec.label}
                          </span>
                          {handedOver && (
                            <span
                              className="inline-flex items-center gap-0.5 rounded bg-violet-50 text-violet-800 border border-violet-200 px-1 py-0.2 text-[8.5px] font-semibold shrink-0"
                              title={`Uploaded by ${task.uploaded_by_name || "staff"}, reassigned to ${task.assigned_user_name || "Unassigned"}`}
                            >
                              <ArrowsLeftRight size={8} weight="bold" />
                              <span>Handed over</span>
                            </span>
                          )}
                          {saved && (
                            <span className="text-[9.5px] font-bold text-emerald-700 bg-emerald-50 border border-emerald-200 rounded px-1 py-0.2 shrink-0">
                              Saved
                            </span>
                          )}
                        </div>
                        <div className="text-[9.5px] text-neutral-500 truncate mt-0.5">
                          {getTaskSubtitle(task, tenure.stage)}
                        </div>
                        {task.uploaded_session_id && (
                          <Link
                            href={`/sessions/${task.uploaded_session_id}/review` as never}
                            target="_blank"
                            rel="noopener noreferrer"
                            onClick={() => setOpen(false)}
                            className="mt-0.5 inline-flex items-center gap-0.5 text-[9.5px] font-semibold text-sky-700 hover:text-sky-950 hover:underline"
                          >
                            <span>
                              {task.status === "uploaded" ? "Open Quote to Check" : "Open Quote"}
                            </span>
                            <ArrowSquareOut size={9} weight="bold" />
                          </Link>
                        )}
                      </div>
                      <div className="flex items-center gap-1 shrink-0">
                        <div className="flex flex-col items-end gap-0.5">
                          <span className="text-[8.5px] font-semibold uppercase tracking-wide text-neutral-400">
                            Task Owner
                          </span>
                          <select
                            value={task.assigned_user_id || ""}
                            disabled={busy}
                            onChange={(e) => void handleAssignChange(task, e.target.value)}
                            aria-label={`Reassign who proceeds with ${task.compact_name}`}
                            title="Reassign who proceeds with this task (independent of who uploaded)"
                            className="h-6 min-w-[110px] max-w-[126px] rounded border border-neutral-300 bg-white px-1.5 text-[10.5px] font-medium text-neutral-800 cursor-pointer disabled:opacity-60"
                          >
                            <option value="">Unassigned</option>
                            {staffOptions.map((st) => (
                              <option key={st.id} value={st.id}>
                                {st.name}
                              </option>
                            ))}
                          </select>
                        </div>
                        {canRemove && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => {
                              if (requiresRemoveConfirm) {
                                setConfirmRemoveTask(task);
                                setErrorMsg(null);
                              } else {
                                void handleRemove(task.company_id);
                              }
                            }}
                            className="p-1 rounded text-neutral-400 hover:text-rose-600 hover:bg-rose-50 cursor-pointer disabled:opacity-50"
                            title={
                              requiresRemoveConfirm
                                ? "Remove insurer quote (moves to Trash & syncs Comparison / Change Log)"
                                : "Skip / remove insurer slot"
                            }
                            aria-label={`Remove ${task.compact_name || task.short_name}`}
                          >
                            <Trash size={11} weight="bold" />
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })
              )}
            </div>

            {skippedTasks.length > 0 && (
              <div className="border-t border-neutral-100 pt-1.5 flex flex-wrap gap-1">
                <span className="text-[10px] text-neutral-400 w-full">Skipped:</span>
                {skippedTasks.map((st) => (
                  <button
                    key={st.company_id}
                    type="button"
                    disabled={busyCompanyId === st.company_id}
                    onClick={() => void handleRestoreSkipped(st.company_id)}
                    className="rounded border border-dashed border-neutral-300 px-1.5 py-0.5 text-[10px] text-neutral-600 hover:border-neutral-800 hover:text-neutral-900 cursor-pointer disabled:opacity-50"
                  >
                    + Restore {st.compact_name}
                  </button>
                ))}
              </div>
            )}

            {addableInsurers.length > 0 && (
              <div className="border-t border-neutral-200 pt-2 space-y-1.5">
                <div className="text-[10px] font-bold uppercase tracking-wider text-neutral-500">
                  Assign Insurer &amp; Staff
                </div>
                <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] items-center gap-1">
                  <select
                    value={newCompanyId}
                    onChange={(e) => {
                      const cid = e.target.value;
                      setNewCompanyId(cid);
                      const defOwner = insurerOptions.find((i) => i.id === cid)?.assigned_user_id || "";
                      setNewUserId(defOwner);
                    }}
                    aria-label="Select insurer to add"
                    className="h-7 min-w-0 rounded border border-neutral-300 bg-white px-1.5 text-[11px] font-medium"
                  >
                    <option value="">Insurer...</option>
                    {addableInsurers.map((ins) => (
                      <option key={ins.id} value={ins.id}>
                        {ins.compact_name} ({ins.name})
                      </option>
                    ))}
                  </select>
                  <select
                    value={newUserId}
                    onChange={(e) => setNewUserId(e.target.value)}
                    aria-label="Select staff member"
                    className="h-7 min-w-0 rounded border border-neutral-300 bg-white px-1.5 text-[11px] font-medium"
                  >
                    <option value="">Unassigned</option>
                    {staffOptions.map((st) => (
                      <option key={st.id} value={st.id}>
                        {st.name}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    disabled={!newCompanyId || busyCompanyId === newCompanyId}
                    onClick={() => void handleAddCustom()}
                    className="h-7 px-2.5 rounded bg-[#1b1717] text-white text-[10.5px] font-bold disabled:opacity-40 cursor-pointer shrink-0"
                  >
                    Assign
                  </button>
                </div>
              </div>
            )}
          </div>,
          document.body,
        )}
    </div>
  );
}
