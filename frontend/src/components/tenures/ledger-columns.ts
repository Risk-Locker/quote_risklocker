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
  showToQuote: boolean;
  showPolicyAnalysis: boolean;
  showSumInsured: boolean;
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
    toQuote: string;
    coverage: string;
    stage: string;
    analysisSub: string;
    sumInsuredDetected: string;
    sumInsuredRecommended: string;
    quotes: string;
    createdAt: string;
    actions: string;
  };
}

const COMPACT_WIDTHS: LedgerColumnLayout["widths"] = {
  select: "w-9 min-w-[36px] max-w-[36px]",
  vehicle: "min-w-[176px] max-w-[205px]",
  subagent: "min-w-[100px] max-w-[126px]",
  toQuote: "min-w-[124px] max-w-[152px]",
  coverage: "min-w-[98px] max-w-[116px]",
  stage: "min-w-[248px]",
  analysisSub: "min-w-[74px] w-[78px]",
  sumInsuredDetected: "min-w-[146px] max-w-[186px]",
  sumInsuredRecommended: "min-w-[108px] max-w-[136px]",
  quotes: "min-w-[185px] max-w-[225px]",
  createdAt: "min-w-[140px] max-w-[175px]",
  actions: "w-[104px] min-w-[104px] max-w-[104px]",
};

const COMFORTABLE_WIDTHS: LedgerColumnLayout["widths"] = {
  select: "w-10 min-w-[40px] max-w-[40px]",
  vehicle: "min-w-[205px] max-w-[240px]",
  subagent: "min-w-[112px] max-w-[140px]",
  toQuote: "min-w-[138px] max-w-[174px]",
  coverage: "min-w-[110px] max-w-[128px]",
  stage: "min-w-[288px]",
  analysisSub: "min-w-[84px] w-[90px]",
  sumInsuredDetected: "min-w-[168px] max-w-[214px]",
  sumInsuredRecommended: "min-w-[120px] max-w-[152px]",
  quotes: "min-w-[225px] max-w-[280px]",
  createdAt: "min-w-[155px] max-w-[195px]",
  actions: "w-[116px] min-w-[116px] max-w-[116px]",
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

  const showToQuote = !isHidden("to_quote");
  const showPolicyAnalysis = !isHidden("policy_analysis");
  const showSumInsured = !isHidden("sum_insured");
  const showQuotes = !isHidden("last_activity");
  const showCreatedAt = !isHidden("created_at");

  const compactCollapsed = isCompact
    ? COMPACT_AUTO_HIDDEN.filter((col) => !hiddenColumns.includes(col))
    : [];

  return {
    isCompact,
    showToQuote,
    showPolicyAnalysis,
    showSumInsured,
    showQuotes,
    showCreatedAt,
    // select + customer/vehicle + subagent + coverage + stage + actions = 6 fixed columns
    columnCount: 6 + Number(showToQuote) + (showSumInsured ? 2 : 0) + Number(showQuotes) + Number(showCreatedAt) + (showPolicyAnalysis ? 3 : 0),
    visibleGroupCount: 6 + Number(showToQuote) + Number(showSumInsured) + Number(showQuotes) + Number(showCreatedAt) + Number(showPolicyAnalysis),
    compactCollapsed,
    cellPadding: isCompact ? "py-1.5 px-2" : "py-2.5 px-2.5",
    widths: isCompact ? COMPACT_WIDTHS : COMFORTABLE_WIDTHS,
  };
}
