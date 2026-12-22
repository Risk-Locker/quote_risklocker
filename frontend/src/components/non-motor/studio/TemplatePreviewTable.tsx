"use client";

import { Check, Minus, Warning, X } from "@phosphor-icons/react";
import type { StudioInsuranceClass } from "./types";

export function TemplatePreviewTable({ cls }: { cls: StudioInsuranceClass }) {
  const activeSections = cls.sections.filter((s) => s.is_active);
  return (
    <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white overflow-hidden">
      <div className="grid grid-cols-[190px_1fr_92px_92px] border-b border-[var(--rl-border)] bg-[#f8f9fa] text-[10.5px] font-bold uppercase tracking-[0.06em] text-[var(--rl-text-muted)]">
        <div className="px-3.5 py-2">Field Name</div>
        <div className="px-3.5 py-2 border-l border-[var(--rl-border)]/70">Existing Policy</div>
        <div className="px-2 py-2 border-l border-[var(--rl-border)]/70 text-center">Quote</div>
        <div className="px-2 py-2 border-l border-[var(--rl-border)]/70 text-center">Renewal</div>
      </div>

      {activeSections.map((sec) => {
        const rows = sec.rows.filter((r) => r.is_active);
        if (!rows.length) return null;
        return (
          <div key={sec.id}>
            <div className="border-b border-[var(--rl-border)] bg-[#f4f5f7] px-3.5 py-1.5 text-[10.5px] font-bold uppercase tracking-[0.06em] text-[var(--rl-text-strong)]">
              {sec.title} ({rows.length})
              {sec.default_collapsed && <span className="ml-2 font-normal text-[var(--rl-text-muted)]">(collapsed by default)</span>}
            </div>
            {rows.map((r, idx) => (
              <div
                key={r.id}
                className="grid grid-cols-[190px_1fr_92px_92px] border-b border-[var(--rl-border)]/70 text-[12px] items-center"
              >
                <div className="px-3.5 py-2 font-medium text-[var(--rl-text-strong)] flex items-center gap-1.5 min-w-0">
                  {r.is_must_check && <span className="h-1.5 w-1.5 bg-[var(--rl-red)] shrink-0" title="Required for Green Light" />}
                  <span className="truncate">{r.label}</span>
                </div>
                <div className="px-3.5 py-2 border-l border-[var(--rl-border)]/70 text-[11.5px] text-[var(--rl-text-muted)] font-mono truncate">
                  {r.value_type === "money" ? "RM 0.00" : r.value_type === "date_period" ? "DD/MM/YYYY → DD/MM/YYYY" : "Sample text"}
                </div>
                <div className="px-2 py-2 border-l border-[var(--rl-border)]/70 flex justify-center">
                  {idx % 4 === 1 ? (
                    <span className="inline-flex h-6 w-6 items-center justify-center rounded-full border border-[#fecaca] bg-[#fef2f2] text-[#dc2626]"><X size={11} weight="bold" /></span>
                  ) : idx % 4 === 2 ? (
                    <span className="inline-flex h-6 w-6 items-center justify-center rounded-full border border-[#fde68a] bg-[#fffbeb] text-[#b45309]"><Warning size={11} weight="bold" /></span>
                  ) : r.hide_when_empty && idx % 4 === 3 ? (
                    <span className="inline-flex h-6 w-6 items-center justify-center rounded-full border border-[#e2e4ea] bg-[#f8f9fa] text-[#64748b]"><Minus size={11} weight="bold" /></span>
                  ) : (
                    <span className="inline-flex h-6 w-6 items-center justify-center rounded-full border border-[#a7f3d0] bg-[#ecfdf5] text-[#15803d]"><Check size={11} weight="bold" /></span>
                  )}
                </div>
                <div className="px-2 py-2 border-l border-[var(--rl-border)]/70 flex justify-center">
                  <span className="inline-flex h-6 w-6 items-center justify-center rounded-full border border-[#a7f3d0] bg-[#ecfdf5] text-[#15803d]"><Check size={11} weight="bold" /></span>
                </div>
              </div>
            ))}
          </div>
        );
      })}
    </div>
  );
}
