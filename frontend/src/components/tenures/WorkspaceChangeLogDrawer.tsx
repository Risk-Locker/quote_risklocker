"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ArrowRight, ArrowsClockwise, ClockCounterClockwise, X } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { formatMalaysiaDateTime } from "@/lib/date-format";

export interface ChangeLogEntryItem {
  id: string;
  tenure_id: string;
  session_id: string | null;
  entry_id: string | null;
  target_type: "quotation" | "covernote" | "tenure" | string;
  company_name: string | null;
  company_short: string | null;
  field_key: string;
  field_label: string;
  before_value: string;
  after_value: string;
  actor_id: string | null;
  actor_name: string;
  created_at: string | null;
}

export interface WorkspaceChangeLogDrawerProps {
  tenureId: string | null;
  vehicleLabel?: string | null;
  customerName?: string | null;
  onClose: () => void;
}

export function WorkspaceChangeLogDrawer({
  tenureId,
  vehicleLabel,
  customerName,
  onClose,
}: WorkspaceChangeLogDrawerProps) {
  const [items, setItems] = useState<ChangeLogEntryItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadLogs = useCallback(async () => {
    if (!tenureId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api<{ tenure_id: string; items: ChangeLogEntryItem[] }>(
        `/tenures/${tenureId}/change-log?limit=80`,
      );
      setItems(res.items || []);
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [tenureId]);

  useEffect(() => {
    if (!tenureId) {
      setItems([]);
      setError(null);
      return;
    }
    void loadLogs();
  }, [tenureId, loadLogs]);

  useEffect(() => {
    if (!tenureId) return;
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [tenureId, onClose]);

  if (!tenureId) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label="Change Log">
      <div
        className="fixed inset-0 bg-black/25 transition-opacity"
        onClick={onClose}
        aria-hidden="true"
      />
      <aside className="relative z-10 flex h-full w-full max-w-[440px] flex-col border-l border-[#e5e5ea] bg-white shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-[#e5e5ea] px-5 py-4">
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-[14px] font-bold text-[#1b1717]">
              <ClockCounterClockwise size={16} weight="bold" className="text-neutral-700 shrink-0" />
              <span>Workspace Change Log</span>
            </div>
            {(vehicleLabel || customerName) && (
              <div className="mt-1 text-[12px] text-[#6e6e73] truncate">
                {vehicleLabel ? <span className="font-mono font-bold text-[#1b1717]">{vehicleLabel}</span> : null}
                {vehicleLabel && customerName ? " · " : ""}
                {customerName || ""}
              </div>
            )}
          </div>
          <div className="flex items-center gap-1 shrink-0">
            <button
              type="button"
              onClick={() => void loadLogs()}
              disabled={loading}
              title="Refresh change log"
              className="rounded-[var(--rl-radius-sm)] p-1.5 text-neutral-500 hover:bg-neutral-100 hover:text-neutral-900 cursor-pointer"
            >
              <ArrowsClockwise size={15} weight="bold" className={loading ? "animate-spin" : ""} />
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close change log"
              className="rounded-[var(--rl-radius-sm)] p-1.5 text-neutral-500 hover:bg-neutral-100 hover:text-neutral-900 cursor-pointer"
            >
              <X size={16} weight="bold" />
            </button>
          </div>
        </div>

        {/* Subtitle */}
        <div className="border-b border-[#f0f0f3] bg-[#fafafa] px-5 py-2 text-[11px] text-[#6e6e73]">
          Records meaningful field updates across Ledger, Comparison & Quotation Workspaces. Temporary toggles that revert back are automatically ignored.
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto px-5 py-4">
          {loading && items.length === 0 ? (
            <div className="py-12 text-center text-[12.5px] text-[#6e6e73]">
              Loading change history...
            </div>
          ) : error ? (
            <div className="rounded-[var(--rl-radius-sm)] border border-rose-200 bg-rose-50 p-3 text-[12px] text-rose-800 space-y-2">
              <div className="font-semibold">{error}</div>
              <button
                type="button"
                onClick={() => void loadLogs()}
                className="text-[11px] font-bold underline cursor-pointer"
              >
                Retry
              </button>
            </div>
          ) : items.length === 0 ? (
            <div className="py-12 text-center space-y-1.5">
              <ClockCounterClockwise size={24} className="mx-auto text-neutral-300" />
              <div className="text-[13px] font-semibold text-neutral-700">No serious changes recorded yet</div>
              <div className="text-[11.5px] text-neutral-500">
                Meaningful value edits (premium, excess, LLP/LLOP, perils, dates, vehicle specs) will appear here with staff names and timestamps.
              </div>
            </div>
          ) : (
            <ol className="space-y-3">
              {items.map((item) => {
                const scopeLabel =
                  item.target_type === "covernote"
                    ? `${item.company_short || item.company_name || "Policy"} · Policy`
                    : item.target_type === "quotation"
                      ? item.company_short || item.company_name || "Quotation"
                      : "Ledger";
                return (
                  <li
                    key={item.id}
                    className="rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-3.5 py-2.5 space-y-1.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5 min-w-0">
                        <span
                          className={`inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-bold border shrink-0 ${
                            item.target_type === "covernote"
                              ? "bg-emerald-50 text-emerald-800 border-emerald-200"
                              : item.target_type === "quotation"
                                ? "bg-blue-50 text-blue-800 border-blue-200"
                                : "bg-neutral-100 text-neutral-700 border-neutral-200"
                          }`}
                        >
                          {scopeLabel}
                        </span>
                        <span className="text-[12px] font-bold text-[#1b1717] truncate">
                          {item.field_label}
                        </span>
                      </div>
                      <span className="text-[10.5px] font-mono text-[#6e6e73] shrink-0">
                        {formatMalaysiaDateTime(item.created_at, "—")}
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5 text-[11.5px]">
                      <span className="rounded bg-neutral-100 px-1.5 py-0.5 text-neutral-500 line-through">
                        {item.before_value}
                      </span>
                      <ArrowRight size={11} weight="bold" className="text-neutral-400 shrink-0" />
                      <span className="rounded bg-emerald-50 border border-emerald-200/80 px-1.5 py-0.5 font-semibold text-emerald-950">
                        {item.after_value}
                      </span>
                    </div>

                    <div className="text-[11px] text-[#6e6e73]">
                      Edited by <span className="font-semibold text-[#1b1717]">{item.actor_name}</span>
                    </div>
                  </li>
                );
              })}
            </ol>
          )}
        </div>
      </aside>
    </div>
  );
}
