"use client";

import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { POLICY_CLASS_PRESETS, type NonMotorSessionListItem } from "../types";

interface CreateNonMotorDealModalProps {
  createOpen: boolean;
  newTitle: string;
  newClass: string;
  creating: boolean;
  onCreateOpenChange: (open: boolean) => void;
  onNewTitleChange: (val: string) => void;
  onNewClassChange: (val: string) => void;
  onConfirmCreate: () => void;
  renameTarget: NonMotorSessionListItem | null;
  renameTitle: string;
  renameClass: string;
  renaming: boolean;
  onCloseRename: () => void;
  onRenameTitleChange: (val: string) => void;
  onRenameClassChange: (val: string) => void;
  onConfirmRename: () => void;
  deleteTarget: NonMotorSessionListItem | null;
  deleting: boolean;
  onCloseDelete: () => void;
  onConfirmDelete: () => void;
}

export function CreateNonMotorDealModal({
  createOpen,
  newTitle,
  newClass,
  creating,
  onCreateOpenChange,
  onNewTitleChange,
  onNewClassChange,
  onConfirmCreate,
  renameTarget,
  renameTitle,
  renameClass,
  renaming,
  onCloseRename,
  onRenameTitleChange,
  onRenameClassChange,
  onConfirmRename,
  deleteTarget,
  deleting,
  onCloseDelete,
  onConfirmDelete,
}: CreateNonMotorDealModalProps) {
  return (
    <>
      <Dialog
        open={createOpen}
        onOpenChange={onCreateOpenChange}
        title="New Non-Motor Deal"
        description="Start a Policy-No-anchored renewal deal with Existing Policy, Renewal Quote, and Renewal Policy."
        confirmLabel="Create & Open"
        loading={creating}
        onConfirm={onConfirmCreate}
      >
        <div className="space-y-4">
          <div className="space-y-1.5">
            <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Deal / Client Name</label>
            <Input
              autoFocus
              value={newTitle}
              onChange={(e) => onNewTitleChange(e.target.value)}
              placeholder="Leave blank to auto-name from Existing Policy PDF"
            />
          </div>
          <div className="space-y-2">
            <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">
              Policy Class <span className="font-normal text-[var(--rl-text-muted)]">(optional)</span>
            </label>
            <Input value={newClass} onChange={(e) => onNewClassChange(e.target.value)} placeholder="Choose preset or type custom class…" />
            <div className="flex flex-wrap gap-1.5">
              {POLICY_CLASS_PRESETS.map((preset) => (
                <button
                  key={preset}
                  type="button"
                  onClick={() => onNewClassChange(newClass === preset ? "" : preset)}
                  className={`rounded-[var(--rl-radius-sm)] border px-2.5 py-1 text-[11px] font-semibold cursor-pointer ${
                    newClass === preset
                      ? "border-[var(--rl-black)] bg-[var(--rl-black)] text-white"
                      : "border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text)]"
                  }`}
                >
                  {preset}
                </button>
              ))}
            </div>
          </div>
        </div>
      </Dialog>

      <Dialog
        open={Boolean(renameTarget)}
        onOpenChange={(open) => {
          if (!open) onCloseRename();
        }}
        title="Rename Deal"
        confirmLabel="Save"
        loading={renaming}
        onConfirm={onConfirmRename}
      >
        <div className="space-y-3">
          <div className="space-y-1.5">
            <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Deal Name</label>
            <Input autoFocus value={renameTitle} onChange={(e) => onRenameTitleChange(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Policy Class</label>
            <Input value={renameClass} onChange={(e) => onRenameClassChange(e.target.value)} />
          </div>
        </div>
      </Dialog>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => {
          if (!open) onCloseDelete();
        }}
        title="Move deal to Non-Motor Trash?"
        message={
          deleteTarget
            ? `This moves "${deleteTarget.title}" and its PDFs to Non-Motor Trash (recoverable anytime).`
            : undefined
        }
        confirmLabel="Move to Trash"
        loading={deleting}
        onConfirm={onConfirmDelete}
      />
    </>
  );
}
