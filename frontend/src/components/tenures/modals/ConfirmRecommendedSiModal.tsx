"use client";

import React from "react";
import { ArrowRight, CheckCircle, WarningCircle } from "@phosphor-icons/react";
import type { PendingRecommendedSiEdit } from "../types";

export interface ConfirmRecommendedSiModalProps {
  pendingEdit: PendingRecommendedSiEdit | null;
  saving: boolean;
  error: string | null;
  onConfirm: () => Promise<void>;
  onClose: () => void;
}

export function ConfirmRecommendedSiModal({
  pendingEdit,
  saving,
  error,
  onConfirm,
  onClose,
}: ConfirmRecommendedSiModalProps) {
  if (!pendingEdit) return null;

  const { tenure, isCommercial, insurerLabel, oldDisplay, newDisplay } = pendingEdit;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs">
      <div className="bg-white rounded-[var(--rl-radius)] border border-neutral-200 shadow-xl max-w-md w-full overflow-hidden animate-in fade-in zoom-in-95 duration-150">
        <div className="p-4 border-b border-neutral-100 bg-[#fbfbfd] flex items-center justify-between">
          <div>
            <h3 className="font-bold text-sm text-[#1b1717]">
              Confirm Recommended Sum Insured
            </h3>
            <p className="text-xs text-neutral-500 font-mono mt-0.5">
              {tenure.vehicle_no || tenure.chassis_no || "Vehicle"} · {tenure.customer_name}
            </p>
          </div>
          <button
            type="button"
            disabled={saving}
            onClick={onClose}
            className="text-neutral-400 hover:text-neutral-700 text-sm font-bold p-1 cursor-pointer disabled:opacity-40"
          >
            ✕
          </button>
        </div>

        <div className="p-5 space-y-4">
          <div className="flex items-center justify-between rounded-[var(--rl-radius-sm)] border border-neutral-200 bg-neutral-50 px-3 py-2 text-xs">
            <span className="font-semibold text-neutral-600">Scope</span>
            <span className="font-bold text-[#1b1717]">
              {isCommercial ? "Commercial (Single Value)" : insurerLabel}
            </span>
          </div>

          <div className="rounded-[var(--rl-radius-sm)] border border-neutral-200 bg-white p-3">
            <div className="text-[10px] font-bold uppercase tracking-wider text-neutral-500 mb-2">
              Value Change
            </div>
            <div className="flex items-center justify-between gap-2 text-xs">
              <div className="flex-1 rounded border border-neutral-200 bg-neutral-50 px-2.5 py-2 text-center">
                <div className="text-[9.5px] font-bold uppercase text-neutral-400">Current</div>
                <div className="font-mono font-bold text-neutral-700 mt-0.5">
                  {oldDisplay ? `RM ${oldDisplay}` : "Not Set"}
                </div>
              </div>
              <ArrowRight size={16} weight="bold" className="text-neutral-400 shrink-0" />
              <div className="flex-1 rounded border border-[#1b1717]/30 bg-amber-50/60 px-2.5 py-2 text-center">
                <div className="text-[9.5px] font-bold uppercase text-amber-800">New</div>
                <div className="font-mono font-bold text-[#1b1717] mt-0.5">
                  {newDisplay ? `RM ${newDisplay}` : "Cleared"}
                </div>
              </div>
            </div>
          </div>

          <p className="text-[11px] text-neutral-600 bg-neutral-50 border border-neutral-200 rounded-[var(--rl-radius-sm)] px-3 py-2 leading-relaxed">
            This saves your manual reference amount only. Detected insurer quotations and PDF documents are not changed.
          </p>

          {error && (
            <div className="flex items-start gap-2 rounded-[var(--rl-radius-sm)] border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-800">
              <WarningCircle size={15} weight="fill" className="text-rose-600 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}
        </div>

        <div className="p-3 bg-neutral-50 border-t border-neutral-200 flex items-center justify-end gap-2">
          <button
            type="button"
            disabled={saving}
            onClick={onClose}
            className="px-3 py-1.5 text-xs font-medium text-neutral-600 hover:text-neutral-900 cursor-pointer disabled:opacity-40"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={() => void onConfirm()}
            className="px-4 py-1.5 text-xs font-bold text-white bg-[#1b1717] hover:bg-black rounded-[var(--rl-radius-sm)] shadow-xs cursor-pointer disabled:opacity-50 flex items-center gap-1.5"
          >
            <CheckCircle size={13} weight="bold" />
            <span>{saving ? "Saving..." : "Confirm & Save"}</span>
          </button>
        </div>
      </div>
    </div>
  );
}
