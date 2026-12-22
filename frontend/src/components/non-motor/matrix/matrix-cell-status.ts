import { isDifferentFromBaseline } from "../columns/aligned-tracks";
import type {
  NonMotorMustCheckRow,
  NonMotorPairViewSummary,
  NonMotorPerilDiffRow,
  NonMotorPropertyItemDiff,
  NonMotorSlotKey,
} from "../types";

export type MatrixCellStatus =
  | "baseline"
  | "match"
  | "mismatch"
  | "missing"
  | "review"
  | "added"
  | "expected_diff"
  | "info"
  | "empty";

export type ResolvedCellStatus = {
  status: MatrixCellStatus;
  reason?: string | null;
};

function verdictToStatus(
  verdict?: string | null,
  reason?: string | null,
  expectedToDiffer?: boolean,
): ResolvedCellStatus | null {
  if (expectedToDiffer || verdict === "expected_diff") {
    return { status: "expected_diff", reason: reason || "Always changes across documents" };
  }
  if (verdict === "minor_wording") {
    return { status: "review", reason: reason || "Minor review — small wording or rounding difference" };
  }
  if (verdict === "equivalent") {
    return { status: "match", reason: reason || "Matched with Existing Policy" };
  }
  if (verdict === "material_diff") {
    return { status: "mismatch", reason: reason || "Differs from Existing Policy" };
  }
  return null;
}

export function getPairSliceForSlot(
  pairViews: Partial<Record<"existing_vs_quote" | "existing_vs_policy" | "quote_vs_policy", NonMotorPairViewSummary>> | undefined,
  slot: NonMotorSlotKey,
): NonMotorPairViewSummary | undefined {
  if (!pairViews) return undefined;
  if (slot === "renewal_quotation") return pairViews.existing_vs_quote;
  if (slot === "renewal_policy") return pairViews.existing_vs_policy;
  return undefined;
}

export function resolveScalarCellStatus({
  slot,
  docReady,
  value,
  baseValue,
  pairRow,
  expectedToDiffer,
  periodContinuity,
}: {
  slot: NonMotorSlotKey;
  docReady: boolean;
  value?: string | null;
  baseValue?: string | null;
  pairRow?: {
    status?: string | null;
    changed?: boolean;
    expected_to_differ?: boolean;
    semantic_verdict?: string | null;
    semantic_reason?: string | null;
  } | null;
  expectedToDiffer?: boolean;
  periodContinuity?: { text?: string | null; is_mismatch?: boolean } | null;
}): ResolvedCellStatus {
  if (slot === "existing_policy") return { status: "baseline" };
  if (!docReady) return { status: "empty" };

  if (expectedToDiffer || pairRow?.expected_to_differ) {
    return { status: "expected_diff", reason: pairRow?.semantic_reason || "Expected per-document value" };
  }

  const fromVerdict = verdictToStatus(pairRow?.semantic_verdict, pairRow?.semantic_reason, expectedToDiffer);
  if (fromVerdict) return fromVerdict;

  if (periodContinuity && typeof periodContinuity.is_mismatch === "boolean") {
    return periodContinuity.is_mismatch
      ? { status: "mismatch", reason: periodContinuity.text || "Policy period continuity mismatch" }
      : { status: "match", reason: periodContinuity.text || "Policy period aligned" };
  }

  const hasBase = Boolean(baseValue && String(baseValue).trim());
  const hasVal = Boolean(value && String(value).trim());
  if (!hasBase && !hasVal) return { status: "empty", reason: "Not printed in either document" };
  if (hasBase && !hasVal) return { status: "missing", reason: "Missing / Not printed in this document" };
  if (!hasBase && hasVal) return { status: "added", reason: "Added in renewal document" };

  if (pairRow) {
    const st = pairRow.status;
    if (st === "pending") return { status: "empty", reason: "Not printed" };
    if (st === "match" || pairRow.changed === false) {
      return { status: "match", reason: pairRow.semantic_reason || "Matched with Master Key" };
    }
    if (st === "attention" || st === "warning" || st === "review") {
      return { status: "review", reason: pairRow.semantic_reason || "Needs review" };
    }
    if (st === "missing") return { status: "missing", reason: pairRow.semantic_reason || "Missing / Not printed" };
    if (st === "added") return { status: "added", reason: pairRow.semantic_reason || "Added in renewal" };
    if (st === "mismatch" || st === "changed" || st === "critical" || st === "dropped" || pairRow.changed) {
      return { status: "mismatch", reason: pairRow.semantic_reason || "Differs from Master Key" };
    }
  }

  if (isDifferentFromBaseline(slot, value, baseValue, "existing_policy")) {
    return { status: "mismatch", reason: "Differs from Master Key" };
  }
  return { status: "match", reason: "Matched with Master Key" };
}

