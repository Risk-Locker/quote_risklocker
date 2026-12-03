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

  const updatePosition = () => {
    const el = triggerRef.current;
    if (!el || typeof window === "undefined") return;
    const rect = el.getBoundingClientRect();
    const popWidth = 264;
    const clampedLeft = Math.max(
      12,
      Math.min(
        align === "right" ? rect.right - popWidth : rect.left,
        window.innerWidth - popWidth - 12,
      ),
    );
    const popHeight = Math.min(340, 52 + options.length * 44 + (onResetSort ? 42 : 0));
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
    if (options.length === 1 && !open) {
      // Single-option column still opens popover on demand? No: if options.length === 1, keep popover if >1,
      // or for Policy Analysis sub-headers (1 option with distinct Red/Green labels), open popover so user sees clear labels.
    }
    setOpen((prev) => !prev);
  };

  const justifyClass =
    align === "center"
      ? "justify-center"
      : align === "right"
        ? "justify-end"
        : "justify-start";

  return (
    <div className={`inline-flex items-center ${justifyClass} w-full`}>
      <button
        ref={triggerRef}
        type="button"
        onClick={handleTriggerClick}
        title={title || `Choose sort option for ${label}`}
        aria-expanded={open}
        aria-haspopup="menu"
        className={`inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] transition-colors cursor-pointer select-none group ${
          compact ? "px-1 py-0.5" : "px-1 py-0.5 -mx-1"
        } ${
          activeOption
            ? "text-neutral-950 font-extrabold bg-neutral-200/60 hover:bg-neutral-200"
            : "text-neutral-600 hover:text-black hover:bg-neutral-200/40"
        }`}
      >
        <span className="truncate">{label}</span>
        {activeOption ? (
          <span className="inline-flex items-center gap-0.5 px-1 py-0.2 rounded bg-[#1b1717] text-white text-[9px] font-bold tracking-normal normal-case shrink-0">
            {options.length > 1 ? `${activeOption.shortBadge} ` : ""}
            {sortDir === "asc" ? "▲" : "▼"}
          </span>
        ) : (
          <span className="inline-flex items-center text-[10px] text-neutral-400 group-hover:text-neutral-700 shrink-0">
            {options.length > 1 ? <CaretDown size={10} weight="bold" /> : "⇅"}
          </span>
        )}
      </button>

      {open &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            ref={popoverRef}
            role="menu"
            style={{ top: `${coords.top}px`, left: `${coords.left}px`, width: "264px" }}
            className="fixed z-50 rounded-[var(--rl-radius)] border border-neutral-200 bg-white shadow-xl p-2 text-xs normal-case tracking-normal font-normal text-neutral-800"
          >
            <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-neutral-400 border-b border-neutral-100 mb-1.5 flex items-center justify-between">
              <span>Sort {label}</span>
              {activeOption && (
                <span className="text-[9.5px] font-semibold text-neutral-700 normal-case">
                  {activeOption.shortBadge} {sortDir === "asc" ? "▲" : "▼"}
                </span>
              )}
            </div>

            <div className="space-y-1.5">
              {options.map((opt) => {
                const isOptActive = sortBy === opt.key;
                const isAscActive = isOptActive && sortDir === "asc";
                const isDescActive = isOptActive && sortDir === "desc";

                return (
                  <div
                    key={opt.key}
                    className={`rounded-[var(--rl-radius-sm)] px-2 py-1.5 transition-colors ${
                      isOptActive ? "bg-neutral-100/90" : "hover:bg-neutral-50"
                    }`}
                  >
                    <div className="text-[11px] font-bold text-neutral-800 mb-1">
                      {opt.label}
                    </div>
                    <div className="grid grid-cols-2 gap-1">
                      <button
                        type="button"
                        onClick={() => {
                          onSelectSort(opt.key, "asc");
                          setOpen(false);
                        }}
                        className={`px-2 py-1 rounded-[var(--rl-radius-sm)] text-[10.5px] font-semibold border transition-all cursor-pointer truncate ${
                          isAscActive
                            ? "bg-[#1b1717] text-white border-[#1b1717] shadow-2xs"
                            : "bg-white text-neutral-700 border-neutral-200 hover:border-neutral-400 hover:text-black"
                        }`}
                      >
                        ▲ {opt.ascLabel}
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          onSelectSort(opt.key, "desc");
                          setOpen(false);
                        }}
                        className={`px-2 py-1 rounded-[var(--rl-radius-sm)] text-[10.5px] font-semibold border transition-all cursor-pointer truncate ${
                          isDescActive
                            ? "bg-[#1b1717] text-white border-[#1b1717] shadow-2xs"
                            : "bg-white text-neutral-700 border-neutral-200 hover:border-neutral-400 hover:text-black"
                        }`}
                      >
                        ▼ {opt.descLabel}
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>

            {onResetSort && !isDefaultSort && (
              <div className="mt-2 pt-1.5 border-t border-neutral-100">
                <button
                  type="button"
                  onClick={() => {
                    onResetSort();
                    setOpen(false);
                  }}
                  className="w-full flex items-center justify-center gap-1.5 px-2 py-1.5 rounded-[var(--rl-radius-sm)] text-[11px] font-semibold text-neutral-600 hover:text-neutral-950 hover:bg-neutral-100 transition-colors cursor-pointer"
                >
                  <ArrowCounterClockwise size={12} weight="bold" />
                  <span>Reset to Default (Latest Activity)</span>
                </button>
              </div>
            )}
          </div>,
          document.body,
        )}
    </div>
  );
}
