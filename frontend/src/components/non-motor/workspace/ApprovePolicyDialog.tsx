"use client";

import { useEffect, useState } from "react";
import { Dialog } from "@/components/ui/dialog";

type ApprovePolicyDialogProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  loading?: boolean;
  alreadyChained?: boolean;
  onConfirm: (autoChainNextRenewal: boolean) => void;
};

export function ApprovePolicyDialog({
  open,
  onOpenChange,
  loading = false,
  alreadyChained = false,
  onConfirm,
}: ApprovePolicyDialogProps) {
  const [autoChain, setAutoChain] = useState(true);

  useEffect(() => {
    if (open) setAutoChain(true);
  }, [open]);

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Approve Issued Policy & Close Cycle"
      description="Sign off the issued Renewal Policy against the Baseline & Renewal Quote."
      confirmLabel="Approve & Seal Policy"
      confirmVariant="primary"
      loading={loading}
      onConfirm={() => onConfirm(autoChain)}
    >
      <div className="space-y-3 text-[12.5px] text-[var(--rl-text)]">
        <label className="flex items-start gap-2.5 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/60 p-3 cursor-pointer">
          <input
            type="checkbox"
            checked={autoChain}
            onChange={(e) => setAutoChain(e.target.checked)}
            className="mt-0.5 h-4 w-4 accent-[var(--rl-black)] cursor-pointer"
          />
          <span>
            <span className="block font-semibold text-[var(--rl-text-strong)]">
              Auto-create Next Renewal Cycle
            </span>
            <span className="block text-[11.5px] text-[var(--rl-text-muted)] mt-0.5">
              {alreadyChained
                ? "A next-year renewal cycle is already linked (idempotent — will keep existing link)."
                : "Uses this Issued Policy as next year's Existing Policy baseline without copying old diffs."}
            </span>
          </span>
        </label>
      </div>
    </Dialog>
  );
}
