"use client";

import { useState } from "react";
import { Prohibit, Trash, UserCheck, X } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import type { NonMotorPicOption } from "../types";

type LedgerBulkActionBarProps = {
  selectedCount: number;
  pics: NonMotorPicOption[];
  busy: boolean;
  onAssignPic: (picUserId: string | null, picName: string | null) => void;
  onMarkNotRenewing: () => void;
  onMoveToTrash: () => void;
  onClear: () => void;
};

export function LedgerBulkActionBar({
  selectedCount,
  pics,
  busy,
  onAssignPic,
  onMarkNotRenewing,
  onMoveToTrash,
  onClear,
}: LedgerBulkActionBarProps) {
  const [picValue, setPicValue] = useState("");
  const [confirmTrashOpen, setConfirmTrashOpen] = useState(false);

  if (selectedCount === 0) return null;

  return (
    <>
      <div className="rounded-[var(--rl-radius)] border border-[var(--rl-black)] bg-[var(--rl-surface)] px-3.5 py-2 shadow-card flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded bg-[var(--rl-black)] px-2 py-0.5 font-mono text-[11.5px] font-bold text-white">
            {selectedCount} selected
          </span>
          <div className="inline-flex items-center gap-1.5">
            <select
              aria-label="Bulk assign PIC"
              value={picValue}
              onChange={(e) => setPicValue(e.target.value)}
              className="h-7 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2 text-[11.5px] font-medium text-[var(--rl-text-strong)]"
            >
              <option value="">Choose PIC…</option>
              <option value="__unassigned__">Unassigned</option>
              {pics.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
            <Button
              type="button"
              size="sm"
              variant="secondary"
              disabled={!picValue || busy}
              icon={<UserCheck size={12} weight="bold" />}
              onClick={() => {
                if (!picValue) return;
                if (picValue === "__unassigned__") {
                  onAssignPic(null, null);
                } else {
                  const found = pics.find((p) => p.id === picValue);
                  onAssignPic(picValue, found?.name || null);
                }
                setPicValue("");
              }}
            >
              Assign PIC
            </Button>
          </div>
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
          className="inline-flex items-center gap-1 text-[11.5px] font-semibold text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer"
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
