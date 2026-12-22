"use client";

import { useState } from "react";
import { Archive, ArrowCounterClockwise, Prohibit, Trash, X } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import type { NonMotorPicOption } from "../types";

type LedgerBulkActionBarProps = {
  selectedCount: number;
  isArchiveView?: boolean;
  pics?: NonMotorPicOption[];
  busy: boolean;
  onAssignPic?: (picUserId: string | null, picName: string | null) => void;
  onArchive?: () => void;
  onRestoreFromArchive?: () => void;
  onMarkNotRenewing: () => void;
  onMoveToTrash: () => void;
  onClear: () => void;
};

export function LedgerBulkActionBar({
  selectedCount,
  isArchiveView = false,
  busy,
  onArchive,
  onRestoreFromArchive,
  onMarkNotRenewing,
  onMoveToTrash,
  onClear,
}: LedgerBulkActionBarProps) {
  const [confirmTrashOpen, setConfirmTrashOpen] = useState(false);

  if (selectedCount === 0) return null;

  return (
    <>
      <div className="rounded-[var(--rl-radius)] border border-[#111318] bg-white px-3.5 py-2 flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded bg-[#111318] px-2 py-0.5 font-mono tabular-nums text-[11.5px] font-bold text-white">
            {selectedCount} selected
          </span>
          {isArchiveView && onRestoreFromArchive && (
            <Button
              type="button"
              size="sm"
              variant="secondary"
              disabled={busy}
              icon={<ArrowCounterClockwise size={12} weight="bold" />}
              onClick={onRestoreFromArchive}
            >
              Restore to Active
            </Button>
          )}
          {!isArchiveView && onArchive && (
            <Button
              type="button"
              size="sm"
              variant="secondary"
              disabled={busy}
              icon={<Archive size={12} weight="bold" />}
              onClick={onArchive}
            >
              Move to Archive
            </Button>
          )}
          {!isArchiveView && (
            <Button
              type="button"
              size="sm"
              variant="secondary"
              disabled={busy}
              icon={<Prohibit size={12} weight="bold" />}
              onClick={onMarkNotRenewing}
            >
              Mark Not Renewing
            </Button>
          )}
          <Button
            type="button"
            size="sm"
            variant="danger"
            disabled={busy}
            icon={<Trash size={12} weight="bold" />}
            onClick={() => setConfirmTrashOpen(true)}
          >
            Move to Trash
          </Button>
        </div>
        <button
          type="button"
          onClick={onClear}
          aria-label="Clear selected deals"
          className="inline-flex items-center gap-1 text-[11.5px] font-semibold text-[#64748b] hover:text-[#111318] cursor-pointer"
        >
          <X size={12} weight="bold" />
          Clear
        </button>
      </div>
      <ConfirmDialog
        open={confirmTrashOpen}
        onOpenChange={setConfirmTrashOpen}
        title={`Move ${selectedCount} Deal(s) to Non-Motor Trash?`}
        message="Selected deals and their active slot PDFs will be moved to Non-Motor Trash and remain recoverable."
        confirmLabel="Move to Trash"
        loading={busy}
        onConfirm={() => {
          setConfirmTrashOpen(false);
          onMoveToTrash();
        }}
      />
    </>
  );
}