export function resolvePropertyCellStatus({
  slot,
  docReady,
  value,
  baseValue,
  pairRow,
}: {
  slot: NonMotorSlotKey;
  docReady: boolean;
  value?: string | null;
  baseValue?: string | null;
  pairRow?: NonMotorPropertyItemDiff | null;
}): ResolvedCellStatus {
  if (slot === "existing_policy") return { status: "baseline" };
  if (!docReady) return { status: "empty" };

  const fromVerdict = verdictToStatus(pairRow?.semantic_verdict, pairRow?.semantic_reason);
  if (fromVerdict) return fromVerdict;

  if (pairRow) {
    const st: string = pairRow.status;
    if (st === "match") return { status: "match", reason: "Matched with Master Key" };
    if (st === "changed" || st === "mismatch" || st === "dropped" || st === "added") {
      return { status: "mismatch", reason: pairRow.semantic_reason || "Property item or Sum Insured differs from Master Key" };
    }
  }

  if (isDifferentFromBaseline(slot, value, baseValue, "existing_policy")) {
    return { status: "mismatch", reason: "Differs from Master Key" };
  }
  return { status: "match", reason: "Matched with Master Key" };
}

export function resolvePerilCellStatus({
  slot,
  docReady,
  hasInSlot,
  hasInBase,
  pairRow,
}: {
  slot: NonMotorSlotKey;
  docReady: boolean;
  hasInSlot: boolean;
  hasInBase: boolean;
  pairRow?: NonMotorPerilDiffRow | null;
}): ResolvedCellStatus {
  if (slot === "existing_policy") return { status: "baseline" };
  if (!docReady) return { status: "empty" };

  const fromVerdict = verdictToStatus(pairRow?.semantic_verdict, pairRow?.semantic_reason);
  if (fromVerdict) return fromVerdict;

  if (pairRow) {
    const st: string = pairRow.status;
    const sev: string | undefined = pairRow.severity;
    if (st === "match") return { status: "match", reason: "Matched with Master Key" };
    if (sev === "attention" || st === "review") {
      return { status: "review", reason: pairRow.semantic_reason || "Clause / peril needs review" };
    }
    if (st === "dropped" || st === "added" || st === "changed" || st === "mismatch") {
      return { status: "mismatch", reason: pairRow.semantic_reason || "Differs from Master Key" };
    }
  }

  return hasInSlot === hasInBase
    ? { status: "match", reason: "Matched with Master Key" }
    : { status: "mismatch", reason: hasInBase ? "Missing vs Master Key" : "Added vs Master Key" };
}

export function isRowAnyAttention(statuses: MatrixCellStatus[]): boolean {
  return statuses.some((s) => s === "mismatch" || s === "review");
}

export function hasAnyMaterialMismatch(
  mustCheckRow?: NonMotorMustCheckRow | null,
  statuses?: MatrixCellStatus[],
): boolean {
  if (statuses && statuses.some((s) => s === "mismatch")) return true;
  if (mustCheckRow?.semantic_verdict === "material_diff") return true;
  return mustCheckRow?.status === "mismatch" || mustCheckRow?.status === "changed" || mustCheckRow?.status === "critical";
}
