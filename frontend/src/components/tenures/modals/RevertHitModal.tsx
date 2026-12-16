"use client";

import React from "react";
import { WarningCircle, ArrowsClockwise, Trash, ArrowCounterClockwise, ArrowSquareOut } from "@phosphor-icons/react";
import { Dialog } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import type { TenureRow } from "../types";

export interface RevertHitModalProps {
  tenure: TenureRow | null;
  loading: boolean;
  error: string | null;
  onJustResetHit: () => Promise<void>;
  onRecheckInComparison?: () => Promise<void>;
  onReplaceCovernote: () => Promise<void>;
  onUnlinkCovernote: () => Promise<void>;
  onClose: () => void;
}

/** Guided modal when reverting a HIT (Close - Win) tenure back to pre-Hit status. */
export function RevertHitModal({
  tenure,
  loading,
  error,
  onJustResetHit,
  onRecheckInComparison,
  onReplaceCovernote,
  onUnlinkCovernote,
  onClose,
}: RevertHitModalProps) {
  const hasCovernote = Boolean(tenure?.covernote_session_id || tenure?.is_covernote_issued || tenure?.covernote_policy);
  const cn = tenure?.covernote_policy;

  return (
    <Dialog
      open={Boolean(tenure)}
      onOpenChange={(open) => {
        if (!open && !loading) onClose();
      }}
      title="Reset Hit Status?"
      description={
        tenure
          ? `Reverting ${tenure.vehicle_no} (${tenure.customer_name}) will remove the Hit status and delete any empty auto-created next-year renewal entry.`
          : undefined
      }
      maxWidth="md"
    >
      {tenure && (
        <div className="space-y-4">
          {hasCovernote && (
            <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-3 text-xs space-y-1">
              <div className="font-semibold text-[var(--rl-text-strong)]">
                Linked Cover Note on this Tenure
              </div>
              <div className="text-[var(--rl-text)]">
                {cn?.company || tenure.winning_company_name || "Issued Policy"}
                {cn?.policy_number || tenure.policy_number ? ` · Policy ${cn?.policy_number || tenure.policy_number}` : ""}
              </div>
              {cn?.coverage_period_formatted && (
                <div className="text-[11px] text-[var(--rl-text-muted)]">
                  Period: {cn.coverage_period_formatted}
                </div>
              )}
              <p className="pt-1 text-[11px] text-[var(--rl-text-muted)]">
                Reverting to Pending Confirm keeps the Cover Note PDF attached so you can recheck or step back to any earlier stage without losing the document. Only choose Delete Cover Note if you want to trash this PDF and upload a different one.
              </p>
            </div>
          )}

          {error && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-[var(--rl-radius-sm)] border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800"
            >
              <WarningCircle size={15} weight="fill" className="mt-0.5 shrink-0 text-rose-600" />
              <span>{error}</span>
            </div>
          )}

          <div className="flex flex-col gap-2 pt-1">
            {hasCovernote ? (
              <>
                <Button
                  type="button"
                  variant="primary"
                  size="sm"
                  loading={loading}
                  onClick={onJustResetHit}
                  className="w-full justify-start gap-2"
                >
                  <ArrowCounterClockwise size={15} weight="bold" />
                  <span>Revert to Pending Confirm (Keep Cover Note)</span>
                </Button>
                {onRecheckInComparison && (
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    disabled={loading}
                    onClick={onRecheckInComparison}
                    className="w-full justify-start gap-2"
                  >
                    <ArrowSquareOut size={15} weight="bold" />
                    <span>Revert &amp; Recheck in Comparison</span>
                  </Button>
                )}
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={loading}
                  onClick={onReplaceCovernote}
                  className="w-full justify-start gap-2"
                >
                  <ArrowsClockwise size={15} weight="bold" />
                  <span>Revert &amp; Upload Replacement Cover Note</span>
                </Button>
                <Button
                  type="button"
                  variant="danger"
                  size="sm"
                  disabled={loading}
                  onClick={onUnlinkCovernote}
                  className="w-full justify-start gap-2"
                >
                  <Trash size={15} weight="bold" />
                  <span>Delete Cover Note &amp; Reset Deal</span>
                </Button>
              </>
            ) : (
              <div className="flex items-center justify-end gap-2">
                <Button type="button" variant="secondary" size="sm" disabled={loading} onClick={onClose}>
                  Cancel
                </Button>
                <Button type="button" variant="primary" size="sm" loading={loading} onClick={onJustResetHit}>
                  Reset Hit Status
                </Button>
              </div>
            )}

            {hasCovernote && (
              <div className="flex justify-end pt-1">
                <button
                  type="button"
                  disabled={loading}
                  onClick={onClose}
                  className="text-xs font-medium text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer disabled:opacity-50"
                >
                  Cancel
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </Dialog>
  );
}
