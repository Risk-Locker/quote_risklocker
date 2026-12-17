"use client";

import type { ReactNode } from "react";
import { CaretDown, CaretRight, Info } from "@phosphor-icons/react";
import type { NonMotorPdfInspectOptions, NonMotorSlotKey } from "../types";

export function CitationBadge({
  page,
  onClick,
}: {
  page?: number | null;
  onClick: () => void;
}) {
  if (!page || !Number.isInteger(page) || page < 1) return null;
  return (
    <button
      type="button"
      onClick={(e) => {
        e.stopPropagation();
        onClick();
      }}
      title={`Jump to physical page ${page} & highlight line`}
      className="inline-flex items-center rounded-[4px] border border-[var(--rl-border)] bg-white px-1 py-0.2 font-mono text-[10px] font-medium text-[var(--rl-text-muted)] hover:border-[var(--rl-black)] hover:text-[var(--rl-text-strong)] hover:bg-[var(--rl-bg)] transition-colors cursor-pointer shrink-0 tabular-nums"
    >
      p.{page}
    </button>
  );
}

export function MatrixSectionBar({
  sectionKey,
  title,
  count,
  diffCount = 0,
  open,
  onToggle,
}: {
  sectionKey: string;
  title: string;
  count?: number;
  diffCount?: number;
  open: boolean;
  onToggle: (k: string) => void;
}) {
  return (
    <button
      type="button"
      onClick={() => onToggle(sectionKey)}
      aria-expanded={open}
      className="w-full flex items-center justify-between gap-3 border-b border-[var(--rl-border)] bg-[#f8f9fa] px-4 py-2 text-left hover:bg-[#f0f1f4] transition-colors cursor-pointer"
    >
      <div className="flex items-center gap-2 min-w-0">
        {open ? (
          <CaretDown size={12} weight="bold" className="text-[var(--rl-text-muted)] shrink-0" />
        ) : (
          <CaretRight size={12} weight="bold" className="text-[var(--rl-text-muted)] shrink-0" />
        )}
        <span className="text-[11.5px] font-bold uppercase tracking-[0.06em] text-[var(--rl-text-strong)] truncate">
          {title}
        </span>
      </div>
      <div className="flex items-center gap-1.5 shrink-0 tabular-nums">
        {diffCount > 0 && (
          <span className="rounded-[4px] border border-[var(--rl-red)]/35 bg-white px-1.5 py-0.5 font-mono text-[10px] font-bold text-[var(--rl-red)]">
            {diffCount} diff{diffCount === 1 ? "" : "s"}
          </span>
        )}
        {typeof count === "number" && (
          <span className="rounded-[4px] border border-[var(--rl-border)] bg-white px-1.5 py-0.5 font-mono text-[10.5px] font-medium text-[var(--rl-text-muted)]">
            {count}
          </span>
        )}
      </div>
    </button>
  );
}

export type MatrixRowCell = {
  slot: NonMotorSlotKey;
  value: ReactNode;
  subText?: string | null;
  subTone?: "danger" | "muted";
  page?: number | null;
  query?: string | null;
  fallbackQuery?: string | null;
  hasDoc: boolean;
};

export function MatrixRow({
  label,
  subLabel,
  gridTemplateColumns,
  cells,
  isMaterial = false,
  semanticVerdict,
  semanticReason,
  mono = false,
  highlighted = false,
  onInspectPage,
}: {
  label: string;
  subLabel?: string | null;
  gridTemplateColumns: string;
  cells: MatrixRowCell[];
  isMaterial?: boolean;
  semanticVerdict?: string | null;
  semanticReason?: string | null;
  mono?: boolean;
  highlighted?: boolean;
  onInspectPage: (slot: NonMotorSlotKey, page?: number, opts?: NonMotorPdfInspectOptions) => void;
}) {
  const isMinor = semanticVerdict === "minor_wording";
  const edgeClass = isMaterial ? "border-l-2 border-l-[var(--rl-red)]" : "border-l-2 border-l-transparent";

  return (
    <div
      style={{ gridTemplateColumns }}
      className={`grid border-b border-[var(--rl-border)] ${edgeClass} ${
        highlighted ? "bg-[#f4f5f7]" : "bg-white hover:bg-[#fafafa]"
      } transition-colors`}
    >
      <div className="px-4 py-2.5 flex items-start justify-between gap-2 min-w-0">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 text-[12px] font-medium text-[var(--rl-text-muted)] leading-snug">
            {isMaterial && <span className="h-1.5 w-1.5 bg-[var(--rl-red)] shrink-0" aria-hidden="true" />}
            <span className={isMaterial ? "text-[var(--rl-text-strong)] font-semibold" : ""}>{label}</span>
          </div>
          {subLabel && (
            <div className="mt-0.5 font-mono text-[10px] text-[var(--rl-text-muted)] truncate">{subLabel}</div>
          )}
        </div>
        {isMinor && (
          <span title={semanticReason || "Minor wording nuance — equivalent coverage"} className="text-[var(--rl-text-muted)] shrink-0 mt-0.5">
            <Info size={13} weight="regular" />
          </span>
        )}
      </div>

      {cells.map((cell) => {
        const clickable = cell.hasDoc && (Boolean(cell.page) || Boolean(cell.query || cell.fallbackQuery));
        return (
          <div
            key={cell.slot}
            onClick={
              clickable
                ? () =>
                    onInspectPage(cell.slot, cell.page || 1, {
                      query: cell.query || cell.fallbackQuery || null,
                      fallbackQuery: cell.fallbackQuery || null,
                      label,
                      tone: isMaterial ? "diff" : "match",
                    })
                : undefined
            }
            title={clickable ? `Inspect ${label} in PDF` : undefined}
            className={`px-4 py-2.5 border-l border-[var(--rl-border)]/70 min-w-0 ${
              clickable ? "cursor-pointer hover:bg-[#f5f5f7]/70" : ""
            }`}
          >
            <div className="flex items-start justify-between gap-2">
              <div
                className={`min-w-0 text-[13px] leading-[1.45] text-[var(--rl-text-strong)] break-words ${
                  mono ? "font-mono font-medium tabular-nums" : ""
                }`}
              >
                {cell.value || <span className="text-[var(--rl-text-muted)]">—</span>}
              </div>
              <CitationBadge
                page={cell.page}
                onClick={() =>
                  onInspectPage(cell.slot, cell.page || 1, {
                    query: cell.query || cell.fallbackQuery || null,
                    fallbackQuery: cell.fallbackQuery || null,
                    label,
                    tone: isMaterial ? "diff" : "match",
                  })
                }
              />
            </div>
            {cell.subText && (
              <div
                className={`mt-0.5 font-mono text-[10.5px] tabular-nums ${
                  cell.subTone === "danger" ? "font-semibold text-[var(--rl-red)]" : "text-[var(--rl-text-muted)]"
                }`}
              >
                {cell.subText}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
