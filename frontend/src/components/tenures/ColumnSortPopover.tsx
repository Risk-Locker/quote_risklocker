"use client";

import React, { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ArrowCounterClockwise, CaretDown } from "@phosphor-icons/react";
import type { LedgerSortColumn } from "./types";

export interface SortOption {
  key: LedgerSortColumn;
  label: string;
  shortBadge: string;
  ascLabel: string;
  descLabel: string;
  defaultDir: "asc" | "desc";
}

interface ColumnSortHeaderProps {
  label: string;
  options: SortOption[];
  sortBy: LedgerSortColumn;
  sortDir: "asc" | "desc";
  onSelectSort: (column: LedgerSortColumn, dir?: "asc" | "desc") => void;
  onResetSort?: () => void;
  align?: "left" | "center" | "right";
  compact?: boolean;
  title?: string;
}

export function ColumnSortHeader({
  label,
  options,
  sortBy,
  sortDir,
  onSelectSort,
  onResetSort,
  align = "left",
  compact = false,
  title,
}: ColumnSortHeaderProps) {
  const [open, setOpen] = useState(false);
  const [coords, setCoords] = useState<{ top: number; left: number }>({ top: 0, left: 0 });
  const triggerRef = useRef<HTMLButtonElement>(null);
  const popoverRef = useRef<HTMLDivElement>(null);

  const activeOption = options.find((opt) => opt.key === sortBy) ?? null;
  const isDefaultSort = sortBy === "last_activity" && sortDir === "desc";
  const singleOpt = options.length === 1 ? options[0] : null;

  const updatePosition = () => {
    const el = triggerRef.current;
    if (!el || typeof window === "undefined") return;
    const rect = el.getBoundingClientRect();
    const popWidth = 236;
    const clampedLeft = Math.max(
      12,
      Math.min(
        align === "right" ? rect.right - popWidth : rect.left,
        window.innerWidth - popWidth - 12,
      ),
    );
    const popHeight = Math.min(320, 48 + options.length * 36 + (onResetSort ? 38 : 0));
    const clampedTop =
      rect.bottom + 6 + popHeight > window.innerHeight - 12
        ? Math.max(12, rect.top - popHeight - 6)
        : rect.bottom + 6;
    setCoords({ top: clampedTop, left: clampedLeft });
  };

  useEffect(() => {
    if (!open) return;
    updatePosition();

    const handleOutside = (e: MouseEvent) => {
      const target = e.target as Node;
      if (
        triggerRef.current?.contains(target) ||
        popoverRef.current?.contains(target)
      ) {
        return;
      }
      setOpen(false);
    };
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    const handleScroll = (e: Event) => {
      if (popoverRef.current && popoverRef.current.contains(e.target as Node)) return;
      setOpen(false);
    };

    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleKey);
    window.addEventListener("scroll", handleScroll, true);
    window.addEventListener("resize", updatePosition);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleKey);
      window.removeEventListener("scroll", handleScroll, true);
      window.removeEventListener("resize", updatePosition);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const handleTriggerClick = () => {
    if (singleOpt) {
      if (sortBy === singleOpt.key) {
        onSelectSort(singleOpt.key, sortDir === "asc" ? "desc" : "asc");
      } else {
        onSelectSort(singleOpt.key, singleOpt.defaultDir);
      }
      return;
    }
    setOpen((prev) => !prev);
  };

  const activeDirLabel = activeOption
    ? sortDir === "asc"
      ? activeOption.ascLabel
      : activeOption.descLabel
    : "";

  const justifyClass =
    align === "center"
      ? "justify-center"
      : align === "right"
        ? "justify-end"
        : "justify-start";

  const clickHint = singleOpt
    ? sortBy === singleOpt.key
      ? `${singleOpt.label} (${sortDir === "asc" ? singleOpt.ascLabel : singleOpt.descLabel}) — click to flip`
      : `Click to sort by ${singleOpt.label}`
    : title || `Choose sort field for ${label}`;

  return (
    <div className={`inline-flex items-center ${justifyClass} w-full`}>
      <button
        ref={triggerRef}
        type="button"
        onClick={handleTriggerClick}
        title={clickHint}
        aria-expanded={singleOpt ? undefined : open}
        aria-haspopup={singleOpt ? undefined : "menu"}
        className={`inline-flex flex-wrap items-center ${justifyClass} gap-1 rounded-[var(--rl-radius-sm)] transition-colors cursor-pointer select-none group whitespace-normal leading-tight ${
          compact ? "px-1 py-0.5" : "px-1 py-0.5 -mx-1"
        } ${
          activeOption
            ? "text-neutral-950 font-extrabold bg-neutral-200/65 hover:bg-neutral-200"
            : "text-neutral-600 hover:text-black hover:bg-neutral-200/40"
        }`}
      >
        <span className="truncate max-w-full">{label}</span>
        {activeOption ? (
          <span className="inline-flex items-center gap-0.5 px-1.5 py-0.2 rounded bg-[#1b1717] text-white text-[9px] font-bold tracking-normal normal-case shrink-0 whitespace-nowrap">
            {options.length > 1 ? `${activeOption.shortBadge} · ` : ""}
            {sortDir === "asc" ? "▲" : "▼"} {activeDirLabel}
          </span>
        ) : (
          <span className="inline-flex items-center text-[10px] text-neutral-400 group-hover:text-neutral-700 shrink-0">
            {options.length > 1 ? <CaretDown size={10} weight="bold" /> : "⇅"}
          </span>
        )}
      </button>

      {open &&
        !singleOpt &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            ref={popoverRef}
            role="menu"
            style={{ top: `${coords.top}px`, left: `${coords.left}px`, width: "236px" }}
            className="fixed z-50 rounded-[var(--rl-radius)] border border-neutral-200 bg-white shadow-xl p-1.5 text-xs normal-case tracking-normal font-normal text-neutral-800"
          >
            <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-neutral-400 border-b border-neutral-100 mb-1">
              Sort {label}
            </div>

            <div className="space-y-0.5">
              {options.map((opt) => {
                const isOptActive = sortBy === opt.key;
                return (
                  <button
                    key={opt.key}
                    type="button"
                    onClick={() => {
                      const nextDir = isOptActive
                        ? sortDir === "asc"
                          ? "desc"
                          : "asc"
                        : opt.defaultDir;
                      onSelectSort(opt.key, nextDir);
                      setOpen(false);
                    }}
                    className={`w-full flex items-center justify-between gap-2 rounded-[var(--rl-radius-sm)] px-2 py-1.5 text-left text-[11.5px] transition-colors cursor-pointer ${
                      isOptActive
                        ? "bg-[#1b1717] text-white font-semibold"
                        : "text-neutral-700 hover:bg-neutral-100 hover:text-neutral-950 font-medium"
                    }`}
                  >
                    <span className="truncate">{opt.label}</span>
                    <span
                      className={`text-[10px] font-mono shrink-0 ${
                        isOptActive ? "text-neutral-200" : "text-neutral-400"
                      }`}
                    >
                      {isOptActive
                        ? `${sortDir === "asc" ? `▲ ${opt.ascLabel}` : `▼ ${opt.descLabel}`}`
                        : opt.ascLabel}
                    </span>
                  </button>
                );
              })}
            </div>

            {onResetSort && !isDefaultSort && (
              <div className="mt-1.5 pt-1 border-t border-neutral-100">
                <button
                  type="button"
                  onClick={() => {
                    onResetSort();
                    setOpen(false);
                  }}
                  className="w-full flex items-center justify-center gap-1.5 px-2 py-1.5 rounded-[var(--rl-radius-sm)] text-[11px] font-semibold text-neutral-600 hover:text-neutral-950 hover:bg-neutral-100 transition-colors cursor-pointer"
                >
                  <ArrowCounterClockwise size={12} weight="bold" />
                  <span>Reset (Latest Activity)</span>
                </button>
              </div>
            )}
          </div>,
          document.body,
        )}
    </div>
  );
}
