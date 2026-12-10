import type { LedgerDensity, LedgerOptionalColumn } from "./types";

/**
 * Single source of truth for /ledger column visibility and widths.
 * Both the <thead> (LedgerTable) and every row (TenureRow) resolve columns here,
 * so header and body cells can never drift out of alignment.
 */

/** Optional columns automatically collapsed in Compact mode (secondary metadata). */
const COMPACT_AUTO_HIDDEN: readonly LedgerOptionalColumn[] = ["created_at"];

export interface LedgerColumnLayout {
  isCompact: boolean;
  showPolicyAnalysis: boolean;
  showQuotes: boolean;
  showCreatedAt: boolean;
  /** Total rendered leaf column count (used for empty/loading colSpan). */
  columnCount: number;
  /** Number of top-level column groups currently visible. */
  visibleGroupCount: number;
  /** Optional columns hidden only because Compact mode is active. */
  compactCollapsed: LedgerOptionalColumn[];
  cellPadding: string;
  widths: {
    select: string;
    vehicle: string;
    subagent: string;
    coverage: string;
    stage: string;
    analysisSub: string;
    quotes: string;
    createdAt: string;
    actions: string;
  };
}

const COMPACT_WIDTHS: LedgerColumnLayout["widths"] = {
  select: "w-9 min-w-[36px] max-w-[36px]",
  vehicle: "min-w-[168px] max-w-[168px]",
  subagent: "min-w-[136px] max-w-[168px]",
  coverage: "min-w-[114px]",
  stage: "min-w-[185px]",
  analysisSub: "min-w-[50px] w-[54px]",
  quotes: "min-w-[160px] max-w-[160px]",
  createdAt: "min-w-[130px]",
  actions: "w-[78px] min-w-[78px] max-w-[78px]",
};

const COMFORTABLE_WIDTHS: LedgerColumnLayout["widths"] = {
  select: "w-10 min-w-[40px] max-w-[40px]",
  vehicle: "min-w-[205px]",
  subagent: "min-w-[155px] max-w-[195px]",
  coverage: "min-w-[155px]",
  stage: "min-w-[235px]",
  analysisSub: "min-w-[54px] w-[58px]",
  quotes: "min-w-[215px]",
  createdAt: "min-w-[140px]",
  actions: "w-[88px] min-w-[88px] max-w-[88px]",
};

/** Left offset of the sticky Customer & Vehicle column; must equal the select column width. */
export function stickyVehicleOffset(isCompact: boolean): string {
  return isCompact ? "left-[36px]" : "left-[40px]";
}

export function resolveLedgerColumns(
  density: LedgerDensity,
  hiddenColumns: readonly string[],
): LedgerColumnLayout {
  const isCompact = density === "compact";
  const isHidden = (col: LedgerOptionalColumn) =>
    hiddenColumns.includes(col) || (isCompact && COMPACT_AUTO_HIDDEN.includes(col));

  const showPolicyAnalysis = !isHidden("policy_analysis");
  const showQuotes = !isHidden("last_activity");
  const showCreatedAt = !isHidden("created_at");

  const compactCollapsed = isCompact
    ? COMPACT_AUTO_HIDDEN.filter((col) => !hiddenColumns.includes(col))
    : [];

  return {
    isCompact,
    showPolicyAnalysis,
    showQuotes,
    showCreatedAt,
    // select + customer/vehicle + subagent + coverage + stage + actions = 6 fixed columns
    columnCount: 6 + Number(showQuotes) + Number(showCreatedAt) + (showPolicyAnalysis ? 3 : 0),
    visibleGroupCount: 6 + Number(showQuotes) + Number(showCreatedAt) + Number(showPolicyAnalysis),
    compactCollapsed,
    cellPadding: isCompact ? "py-1.5 px-2" : "py-3 px-3",
    widths: isCompact ? COMPACT_WIDTHS : COMFORTABLE_WIDTHS,
  };
}
