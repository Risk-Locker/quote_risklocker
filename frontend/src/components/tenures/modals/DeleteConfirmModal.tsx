"use client";

import React, { useEffect } from "react";
import { Warning, X } from "@phosphor-icons/react";

export interface DeleteTargetItem {
  id: string;
  vehicleNo: string;
  customerName?: string | null;
}

export interface DeleteConfirmModalProps {
  open: boolean;
  items: DeleteTargetItem[];
  deleting: boolean;
  onConfirmDelete: () => Promise<void>;
  onClose: () => void;
}

export function DeleteConfirmModal({
  open,
  items,
  deleting,
  onConfirmDelete,
  onClose,
}: DeleteConfirmModalProps) {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !deleting) onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, deleting, onClose]);

  if (!open || items.length === 0) return null;

  const visibleItems = items.slice(0, 6);
  const extraCount = items.length - visibleItems.length;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-labelledby="delete-confirm-title"
    >
      <div className="bg-white rounded-[var(--rl-radius)] border border-neutral-200 shadow-xl max-w-md w-full overflow-hidden animate-in fade-in zoom-in-95 duration-150">
        <div className="p-4 border-b border-neutral-100 bg-[#fbfbfd] flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Warning size={17} weight="fill" className="text-rose-600 shrink-0" />
            <h3 id="delete-confirm-title" className="font-bold text-sm text-neutral-900">
              Delete {items.length === 1 ? "Selected Deal" : `${items.length} Selected Deals`}?
            </h3>
          </div>
          <button
            type="button"
            disabled={deleting}
            onClick={onClose}
            aria-label="Cancel delete"
            className="text-neutral-400 hover:text-neutral-700 p-1 rounded hover:bg-neutral-100 cursor-pointer disabled:opacity-40"
          >
            <X size={14} weight="bold" />
          </button>
        </div>

        <div className="p-4 space-y-3 text-xs text-neutral-600">
          <p className="text-neutral-700 font-medium">
            This will delete the selected ledger {items.length === 1 ? "record" : "records"} below. Are you sure you want to continue?
          </p>

          <div className="rounded-[var(--rl-radius-sm)] border border-neutral-200 bg-neutral-50/70 divide-y divide-neutral-200/70 max-h-40 overflow-y-auto">
            {visibleItems.map((it) => (
              <div key={it.id} className="flex items-center justify-between gap-2 px-2.5 py-1.5">
                <span className="font-bold text-neutral-900 font-mono truncate">{it.vehicleNo}</span>
                {it.customerName && (
                  <span className="text-[11px] text-neutral-500 truncate max-w-[200px]">
                    {it.customerName}
                  </span>
                )}
              </div>
            ))}
            {extraCount > 0 && (
              <div className="px-2.5 py-1.5 text-[11px] font-semibold text-neutral-500">
                + {extraCount} more selected vehicle{extraCount === 1 ? "" : "s"}
              </div>
            )}
          </div>

          <p className="text-[11px] text-neutral-600 bg-amber-50 p-2.5 rounded border border-amber-200 leading-relaxed">
            Associated quotation sessions, comparison matrices, and generated PDF records will be moved to Trash and kept for{" "}
            <strong>30 days</strong> before permanent deletion.
          </p>
        </div>

        <div className="p-3 bg-neutral-50 border-t border-neutral-200 flex items-center justify-end gap-2">
          <button
            type="button"
            disabled={deleting}
            onClick={onClose}
            className="px-3 py-1.5 rounded border border-neutral-200 bg-white text-xs font-semibold text-neutral-700 hover:bg-neutral-100 cursor-pointer disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={() => void onConfirmDelete()}
            disabled={deleting}
            className="px-3.5 py-1.5 text-xs font-bold text-white bg-rose-600 hover:bg-rose-700 rounded shadow-xs cursor-pointer disabled:opacity-50"
          >
            {deleting ? "Deleting..." : `Yes, Delete (${items.length})`}
          </button>
        </div>
      </div>
    </div>
  );
}
