"use client";

import React from "react";
import Link from "next/link";
import type { Route } from "next";
import { ClockCounterClockwise, Columns, PencilSimple } from "@phosphor-icons/react";
import type { TenureRow } from "../types";

interface RowActionsCellProps {
  tenure: TenureRow;
  isCompact: boolean;
  onOpenDrawer: (tenureId: string) => void;
  onOpenEditModal: (tenure: TenureRow) => void;
}

const SECONDARY_ACTION =
  "inline-flex w-full items-center justify-center gap-1 rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white text-neutral-700 hover:border-[#1b1717] hover:text-[#1b1717] transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#1b1717]/30";

/** Single compact vertical-stack action column: Compare, Logs, Edit. */
export function RowActionsCell({ tenure, isCompact, onOpenDrawer, onOpenEditModal }: RowActionsCellProps) {
  const size = isCompact ? "h-5 px-1.5 text-[10.5px] font-semibold" : "h-6 px-2 text-[11px] font-semibold";
  const iconCls = isCompact ? "w-3 h-3 shrink-0" : "w-3.5 h-3.5 shrink-0";
  return (
    <div className="flex flex-col items-stretch gap-1 w-full">
      <Link
        href={`/comparison?tenure_id=${tenure.id}` as Route}
        target="_blank"
        rel="noopener noreferrer"
        className={`inline-flex w-full items-center justify-center gap-1 rounded-[var(--rl-radius-sm)] bg-[#1b1717] hover:bg-black text-white font-bold transition-colors ${size}`}
        title="Open Marketing Comparison for this vehicle (new tab)"
        aria-label="Open Marketing Comparison for this vehicle"
      >
        <Columns className={iconCls} />
        <span>Compare</span>
      </Link>
      <button
        type="button"
        onClick={() => onOpenDrawer(tenure.id)}
        className={`${SECONDARY_ACTION} ${size}`}
        title="Open activity timeline & logs"
        aria-label="Open activity timeline and logs"
      >
        <ClockCounterClockwise className={iconCls} />
        <span>Logs</span>
      </button>
      <button
        type="button"
        onClick={() => onOpenEditModal(tenure)}
        className={`${SECONDARY_ACTION} ${size}`}
        title="Edit customer, plate & vehicle details"
        aria-label="Edit customer, plate and vehicle details"
      >
        <PencilSimple className={iconCls} />
        <span>Edit</span>
      </button>
    </div>
  );
}
