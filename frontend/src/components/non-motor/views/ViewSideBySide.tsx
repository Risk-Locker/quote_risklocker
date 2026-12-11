"use client";

import { useState } from "react";
import { Eye } from "@phosphor-icons/react";
import { DocumentSlotColumn } from "../DocumentSlotColumn";
import { SLOT_META, SLOT_ORDER, type WorkspaceLayoutProps } from "../types";

export function ViewSideBySide({
  session,
  visibleSlots,
  sectionCollapsed,
  uploadingSlot,
  extractingSlot,
  removingSlot,
  inspectedSlot,
  focusedLabel,
  onToggleSection,
  onToggleSlot,
  onUploadFile,
  onTriggerExtract,
  onRemoveDocument,
  onInspectPage,
}: WorkspaceLayoutProps) {
  const [hoveredLabel, setHoveredLabel] = useState<string | null>(null);
  const shownSlots = visibleSlots.length > 0 ? visibleSlots : SLOT_ORDER;
  const hiddenSlots = SLOT_ORDER.filter((s) => !shownSlots.includes(s));

  const gridColsClass =
    shownSlots.length === 1
      ? "grid-cols-1"
      : shownSlots.length === 2
        ? "grid-cols-1 lg:grid-cols-2"
        : "grid-cols-1 lg:grid-cols-3";

  return (
    <div className="space-y-3">
      {hiddenSlots.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 rounded-[var(--rl-radius-sm)] border border-dashed border-[var(--rl-border)] bg-[var(--rl-surface)] px-3 py-1.5 text-[11.5px] text-[var(--rl-text-muted)]">
          <span>Hidden columns:</span>
          {hiddenSlots.map((slot) => (
            <button
              key={slot}
              type="button"
              onClick={() => onToggleSlot(slot)}
              className="inline-flex items-center gap-1 rounded border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2 py-0.5 text-[11px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer"
            >
              <Eye size={11} weight="bold" />
              Show {SLOT_META[slot].shortLabel}
            </button>
          ))}
        </div>
      )}

      <div className={`grid ${gridColsClass} gap-3.5 items-start`}>
        {shownSlots.map((slot) => (
          <DocumentSlotColumn
            key={slot}
            slot={slot}
            document={session.documents[slot]}
            uploading={uploadingSlot === slot}
            extractingRequest={extractingSlot === slot}
            removing={removingSlot === slot}
            isInspected={inspectedSlot === slot}
            highlightedLabel={hoveredLabel || focusedLabel}
            sectionCollapsed={sectionCollapsed}
            onToggleSection={onToggleSection}
            onHideSlot={shownSlots.length > 1 ? () => onToggleSlot(slot) : undefined}
            onHoverLabel={setHoveredLabel}
            onUploadFile={onUploadFile}
            onTriggerExtract={onTriggerExtract}
            onRemoveDocument={onRemoveDocument}
            onInspectPage={onInspectPage}
          />
        ))}
      </div>
    </div>
  );
}
