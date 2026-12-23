"use client";

import React from "react";
import {
  CloudArrowUp,
  FilePlus,
  Trash,
  UserCircle,
} from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import type { QuoteStaffOption, QuoteTaskItem } from "@/components/tenures/types";
import { InsurerRemarkControl } from "./InsurerRemarkControl";

export interface YetToUploadQuoteCardProps {
  task: QuoteTaskItem;
  staffOptions: QuoteStaffOption[];
  isReadOnly?: boolean;
  busy?: boolean;
  gridRowSpanStyle?: React.CSSProperties;
  onUploadPdf: (task: QuoteTaskItem) => void;
  onManualEntry: (task: QuoteTaskItem) => void;
  onReassignStaff: (companyId: string, userId: string | null) => Promise<void>;
  onSaveRemark?: (companyId: string, remark: string | null) => Promise<void>;
  onSkipTask: (companyId: string) => Promise<void>;
}

export function YetToUploadQuoteCard({
  task,
  staffOptions,
  isReadOnly = false,
  busy = false,
  gridRowSpanStyle,
  onUploadPdf,
  onManualEntry,
  onReassignStaff,
  onSaveRemark,
  onSkipTask,
}: YetToUploadQuoteCardProps) {
  return (
    <div
      style={gridRowSpanStyle}
      className="w-[264px] shrink-0 rounded-2xl border border-dashed border-[#cfd0d7] bg-[#fafafa]/90 flex flex-col justify-between overflow-hidden no-print print:hidden"
    >
      <div>
        {/* Equal Height Top Slot matching UnderwriterQuoteCard */}
        <div className="h-8 bg-amber-50/75 border-b border-dashed border-amber-200 px-3 flex items-center justify-between">
          <span className="text-[10.5px] font-bold uppercase tracking-wider text-amber-800">
            Yet to Upload
          </span>
          <span className="rounded bg-white border border-amber-200 px-1.5 py-0.5 text-[9.5px] font-semibold text-amber-900">
            {task.source === "custom" ? "Custom" : task.source === "suggested" ? "Suggested" : "Template"}
          </span>
        </div>

        {/* Insurer Header */}
        <div className="p-4 border-b border-dashed border-[#e5e5ea] bg-white/70 space-y-2">
          <div>
            <h3
              className="font-bold text-sm text-[#1b1717] uppercase tracking-tight truncate"
              title={task.company_name}
            >
              {task.short_name || task.company_name}
            </h3>
            <p className="text-[10.5px] text-[#6e6e73] mt-0.5 truncate" title={task.company_name}>
              {task.company_name}
            </p>
          </div>

          {onSaveRemark && (
            <InsurerRemarkControl
              remark={task.remark}
              updatedByName={task.remark_updated_by_name}
              updatedAt={task.remark_updated_at}
              isReadOnly={isReadOnly}
              busy={busy}
              onSave={(nextRemark) => onSaveRemark(task.company_id, nextRemark)}
            />
          )}

          <div className="space-y-1 pt-1">
            <label className="flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-[#6e6e73]">
              <UserCircle size={12} weight="bold" />
              <span>Assigned Staff (PIC)</span>
            </label>
            <select
              disabled={isReadOnly || busy}
              value={task.assigned_user_id || ""}
              onChange={(e) => {
                void onReassignStaff(task.company_id, e.target.value || null);
              }}
              className="w-full rounded-lg border border-[#e5e5ea] bg-white px-2.5 py-1.5 text-xs font-medium text-[#1b1717] focus:outline-none focus:ring-1 focus:ring-[#1b1717] disabled:opacity-60"
            >
              <option value="">Unassigned (Any Staff)</option>
              {staffOptions.map((st) => (
                <option key={st.id} value={st.id}>
                  {st.name}
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Helpful non-blocking message */}
        <div className="p-4 space-y-3 text-xs text-[#6e6e73]">
          <div className="rounded-xl border border-[#e5e5ea] bg-white p-3 space-y-1.5">
            <div className="font-semibold text-[#1b1717] text-[11.5px]">
              Upload {task.short_name || task.company_name} Quote
            </div>
            <p className="text-[11px] leading-relaxed text-[#6e6e73]">
              {task.source === "suggested"
                ? `Empty placeholder column for ${task.short_name || task.company_name}. Upload the quote PDF or enter figures manually below — once uploaded, the quote card replaces this slot automatically.`
                : `Required by your renewal/new quote template. Non-blocking: any teammate can upload or fill this slot, and the quote card will appear here automatically.`}
            </p>
          </div>
        </div>
      </div>

      {/* Bottom Action Footer */}
      {!isReadOnly && (
        <div className="p-3.5 border-t border-dashed border-[#e5e5ea] bg-[#f5f5f7]/70 space-y-2">
          <Button
            type="button"
            variant="primary"
            size="sm"
            disabled={busy}
            onClick={() => onUploadPdf(task)}
            icon={<CloudArrowUp size={15} weight="bold" />}
            className="w-full text-xs bg-[#1b1717] hover:bg-black text-white"
          >
            Upload Quote PDF
          </Button>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={busy}
            onClick={() => onManualEntry(task)}
            icon={<FilePlus size={14} weight="bold" />}
            className="w-full text-xs"
          >
            Manual Entry
          </Button>
          <button
            type="button"
            disabled={busy}
            onClick={() => void onSkipTask(task.company_id)}
            className="w-full pt-1 flex items-center justify-center gap-1 text-[11px] font-medium text-[#6e6e73] hover:text-rose-600 cursor-pointer disabled:opacity-50"
          >
            <Trash size={12} />
            <span>Skip / Remove Slot</span>
          </button>
        </div>
      )}
    </div>
  );
}
