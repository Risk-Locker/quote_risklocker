"use client";

import React, { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import {
  ArrowSquareOut,
  ArrowUp,
  Check,
  CircleDashed,
  Plus,
  ShieldCheck,
  Trash,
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

function getTaskSubtitle(task: QuoteTaskItem): string {
  const picSuffix = task.assigned_user_name ? ` · PIC: ${task.assigned_user_name}` : "";
  if (task.status === "policy_issued") {
    const actor = task.policy_issued_by_name || task.display_actor || task.uploaded_by_name;
    return `${actor ? `Policy issued by ${actor}` : "Policy issued (Cover Note)"}${picSuffix}`;
  }
  if (task.status === "checked") {
    if (task.auto_checked_by_policy) {
      return `Auto-checked (Policy Issued)${picSuffix}`;
    }
    const actor = task.checked_by_name || task.display_actor || task.uploaded_by_name;
    return `${actor ? `Checked · ${actor}` : "Quotation checked"}${picSuffix}`;
  }
  if (task.status === "uploaded") {
    const actor = task.uploaded_by_name || task.display_actor;
    return `${actor ? `Uploaded by ${actor}` : "Quote uploaded"} (Needs Check)${picSuffix}`;
  }
  if (task.status === "closed") {
    return `Deal closed${picSuffix}`;
  }
  return task.assigned_user_name ? `Pending · ${task.assigned_user_name}` : "Pending · Unassigned";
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
    if (!open) return;
    updatePosition();
    const handleOut = (e: MouseEvent) => {
      const target = e.target as Node;
      if (triggerRef.current?.contains(target) || popoverRef.current?.contains(target)) return;
      setOpen(false);
    };
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", handleOut);
    document.addEventListener("keydown", handleKey);
    window.addEventListener("resize", updatePosition);
    return () => {
      document.removeEventListener("mousedown", handleOut);
      document.removeEventListener("keydown", handleKey);
      window.removeEventListener("resize", updatePosition);
    };
  }, [open]);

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
            const isPolicy = task.status === "policy_issued";
            const isChecked = task.status === "checked";
            const isUploaded = task.status === "uploaded";
            const isClosed = task.status === "closed";

            let pillClass = "bg-amber-50/75 text-amber-950 border border-amber-200/60 hover:bg-amber-100/80";
            let rightTag = task.assigned_user_name || "Unassigned";

            if (isPolicy) {
              pillClass = "bg-[#1b1717] text-white border border-[#1b1717] hover:bg-black";
              const actor = task.policy_issued_by_name || task.display_actor || task.uploaded_by_name;
              rightTag = actor ? `Policy · ${actor}` : "Policy";
            } else if (isChecked) {
              pillClass = "bg-emerald-50/85 text-emerald-950 border border-emerald-200/70 hover:bg-emerald-100/80";
              const actor = task.checked_by_name || task.display_actor || task.uploaded_by_name;
              rightTag = actor ? `${actor} · Checked` : "Checked";
            } else if (isUploaded) {
              pillClass = "bg-sky-50/85 text-sky-950 border border-sky-200/70 hover:bg-sky-100/80";
              const actor = task.assigned_user_name || task.uploaded_by_name || task.display_actor;
              rightTag = actor ? `${actor} · Uploaded` : "Uploaded";
            } else if (isClosed) {
              pillClass = "bg-neutral-100 text-neutral-600 border border-neutral-200";
              rightTag = task.assigned_user_name || "Closed";
            }

            return (
              <button
                key={task.company_id}
                type="button"
                onClick={() => setOpen((v) => !v)}
                className={`w-full flex items-center justify-between gap-1.5 rounded-[var(--rl-radius-sm)] px-1.5 py-0.5 text-left transition-colors cursor-pointer ${pillClass}`}
                title={`${task.company_name} — ${getTaskSubtitle(task)} — click to manage`}
              >
                <span className="inline-flex items-center gap-1 min-w-0">
                  {isPolicy ? (
                    <ShieldCheck size={10} weight="fill" className="text-emerald-400 shrink-0" />
                  ) : isChecked ? (
                    <Check size={10} weight="bold" className="text-emerald-600 shrink-0" />
                  ) : isUploaded ? (
                    <ArrowUp size={10} weight="bold" className="text-sky-600 shrink-0" />
                  ) : (
                    <CircleDashed size={10} weight="bold" className="text-amber-600 shrink-0" />
                  )}
                  <span className={`font-bold truncate ${isCompact ? "text-[10px]" : "text-[10.5px]"}`}>
                    {task.compact_name || task.short_name}
                  </span>
                </span>
                <span
                  className={`text-[9px] font-semibold truncate max-w-[92px] shrink-0 ${
                    isPolicy ? "text-neutral-200" : "opacity-80"
                  }`}
                >
                  {rightTag}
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
                  const canRemove = !["uploaded", "checked", "policy_issued"].includes(task.status);
                  return (
                    <div
                      key={task.company_id}
                      className="flex items-center justify-between gap-1.5 rounded-[var(--rl-radius-sm)] border border-neutral-200 px-2 py-1.5"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5 font-bold text-[11px] text-[#1b1717] truncate">
                          <span className="truncate">
                            {task.status === "policy_issued"
                              ? "★ "
                              : task.status === "checked"
                                ? "✓ "
                                : task.status === "uploaded"
                                  ? "↑ "
                                  : "○ "}
                            {task.compact_name || task.short_name}
                          </span>
                          {saved && (
                            <span className="text-[9.5px] font-bold text-emerald-700 bg-emerald-50 border border-emerald-200 rounded px-1 py-0.2 shrink-0">
                              Saved
                            </span>
                          )}
                        </div>
                        <div className="text-[9.5px] text-neutral-500 truncate">
                          {getTaskSubtitle(task)}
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
                        <select
                          value={task.assigned_user_id || ""}
                          disabled={busy}
                          onChange={(e) => void handleAssignChange(task, e.target.value)}
                          aria-label={`Reassign ${task.compact_name}`}
                          className="h-6 min-w-[110px] max-w-[126px] rounded border border-neutral-300 bg-white px-1.5 text-[10.5px] font-medium text-neutral-800 cursor-pointer disabled:opacity-60"
                        >
                          <option value="">Unassigned</option>
                          {staffOptions.map((st) => (
                            <option key={st.id} value={st.id}>
                              {st.name}
                            </option>
                          ))}
                        </select>
                        {canRemove && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void handleRemove(task.company_id)}
                            className="p-1 rounded text-neutral-400 hover:text-rose-600 hover:bg-rose-50 cursor-pointer disabled:opacity-50"
                            title="Skip / remove insurer slot"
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
