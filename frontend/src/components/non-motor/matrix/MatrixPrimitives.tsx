"use client";

import type { ReactNode } from "react";
import { ArrowsLeftRight, CaretDown, CaretRight, Check, Info, Minus, Plus, Warning, X } from "@phosphor-icons/react";
import type {
  NonMotorMatrixDisplayMode,
  NonMotorPdfInspectOptions,
  NonMotorSlotKey,
} from "../types";
import type { MatrixCellStatus } from "./matrix-cell-status";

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
  boxes?: Array<{ x0: number; y0: number; x1: number; y1: number }> | null;
  hasDoc: boolean;
  status: MatrixCellStatus;
  statusReason?: string | null;
};

function renderQuickSymbol(status: MatrixCellStatus) {
  if (status === "match") {
    return (
      <span
        data-testid="nm-cell-status-match"
        aria-label="Matched"
        className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-[#a7f3d0] bg-[#ecfdf5] text-[#15803d]"
      >
        <Check size={14} weight="bold" />
      </span>
    );
  }
  if (status === "mismatch") {
    return (
      <span
        data-testid="nm-cell-status-mismatch"
        aria-label="Mismatch"
        className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-[#fecaca] bg-[#fef2f2] text-[#dc2626]"
      >
        <X size={14} weight="bold" />
      </span>
    );
  }
  if (status === "missing") {
    return (
      <span
        data-testid="nm-cell-status-missing"
        aria-label="Missing / Not printed"
        className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-[#cbd5e1] bg-[#f8fafc] text-[#475569]"
      >
        <Minus size={14} weight="bold" />
      </span>
    );
  }
  if (status === "added") {
    return (
      <span
        data-testid="nm-cell-status-added"
        aria-label="Added in renewal"
        className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-[#bfdbfe] bg-[#eff6ff] text-[#1d4ed8]"
      >
        <Plus size={14} weight="bold" />
      </span>
    );
  }
  if (status === "expected_diff") {
    return (
      <span
        data-testid="nm-cell-status-expected_diff"
        aria-label="Expected to differ"
        className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-[var(--rl-border)] bg-[#f4f4f5] text-[#52525b]"
      >
        <ArrowsLeftRight size={13} weight="bold" />
      </span>
    );
  }
  if (status === "review") {
    return (
      <span
        data-testid="nm-cell-status-review"
        aria-label="Minor Review"
        className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-[#fde68a] bg-[#fffbeb] text-[#b45309]"
      >
        <Warning size={14} weight="bold" />
      </span>
    );
  }
  if (status === "info") {
    return (
      <span
        data-testid="nm-cell-status-info"
        aria-label="Info only"
        className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-[var(--rl-border)] bg-[#f8f9fa] text-[#64748b]"
      >
        <Info size={13} weight="bold" />
      </span>
    );
  }
  return <span className="text-[12px] text-[var(--rl-text-muted)]">—</span>;
}

function getValueCellStyle(status: MatrixCellStatus) {
  if (status === "match") {
    return { cellBg: "bg-[#ecfdf5]/75 hover:bg-[#d1fae5]/75", textClass: "text-[#166534]", testId: "nm-cell-value-match" };
  }
  if (status === "mismatch") {
    return { cellBg: "bg-[#fef2f2]/85 hover:bg-[#fee2e2]/85", textClass: "text-[#b91c1c] font-semibold", testId: "nm-cell-value-mismatch" };
  }
  if (status === "missing") {
    return { cellBg: "bg-[#f8fafc] hover:bg-[#f1f5f9]", textClass: "text-[#475569] italic", testId: "nm-cell-value-missing" };
  }
  if (status === "added") {
    return { cellBg: "bg-[#eff6ff]/80 hover:bg-[#dbeafe]/80", textClass: "text-[#1e40af] font-medium", testId: "nm-cell-value-added" };
  }
  if (status === "expected_diff") {
    return { cellBg: "bg-[#fafafa] hover:bg-[#f4f4f5]", textClass: "text-[#52525b]", testId: "nm-cell-value-expected_diff" };
  }
  if (status === "review") {
    return { cellBg: "bg-[#fffbeb]/85 hover:bg-[#fef3c7]/85", textClass: "text-[#92400e]", testId: "nm-cell-value-review" };
  }
  if (status === "info") {
    return { cellBg: "bg-[#fafafa] hover:bg-[#f4f4f5]", textClass: "text-[#64748b]", testId: "nm-cell-value-info" };
  }
  return { cellBg: "bg-white hover:bg-[#f5f5f7]/70", textClass: "text-[var(--rl-text-strong)]", testId: undefined };
}

export function MatrixRow({
  dataRowKey,
  label,
  subLabel,
  gridTemplateColumns,
  cells,
  displayMode = "check",
  isMaterial = false,
  semanticVerdict,
  semanticReason,
  mono = false,
  highlighted = false,
  rowActions,
  onInspectPage,
}: {
  dataRowKey?: string;
  label: string;
  subLabel?: string | null;
  gridTemplateColumns: string;
  cells: MatrixRowCell[];
  displayMode?: NonMotorMatrixDisplayMode;
  isMaterial?: boolean;
  semanticVerdict?: string | null;
  semanticReason?: string | null;
  mono?: boolean;
  highlighted?: boolean;
  rowActions?: ReactNode;
  onInspectPage: (slot: NonMotorSlotKey, page?: number, opts?: NonMotorPdfInspectOptions) => void;
}) {
  const hasMismatch = isMaterial || cells.some((c) => c.status === "mismatch");
  const hasReview = !hasMismatch && (semanticVerdict === "minor_wording" || cells.some((c) => c.status === "review"));
  const edgeClass = hasMismatch
    ? "border-l-2 border-l-[var(--rl-red)]"
    : hasReview
      ? "border-l-2 border-l-amber-500"
      : "border-l-2 border-l-transparent";

  const baseCell = cells.find((c) => c.slot === "existing_policy") || cells[0];
  const counterparts = Object.fromEntries(
    cells.map((c) => [
      c.slot,
      {
        page: c.page ?? null,
        query: c.query || c.fallbackQuery || null,
        fallbackQuery: c.fallbackQuery || null,
        boxes: c.boxes ?? null,
        tone: (c.status === "mismatch" ? "diff" : c.status === "review" ? "review" : c.status === "match" ? "match" : "info") as NonMotorPdfInspectOptions["tone"],
      },
    ]),
  );

  const inspectCell = (cell: MatrixRowCell) => {
    onInspectPage(cell.slot, cell.page || 1, {
      query: cell.query || cell.fallbackQuery || null,
      fallbackQuery: cell.fallbackQuery || null,
      boxes: cell.boxes ?? null,
      label,
      tone: cell.status === "mismatch" ? "diff" : cell.status === "review" ? "review" : cell.status === "match" ? "match" : "info",
      baselinePage: baseCell?.page ?? null,
      baselineQuery: baseCell?.query || baseCell?.fallbackQuery || null,
      baselineFallbackQuery: baseCell?.fallbackQuery || null,
      baselineBoxes: baseCell?.boxes ?? null,
      counterparts,
    });
  };

  return (
    <div
      data-row-key={dataRowKey}
      style={{ gridTemplateColumns }}
      className={`group grid scroll-mt-[84px] border-b border-[var(--rl-border)] ${edgeClass} ${
        highlighted ? "bg-[#fffbeb]/70 ring-1 ring-inset ring-amber-400/60" : "bg-white hover:bg-[#fafafa]"
      } transition-colors`}
    >
      <div className="px-2.5 py-2 flex flex-col justify-center gap-1 min-w-0">
        <div className="min-w-0">
          <div className="flex items-start gap-1.5 text-[12px] font-medium text-[var(--rl-text-muted)] leading-snug">
            {hasMismatch && <span className="mt-1.5 h-1.5 w-1.5 bg-[var(--rl-red)] shrink-0" aria-hidden="true" />}
            {!hasMismatch && hasReview && <span className="mt-1.5 h-1.5 w-1.5 bg-[#f59e0b] shrink-0" aria-hidden="true" />}
            <span className={`min-w-0 break-words ${hasMismatch || hasReview ? "text-[var(--rl-text-strong)] font-semibold" : ""}`}>{label}</span>
          </div>
          {subLabel && (
            <div className="mt-0.5 font-mono text-[10px] text-[var(--rl-text-muted)] truncate">{subLabel}</div>
          )}
        </div>
        {(hasReview || rowActions) && (
          <div className="flex flex-wrap items-center gap-1">
            {hasReview && (
              <span title={semanticReason || "Minor wording nuance — review recommended"} className="text-amber-600 shrink-0">
                <Info size={12} weight="regular" />
              </span>
            )}
            {rowActions && (
              <div className={subLabel ? "opacity-100" : "opacity-65 group-hover:opacity-100 focus-within:opacity-100 transition-opacity"}>
                {rowActions}
              </div>
            )}
          </div>
        )}
      </div>

      {cells.map((cell) => {
        const clickable = cell.hasDoc && (Boolean(cell.page) || Boolean(cell.query || cell.fallbackQuery) || cell.slot !== "existing_policy");
        const isBaseline = cell.slot === "existing_policy" || cell.status === "baseline";

        if (!isBaseline && displayMode === "check") {
          const tip = [cell.statusReason, clickable ? "Click to compare in PDF" : null].filter(Boolean).join(" · ");
          const showDiffPreview = cell.status === "mismatch" || cell.status === "review" || cell.status === "added";
          const previewText =
            showDiffPreview
              ? (cell.subText && cell.subText.trim()
                  ? cell.subText
                  : typeof cell.value === "string" && cell.value.trim()
                    ? cell.value
                    : null)
              : null;
          return (
            <div
              key={cell.slot}
              role={clickable ? "button" : undefined}
              tabIndex={clickable ? 0 : undefined}
              onClick={clickable ? () => inspectCell(cell) : undefined}
              onKeyDown={clickable ? (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); inspectCell(cell); } } : undefined}
              title={tip || undefined}
              className={`px-2 py-2 border-l border-[var(--rl-border)]/70 flex items-center justify-center gap-1.5 min-w-0 ${
                clickable ? "cursor-pointer hover:bg-[#f5f5f7] focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[var(--rl-red)]/50" : ""
              }`}
            >
              {renderQuickSymbol(cell.status)}
              {previewText && (
                <span
                  className={`truncate text-[10.5px] font-mono tabular-nums max-w-[110px] ${
                    cell.status === "mismatch"
                      ? "font-semibold text-[#b91c1c]"
                      : cell.status === "review"
                        ? "font-medium text-[#92400e]"
                        : "font-medium text-[#1e40af]"
                  }`}
                >
                  {previewText}
                </span>
              )}
            </div>
          );
        }

        const valStyle = isBaseline
          ? { cellBg: "bg-white hover:bg-[#f5f5f7]/70", textClass: "text-[var(--rl-text-strong)]", testId: undefined }
          : getValueCellStyle(cell.status);

        return (
          <div
            key={cell.slot}
            data-testid={valStyle.testId}
            role={clickable ? "button" : undefined}
            tabIndex={clickable ? 0 : undefined}
            onClick={clickable ? () => inspectCell(cell) : undefined}
            onKeyDown={clickable ? (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); inspectCell(cell); } } : undefined}
            title={clickable ? [cell.statusReason, `Inspect ${label} in PDF`].filter(Boolean).join(" · ") : undefined}
            className={`px-3.5 py-2.5 border-l border-[var(--rl-border)]/70 min-w-0 transition-colors ${valStyle.cellBg} ${
              clickable ? "cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[var(--rl-red)]/50" : ""
            }`}
          >
            <div className="flex items-start justify-between gap-2">
              <div
                className={`min-w-0 text-[13px] leading-[1.45] break-words ${valStyle.textClass} ${
                  mono ? "font-mono tabular-nums" : ""
                }`}
              >
                {cell.value || <span className="text-[var(--rl-text-muted)]">—</span>}
              </div>
              <CitationBadge page={cell.page} onClick={() => inspectCell(cell)} />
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
