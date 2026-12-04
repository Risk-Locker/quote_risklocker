"use client";

import React from "react";
import { CheckCircle, FloppyDisk, X } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";

interface MarkCheckedDialogProps {
  open: boolean;
  loading?: boolean;
  error?: string | null;
  onClose: () => void;
  onConfirmChecked: () => void | Promise<void>;
  onSaveOnly: () => void;
}

export function MarkCheckedDialog({
  open,
  loading = false,
  error = null,
  onClose,
  onConfirmChecked,
  onSaveOnly,
}: MarkCheckedDialogProps) {
  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="mark-checked-dialog-title"
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40 backdrop-blur-sm animate-in fade-in duration-150"
    >
      <div
        className="relative w-full max-w-md bg-white rounded-lg shadow-xl border border-neutral-200 overflow-hidden"
        style={{ borderRadius: "8px" }}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-neutral-100">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded bg-teal-50 border border-teal-200 flex items-center justify-center text-teal-700">
              <CheckCircle size={18} weight="duotone" />
            </div>
            <div>
              <h3 id="mark-checked-dialog-title" className="text-sm font-semibold text-neutral-900">
                Mark Quotation as Checked?
              </h3>
              <p className="text-xs text-neutral-500">Motor Renewal Ledger Timeline</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={loading}
            className="text-neutral-400 hover:text-neutral-600 p-1 rounded transition-colors cursor-pointer disabled:opacity-50"
            aria-label="Close dialog"
          >
            <X size={16} />
          </button>
        </div>

        {/* Content */}
        <div className="px-5 py-4 space-y-2">
          <p className="text-sm text-neutral-700 leading-relaxed">
            Your quotation edits are saved. Would you like to mark this renewal as{" "}
            <strong className="text-teal-800">Checked</strong>?
          </p>
          <p className="text-xs text-neutral-500 leading-relaxed">
            This records your name and timestamp on the timeline so another teammate knows the figures are verified
            and ready to send to the client. You can still edit this quotation anytime later.
          </p>
          {error ? (
            <div
              role="alert"
              className="mt-2 rounded border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-800"
            >
              {error}
            </div>
          ) : null}
        </div>

        {/* Actions */}
        <div className="px-5 py-3.5 bg-neutral-50 border-t border-neutral-100 flex items-center justify-end gap-2">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={loading}
            onClick={onSaveOnly}
            className="text-xs border-neutral-300 text-neutral-800 hover:bg-neutral-100 gap-1.5"
          >
            <FloppyDisk size={14} />
            Save Only (Not Yet)
          </Button>
          <Button
            type="button"
            size="sm"
            loading={loading}
            onClick={() => void onConfirmChecked()}
            className="text-xs bg-teal-700 hover:bg-teal-800 text-white gap-1.5 shadow-sm"
          >
            <CheckCircle size={14} weight="bold" />
            {loading ? "Marking..." : "Yes, Mark as Checked"}
          </Button>
        </div>
      </div>
    </div>
  );
}
