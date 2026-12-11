"use client";

import { useState } from "react";
import { Eye } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { DocumentSlotColumn } from "../DocumentSlotColumn";
import { SLOT_META, SLOT_ORDER, type NonMotorSlotKey, type WorkspaceLayoutProps } from "../types";

export function ViewDocumentReader({
  session,
  sectionCollapsed,
  uploadingSlot,
  extractingSlot,
  removingSlot,
  inspectedSlot,
  focusedLabel,
  onToggleSection,
  onUploadFile,
  onTriggerExtract,
  onRemoveDocument,
  onInspectPage,
}: WorkspaceLayoutProps) {
  const [selectedSlot, setSelectedSlot] = useState<NonMotorSlotKey>(inspectedSlot || "existing_policy");

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-2 shadow-card">
        <div className="flex flex-wrap gap-1.5">
          {SLOT_ORDER.map((slot) => {
            const doc = session.documents[slot];
            const active = selectedSlot === slot;
            return (
              <button
                key={slot}
                type="button"
                onClick={() => setSelectedSlot(slot)}
                className={`rounded-[var(--rl-radius-sm)] px-3 py-1.5 text-[12px] font-semibold transition-colors cursor-pointer ${
                  active
                    ? "bg-[var(--rl-black)] text-white"
                    : "bg-[var(--rl-bg)] text-[var(--rl-text-strong)] hover:bg-[var(--rl-border)]/40"
                }`}
              >
                {SLOT_META[slot].label}
                {doc ? ` (${doc.page_count}p)` : " (Empty)"}
              </button>
            );
          })}
        </div>
        {session.documents[selectedSlot] && (
          <Button
            size="sm"
            variant="secondary"
            icon={<Eye size={13} weight="bold" />}
            onClick={() => onInspectPage(selectedSlot, 1)}
          >
            Show PDF Side-by-Side
          </Button>
        )}
      </div>

      <DocumentSlotColumn
        slot={selectedSlot}
        document={session.documents[selectedSlot]}
        uploading={uploadingSlot === selectedSlot}
        extractingRequest={extractingSlot === selectedSlot}
        removing={removingSlot === selectedSlot}
        isInspected={inspectedSlot === selectedSlot}
        highlightedLabel={focusedLabel}
        sectionCollapsed={sectionCollapsed}
        onToggleSection={onToggleSection}
        onUploadFile={onUploadFile}
        onTriggerExtract={onTriggerExtract}
        onRemoveDocument={onRemoveDocument}
        onInspectPage={onInspectPage}
      />
    </div>
  );
}
