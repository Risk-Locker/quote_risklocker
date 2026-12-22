"use client";

import { useMemo, useState } from "react";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { POLICY_CLASS_PRESETS, type NonMotorSessionListItem } from "../types";

interface CreateNonMotorDealModalProps {
  createOpen: boolean;
  clientOptions?: Array<{ id: string; display_name: string }>;
  newClientName?: string;
  newClientId?: string | null;
  newTitle: string;
  newClass: string;
  creating: boolean;
  onCreateOpenChange: (open: boolean) => void;
  onNewClientChange?: (name: string, clientId: string | null) => void;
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
  clientOptions = [],
  newClientName = "",
  newClientId = null,
  newTitle,
  newClass,
  creating,
  onCreateOpenChange,
  onNewClientChange,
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
  const [suggestOpen, setSuggestOpen] = useState(false);

  const matchingClients = useMemo(() => {
    const q = newClientName.trim().toLowerCase();
    const list = q ? clientOptions.filter((c) => c.display_name.toLowerCase().includes(q)) : clientOptions;
    return list.slice(0, 6);
  }, [clientOptions, newClientName]);

  return (
    <>
      <Dialog
        open={createOpen}
        onOpenChange={(open) => {
          setSuggestOpen(false);
          onCreateOpenChange(open);
        }}
        title="New Policy Deal"
        description="Creates one clean policy in your Ledger. Inside it, drop 1, 2, or all 3 PDFs — check their boxes, then click Extract with AI."
        confirmLabel="Create & Open"
        loading={creating}
        onConfirm={onConfirmCreate}
      >
        <div className="space-y-4">
          <div className="relative space-y-1.5">
            <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">
              Client / Company Name
            </label>
            <Input
              autoFocus
              value={newClientName}
              onFocus={() => setSuggestOpen(true)}
              onBlur={() => window.setTimeout(() => setSuggestOpen(false), 120)}
              onChange={(e) => {
                onNewClientChange?.(e.target.value, null);
                setSuggestOpen(true);
              }}
              placeholder="Pick an existing client or type a new company name…"
            />
            {newClientId && (
              <p className="text-[11px] text-[#15803d] font-medium">
                Linked to existing client account.
              </p>
            )}
            {suggestOpen && matchingClients.length > 0 && (
              <div className="absolute left-0 right-0 top-full z-30 mt-1 max-h-44 overflow-y-auto rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white py-1 shadow-[var(--rl-shadow-lift)]">
                {matchingClients.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => {
                      onNewClientChange?.(c.display_name, c.id);
                      setSuggestOpen(false);
                    }}
                    className={`w-full px-3 py-1.5 text-left text-[12px] hover:bg-[var(--rl-bg)] cursor-pointer ${
                      newClientId === c.id ? "font-bold text-[var(--rl-text-strong)] bg-[var(--rl-bg)]" : "text-[var(--rl-text)]"
                    }`}
                  >
                    {c.display_name}
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="space-y-2">
            <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">
              Insurance Type <span className="font-normal text-[var(--rl-text-muted)]">(recommended for faster reading)</span>
            </label>
            <Input value={newClass} onChange={(e) => onNewClassChange(e.target.value)} placeholder="Choose a preset below or type custom…" />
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

          <div className="space-y-1.5">
            <label className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">
              Policy / Branch Label <span className="font-normal text-[var(--rl-text-muted)]">(optional)</span>
            </label>
            <Input
              value={newTitle}
              onChange={(e) => onNewTitleChange(e.target.value)}
              placeholder={
                newClientName.trim()
                  ? `${newClientName.trim()}${newClass.trim() ? ` — ${newClass.trim()}` : ""}`
                  : "e.g. Johor Warehouse Fire Policy"
              }
            />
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
