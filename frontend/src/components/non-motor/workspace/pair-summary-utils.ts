import type {
  NonMotorCheckPair,
  NonMotorComparisonSummary,
  NonMotorFieldDiffRow,
  NonMotorMustCheckRow,
  NonMotorPerilDiffRow,
  NonMotorPropertyItemDiff,
  NonMotorSessionDetail,
  NonMotorSlotKey,
} from "../types";

export function resolveActiveCheckPair(session: NonMotorSessionDetail, requested: NonMotorCheckPair): NonMotorCheckPair {
  if (requested === "quote_vs_policy" && !session.comparison_summary?.pair_views?.quote_vs_policy) {
    return "all";
  }
  if (requested === "existing_vs_quote" && !session.comparison_summary?.pair_views?.existing_vs_quote) {
    return "all";
  }
  return requested;
}

export function resolvePairSlice(
  summary: NonMotorSessionDetail["comparison_summary"] | undefined,
  pair: NonMotorCheckPair,
): {
  baseSlot: NonMotorSlotKey;
  targetSlot: NonMotorSlotKey | null;
  mustCheckRows: NonMotorMustCheckRow[];
  perilDiffs: NonMotorPerilDiffRow[];
  propertyItemDiffs: NonMotorPropertyItemDiff[];
  fieldDiffs: NonMotorFieldDiffRow[];
} {
  const pv = pair !== "all" ? summary?.pair_views?.[pair] : undefined;
  if (pv) {
    return {
      baseSlot: pv.base_slot,
      targetSlot: pv.target_slot,
      mustCheckRows: pv.must_check_rows,
      perilDiffs: pv.peril_diffs,
      propertyItemDiffs: pv.property_item_diffs,
      fieldDiffs: pv.field_diffs.map((f) => ({
        key: f.key,
        section: f.section as NonMotorFieldDiffRow["section"],
        label: f.label,
        values: {
          existing_policy: pv.base_slot === "existing_policy" ? f.base_value : null,
          renewal_quotation: pv.base_slot === "renewal_quotation" ? f.base_value : pv.target_slot === "renewal_quotation" ? f.target_value : null,
          renewal_policy: pv.target_slot === "renewal_policy" ? f.target_value : null,
        },
        changed: f.changed,
        expected_to_differ: f.expected_to_differ,
        is_material: f.is_material,
        semantic_verdict: f.semantic_verdict,
        semantic_reason: f.semantic_reason,
      })),
    };
  }
  const baseSlot: NonMotorSlotKey =
    summary?.ready_slots?.includes("existing_policy") || !summary?.ready_slots?.length
      ? "existing_policy"
      : summary.ready_slots[0];
  return {
    baseSlot,
    targetSlot: null,
    mustCheckRows: summary?.must_check_rows || [],
    perilDiffs: summary?.peril_diffs || [],
    propertyItemDiffs: summary?.property_item_diffs || [],
    fieldDiffs: summary?.field_diffs || [],
  };
}

export function collectMismatchedMustCheckKeys(rows: NonMotorMustCheckRow[]): Set<string> {
  const out = new Set<string>();
  for (const r of rows) {
    if (r.status === "mismatch" || r.status === "changed" || r.status === "critical") {
      out.add(r.key);
    }
  }
  return out;
}

export function countPairMismatches(summary: NonMotorComparisonSummary | NonMotorSessionDetail["comparison_summary"] | undefined, pair: NonMotorCheckPair): number {
  if (pair === "all") {
    if (typeof summary?.issue_counts?.material_diff_count === "number") {
      return summary.issue_counts.material_diff_count;
    }
    if (typeof summary?.material_diff_count === "number") {
      return summary.material_diff_count;
    }
  } else {
    const pv = summary?.pair_views?.[pair];
    if (typeof pv?.material_diff_count === "number") return pv.material_diff_count;
    if (typeof pv?.mismatch_count === "number") return pv.mismatch_count;
  }
  const rows = resolvePairSlice(summary, pair).mustCheckRows;
  return collectMismatchedMustCheckKeys(rows).size;
}

export function formatStageVerifyToast(stage: string, hasNextSession: boolean): string {
  const map: Record<string, string> = {
    verified_complete: hasNextSession ? "Issued Policy sealed & next renewal cycle created." : "Renewal Policy verified & sealed.",
    quote_verified: "Quote verified against baseline.",
    quote_uploaded: "Quote check re-opened.",
    policy_uploaded: "Policy unlocked for re-checking.",
    not_renewing: "Deal marked as Not Renewing.",
  };
  return map[stage] || "Deal reactivated.";
}
