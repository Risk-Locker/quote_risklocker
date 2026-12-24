"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { usePathname, useRouter } from "next/navigation";
import type { Route } from "next";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { parseQuotationDateParts } from "@/lib/quotation-date";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { useRealtimeSync } from "@/hooks/useRealtimeSync";
import { useAdminFollow } from "@/components/realtime/AdminFollowProvider";
import type {
  BenefitCardSummary,
  MutationState,
  ScalarDecision,
  WorkspaceOperation,
  WorkspaceSnapshot,
} from "./types";

type DataContextValue = {
  workspace: WorkspaceSnapshot | null;
  loading: boolean;
  syncingRemote: boolean;
  loadError: string | null;
  remoteSyncNotice: string | null;
  dismissRemoteSyncNotice: () => void;
};

type ActionsContextValue = {
  reload: (options?: { silent?: boolean }) => Promise<void>;
  queueOperation: (operation: WorkspaceOperation, dirtyPath: string) => void;
  decideField: (field: string, decision: ScalarDecision, value?: string | null) => void;
  revertOperation: (dirtyPath: string) => void;
  save: () => Promise<WorkspaceSnapshot>;
  discard: () => Promise<void>;
  navigate: (href: string) => void;
};

const DataContext = createContext<DataContextValue | null>(null);
const ActionsContext = createContext<ActionsContextValue | null>(null);
const MutationContext = createContext<MutationState | null>(null);
const RealtimeContext = createContext<ReturnType<typeof useRealtimeSync> | null>(null);

function stripTrailingMetric(label: string): string {
  return label
    .replace(/\s*\((?:(?:rm|myr)\s*[\d,]+(?:\.\d{1,2})?|\d+\s*km|unlimited[^)]*)\)\s*$/i, "")
    .trim();
}

const BUNDLE_TIER_SUFFIX_RE =
  /(?:\s*[-–/:]\s*|\s*\(\s*|\s+)(?:(?:plans?|pelan|tier|pakej)\s*(?:no\.?\s*)?(?:(?:\d+|[a-d])(?:\s*[-–/,&to]+\s*(?:\d+|[a-d]))*|ev)|ev\s*plan)(?:\s*\/\s*(?:ev\s*plan|(?:plans?|pelan)\s*(?:\d+|[a-d])))?\s*\)?\s*$/i;

function formatBundleTitleWithTier(baseLabel: string, tierLabel: string): string {
  const cleanTier = (tierLabel || "").trim();
  const rawBase = (baseLabel || "").trim();
  if (!cleanTier) return rawBase;
  let cleanBase = rawBase;
  for (let i = 0; i < 3; i += 1) {
    const stripped = cleanBase.replace(BUNDLE_TIER_SUFFIX_RE, "").replace(/[\s\-–/:,]+$/g, "").trim();
    if (!stripped || stripped === cleanBase) break;
    cleanBase = stripped;
  }
  return `${cleanBase || rawBase} - ${cleanTier}`;
}

function isRedundantTierValue(val: string | null | undefined, tierLabel: string): boolean {
  const valS = String(val || "").trim();
  if (!valS) return false;
  const valL = valS.toLowerCase();
  if (tierLabel && valL === tierLabel.trim().toLowerCase()) return true;
  return /^(?:(?:plans?|pelan|tier|pakej)\s*(?:no\.?\s*)?(?:\d+|[a-d])(?:\s*[-–/,&to]+\s*(?:\d+|[a-d]))*|(?:\d+|[a-d])(?:\s*[-–/,&to]+\s*(?:\d+|[a-d]))+|ev\s*plan|driver\s*plan\s*\d+|included)$/i.test(
    valL
  );
}

function parseMoneyVal(raw: unknown): number {
  if (raw === null || raw === undefined || typeof raw === "boolean") return 0;
  let val: unknown = raw;
  if (typeof raw === "object") {
    const obj = raw as Record<string, unknown>;
    val = obj.amount ?? obj.value ?? 0;
  }
  const n = parseFloat(String(val).replace(/[^0-9.-]/g, ""));
  return Number.isFinite(n) && n > 0 ? n : 0;
}

function formatMoneyFixed(num: number): string {
  return Math.max(0, Math.round(num * 100) / 100).toFixed(2);
}

function formatMoneyDisplay(num: number): string {
  return (Math.max(0, Math.round(num * 100) / 100)).toLocaleString("en-MY", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function applyOptimisticPremiumAndTotal(
  snapshot: WorkspaceSnapshot,
  premiumDelta: number,
  nextPremiumOverride?: number | null,
): WorkspaceSnapshot {
  const fields = { ...snapshot.fields };
  const prevPremField = fields.premium || { value: null, status: "ready", message: "", warnings: [] };
  const curPrem = parseMoneyVal(prevPremField.value ?? fields.coverage_premium?.value);
  const nextPremNum =
    nextPremiumOverride !== undefined && nextPremiumOverride !== null
      ? Math.max(0, nextPremiumOverride)
      : Math.max(0, curPrem + premiumDelta);
  const nextPremFixed = formatMoneyFixed(nextPremNum);

  if (premiumDelta !== 0 || nextPremiumOverride !== undefined) {
    fields.premium = {
      ...prevPremField,
      detected_value: prevPremField.detected_value ?? prevPremField.value ?? nextPremFixed,
      value: nextPremFixed,
      status: "ready",
      message: "",
    };
  }

  const dispOpts = (snapshot.display_options || {}) as Record<string, unknown>;
  const incRt =
    fields.include_road_tax?.value !== undefined
      ? String(fields.include_road_tax.value).toLowerCase() !== "false"
      : dispOpts.include_road_tax !== false;
  const incRf =
    fields.include_runner_fee?.value !== undefined
      ? String(fields.include_runner_fee.value).toLowerCase() !== "false"
      : dispOpts.include_runner_fee !== false;
  const rtNum = incRt ? parseMoneyVal(fields.roadtax?.value ?? fields.road_tax_amount?.value) : 0;
  const sfNum = incRf ? parseMoneyVal(fields.service_fee?.value ?? fields.runner_fee?.value) : 0;
  const roundTot = dispOpts.round_total === true;
  const discPct = Math.min(100, Math.max(0, parseMoneyVal(fields.motor_discount_pct?.value)));
  const flatDisc = Math.max(0, parseMoneyVal(fields.quotation_discount?.value));
  const pctDiscAmt = (nextPremNum * discPct) / 100;
  const netPremNum = Math.max(0, nextPremNum - pctDiscAmt - flatDisc);
  const sumTot = netPremNum + rtNum + sfNum;
  const finalTot = roundTot ? Math.round(sumTot) : sumTot;
  const totFixed = formatMoneyFixed(finalTot);

  fields.motor_discount_amount = {
    ...(fields.motor_discount_amount || { status: "ready", message: "", warnings: [] }),
    value: formatMoneyFixed(pctDiscAmt),
    status: "ready",
    message: "",
  };
  fields.effective_discount = {
    ...(fields.effective_discount || { status: "ready", message: "", warnings: [] }),
    value: formatMoneyFixed(pctDiscAmt + flatDisc),
    status: "ready",
    message: "",
  };
  fields.net_motor_premium = {
    ...(fields.net_motor_premium || { status: "ready", message: "", warnings: [] }),
    value: formatMoneyFixed(netPremNum),
    status: "ready",
    message: "",
  };
  fields.total_amount = {
    ...(fields.total_amount || { status: "ready", message: "", warnings: [] }),
    value: totFixed,
    status: "ready",
    message: "",
  };

  return {
    ...snapshot,
    fields,
    total_premium_adjusted: formatMoneyDisplay(finalTot),
  };
}

function applyWorkingOperation(snapshot: WorkspaceSnapshot, operation: WorkspaceOperation): WorkspaceSnapshot {
  if (operation.op === "scalar_decision") {
    const fieldName = String(operation.field || "");
    const current = snapshot.fields[fieldName] || {
      value: null,
      status: "ready",
      message: "",
      warnings: [],
    };
    const decision = operation.decision as ScalarDecision;
    const next = { ...current, decision: { decision } };
    if (decision === "edit") next.value = operation.value as string | null;
    if (decision === "clear") next.value = null;
    next.status = decision === "keep_check_needed" ? "check_needed" : "ready";
    next.message = decision === "keep_check_needed" ? "Please check this value." : "";
    const nextSnap = { ...snapshot, fields: { ...snapshot.fields, [fieldName]: next } };
    if (
      ["premium", "coverage_premium", "roadtax", "road_tax_amount", "service_fee", "runner_fee", "include_road_tax", "include_runner_fee"].includes(fieldName) ||
      (fieldName === "total_amount" && decision === "clear")
    ) {
      return applyOptimisticPremiumAndTotal(nextSnap, 0);
    }
    return nextSnap;
  }
  if (operation.op === "source_disposition") {
    const sourceLineId = String(operation.source_line_id || "");
    return {
      ...snapshot,
      source_lines: snapshot.source_lines.map((line) => line.source_line_id === sourceLineId
        ? { ...line, disposition: String(operation.disposition || "unresolved") }
        : line),
    };
  }
  if (operation.op === "create_custom_benefit") {
    const key = String(operation.selection_key || `custom:${Date.now()}`);
    const selectionId = `pending:${key}`;
    const typed = operation.typed_value as Record<string, unknown> | null | undefined;
    const hasDisplayText = Boolean(typed && "display_text" in typed);
    const value = hasDisplayText
      ? String(typed?.display_text ?? "")
      : String(typed?.value ?? "");
    const description = String((operation as any).description ?? typed?.description ?? "").trim();
    const iconHint = String((operation as any).icon_hint ?? typed?.icon_hint ?? "").trim() || undefined;
    const hideCov = Boolean(typed?.hide_limit || (hasDisplayText && value.trim() === ""));
    const isAddon = operation.state === "available_addon";
    const costStatus = String(operation.cost_status || (isAddon ? "paid" : "included"));
    const price = operation.price as { amount?: number | string; currency?: string } | null | undefined;
    const newCard: BenefitCardSummary = {
      card_key: selectionId,
      selection_id: selectionId,
      offering_id: `custom:${key}`,
      offering_key: key,
      concept_id: selectionId,
      concept_key: key,
      label: String(operation.label || "Custom benefit"),
      value,
      description,
      typed_value: typed || null,
      hide_coverage: hideCov,
      has_manual_value_override: Boolean(value.trim()),
      is_custom: true,
      is_extra: costStatus === "paid",
      cost_status: costStatus,
      ...(iconHint ? { icon_hint: iconHint } : {}),
      ...(price ? { price: price as any } : {}),
    };

    // Build updated extras: if this is a current benefit with a price, add to extras
    const isCurrent = operation.state === "current";
    const isCharged = isCurrent && costStatus !== "included" && costStatus !== "foc";
    const addPriceNum = isCharged ? parseMoneyVal(price) : 0;
    const nextExtras = [...snapshot.extras];
    if (isCharged && addPriceNum > 0) {
      nextExtras.push({
        selection_id: selectionId,
        label: String(operation.label || "Custom benefit"),
        price: { amount: price?.amount, currency: price?.currency || "MYR" },
        included_in_premium: true,
        unapplied_amount: "0.00",
      });
    }
    const updatedSnap: WorkspaceSnapshot = {
      ...snapshot,
      benefits: [...snapshot.benefits, {
        id: selectionId,
        selection_key: key,
        label: String(operation.label || "Custom benefit"),
        state: isAddon ? "available_addon" : "current",
        cost_status: costStatus,
        concept_id: null,
        item_kind: "custom",
        typed_value: typed || null,
        typed_value_override: typed || null,
      }],
      benefit_cards: {
        current_benefits: isAddon
          ? snapshot.benefit_cards.current_benefits
          : [...snapshot.benefit_cards.current_benefits, newCard],
        available_addons: isAddon
          ? [...snapshot.benefit_cards.available_addons, newCard]
          : snapshot.benefit_cards.available_addons,
      },
      extras: nextExtras,
    };
    return addPriceNum > 0 ? applyOptimisticPremiumAndTotal(updatedSnap, addPriceNum) : updatedSnap;
  }
  if (operation.op === "select_catalog_offering") {
    const offeringId = String(operation.offering_id || "");
    const inAddonsExisting = snapshot.benefit_cards.available_addons.some((item) => item.offering_id === offeringId);
    const offer = snapshot.benefit_cards.available_addons.find((item) => item.offering_id === offeringId) ||
      snapshot.benefit_cards.current_benefits.find((item) => item.offering_id === offeringId);
    if (!offer) return snapshot;
    const isAddon = operation.state ? operation.state === "available_addon" : inAddonsExisting;
    const isRemoved = operation.state === "removed";
    const selectionId = offer.selection_id && !String(offer.selection_id).startsWith("pending:")
      ? offer.selection_id
      : `pending:catalog:${offer.offering_key}`;

    const priceVal = ("price" in operation ? (operation.price as Record<string, unknown> | null | undefined) : undefined) !== undefined
      ? (operation.price as Record<string, unknown> | null)
      : (offer.price || offer.optional_price);
    const costStatus = String(operation.cost_status || (isAddon ? (priceVal ? "paid" : "included") : (priceVal ? "paid" : "included")));

    const labelVal = (operation as any).label || (operation as any).label_override;
    const descVal = (operation as any).description !== undefined ? (operation as any).description : (operation as any).description_override;
    const typed = ((operation as any).typed_value !== undefined
      ? (operation as any).typed_value
      : (operation as any).typed_value_override) as Record<string, unknown> | null | undefined;
    const hasTyped = typed !== undefined && typed !== null;
    const typedDisplay = hasTyped ? String(typed.display_text ?? typed.value ?? "") : undefined;
    const hideCov = hasTyped
      ? Boolean(typed.hide_limit || String(typed.display_text ?? "").trim() === "")
      : Boolean((offer as any).hide_coverage);
    const baseLabel = labelVal || offer.label;
    const resolvedLabel = !labelVal && (hideCov || hasTyped) ? (stripTrailingMetric(baseLabel) || baseLabel) : baseLabel;

    const updatedCard: BenefitCardSummary = {
      ...offer,
      card_key: selectionId,
      selection_id: selectionId,
      cost_status: costStatus,
      price: priceVal as any,
      label: resolvedLabel,
      ...(descVal !== undefined ? { description: descVal } : {}),
      ...(hasTyped
        ? {
            value: typedDisplay ?? "",
            typed_value: typed,
            hide_coverage: hideCov,
            has_manual_value_override: true,
          }
        : {}),
    };

    const replacedCurrent = snapshot.benefit_cards.current_benefits.filter(
      (item) => item.concept_id === offer.concept_id || item.selection_id === selectionId || item.offering_id === offeringId,
    );
    const oldPriceNum = replacedCurrent.reduce(
      (sum, item) => sum + (item.cost_status !== "included" && item.cost_status !== "foc" ? parseMoneyVal(item.price || item.optional_price) : 0),
      0,
    );

    let nextCurrent = snapshot.benefit_cards.current_benefits;
    let nextAddons = snapshot.benefit_cards.available_addons;
    let nextExtras = snapshot.extras;
    let newPriceNum = 0;

    const isDroppingBundle = Boolean(offer.is_bundle && (isRemoved || isAddon));
    if (isRemoved) {
      nextCurrent = nextCurrent.filter(
        (item) =>
          item.offering_id !== offeringId &&
          item.selection_id !== selectionId &&
          !(isDroppingBundle && (item.is_bundle_effect || item.cost_status === "bundle_included")),
      );
      nextAddons = nextAddons.filter(
        (item) =>
          item.offering_id !== offeringId &&
          item.selection_id !== selectionId &&
          !(item.is_bundle_preview && (item.parent_offering_id === offeringId || item.parent_concept_id === offer.concept_id)),
      );
      nextExtras = nextExtras.filter((ex) => ex.selection_id !== selectionId);
    } else if (isAddon) {
      nextCurrent = nextCurrent.filter(
        (item) =>
          item.offering_id !== offeringId &&
          item.selection_id !== selectionId &&
          !(isDroppingBundle && (item.is_bundle_effect || item.cost_status === "bundle_included")),
      );
      nextAddons = [
        ...nextAddons.filter((item) => item.offering_id !== offeringId && item.selection_id !== selectionId),
        {
          ...updatedCard,
          ...(isDroppingBundle ? { selected_bundle_tier_id: null, selected_bundle_tier_label: null } : {}),
        },
      ];
      nextExtras = nextExtras.filter((ex) => ex.selection_id !== selectionId);
    } else {
      nextAddons = nextAddons.filter(
        (item) =>
          item.offering_id !== offeringId &&
          item.selection_id !== selectionId &&
          !(item.is_bundle_preview && (item.parent_offering_id === offeringId || item.parent_concept_id === offer.concept_id)),
      );
      nextCurrent = [
        ...nextCurrent.filter((item) => item.concept_id !== offer.concept_id && item.selection_id !== selectionId),
        updatedCard,
      ];
      if (priceVal && costStatus !== "included" && costStatus !== "foc") {
        newPriceNum = parseMoneyVal(priceVal);
        nextExtras = [
          ...nextExtras.filter((ex) => ex.selection_id !== selectionId),
          {
            selection_id: selectionId,
            label: updatedCard.label,
            price: priceVal as any,
            sort_order: updatedCard.sort_order || 0,
            included_in_premium: true,
            unapplied_amount: "0.00",
          },
        ];
      } else {
        nextExtras = nextExtras.filter((ex) => ex.selection_id !== selectionId);
      }
    }

    const nextBenefits = snapshot.benefits.filter((item) => item.id !== selectionId);
    if (!isRemoved) {
      nextBenefits.push({
        id: selectionId,
        selection_key: `catalog:${offer.offering_key}`,
        catalog_offering_id: offer.offering_id,
        concept_id: offer.concept_id,
        state: isAddon ? "available_addon" : "current",
        cost_status: costStatus,
        item_kind: "catalog",
        ...(resolvedLabel !== offer.label ? { label_override: resolvedLabel } : {}),
        ...(hasTyped ? { typed_value_override: typed as any } : {}),
      } as any);
    }

    const updatedSnap: WorkspaceSnapshot = {
      ...snapshot,
      benefits: nextBenefits,
      benefit_cards: {
        current_benefits: nextCurrent,
        available_addons: nextAddons,
      },
      extras: nextExtras,
    };
    const delta = newPriceNum - oldPriceNum;
    return delta !== 0 ? applyOptimisticPremiumAndTotal(updatedSnap, delta) : updatedSnap;
  }
        if (operation.op === "benefit_update") {
          const selectionId = String(operation.selection_id || "");
          const state = operation.state ? String(operation.state) : null;
          const costStatus = operation.cost_status ? String(operation.cost_status) : null;
          const typed = (operation.typed_value !== undefined
            ? operation.typed_value
            : (operation as any).typed_value_override) as Record<string, unknown> | null | undefined;
          const hasTyped = typed !== undefined && typed !== null;
          const hideCov = hasTyped
            ? Boolean(typed.hide_limit || String(typed.display_text ?? "").trim() === "")
            : undefined;
          const hasPrice = "price" in operation;
          const priceVal = (operation as any).price;
          const labelVal = (operation as any).label || (operation as any).label_override;
          const descVal = (operation as any).description !== undefined ? (operation as any).description : (operation as any).description_override;

          const nextBenefits = snapshot.benefits.map((item) => item.id === selectionId ? {
            ...item,
            ...(state ? { state } : {}),
            ...(costStatus ? { cost_status: costStatus } : {}),
            ...(operation.typed_value !== undefined ? { typed_value: typed, typed_value_override: typed } : {}),
            ...(labelVal ? { label_override: labelVal } : {}),
          } : item);

          // Find the target card in either current_benefits or available_addons
          const inCurrent = snapshot.benefit_cards.current_benefits.find((item) => item.selection_id === selectionId || item.card_key === selectionId);
          const inAddon = snapshot.benefit_cards.available_addons.find((item) => item.selection_id === selectionId || item.card_key === selectionId);
          const targetCard = inCurrent || inAddon;

          const oldPriceNum =
            inCurrent && inCurrent.cost_status !== "included" && inCurrent.cost_status !== "foc"
              ? parseMoneyVal(inCurrent.price ?? inCurrent.optional_price)
              : 0;
          const effNextState = state || (inCurrent ? "current" : "available_addon");
          const effNextCostStatus = costStatus || targetCard?.cost_status || "included";
          const effNextPriceObj = hasPrice ? priceVal : (targetCard?.price ?? targetCard?.optional_price);
          const newPriceNum =
            effNextState === "current" && effNextCostStatus !== "included" && effNextCostStatus !== "foc"
              ? parseMoneyVal(effNextPriceObj)
              : 0;

          let nextCurrent = snapshot.benefit_cards.current_benefits;
          let nextAddons = snapshot.benefit_cards.available_addons;
          let nextExtras = snapshot.extras;

          const isDroppingBundle = Boolean(inCurrent?.is_bundle && (state === "removed" || state === "available_addon"));
          if (state === "removed") {
            nextCurrent = nextCurrent.filter(
              (item) =>
                item.selection_id !== selectionId &&
                item.card_key !== selectionId &&
                !(isDroppingBundle && (item.is_bundle_effect || item.cost_status === "bundle_included")),
            );
            nextAddons = nextAddons.filter(
              (item) =>
                item.selection_id !== selectionId &&
                item.card_key !== selectionId &&
                !(item.is_bundle_preview && (item.bundle_parent_selection_id === selectionId || (targetCard?.concept_id && item.parent_concept_id === targetCard.concept_id))),
            );
            nextExtras = nextExtras.filter((item) => item.selection_id !== selectionId);
          } else if (state === "available_addon" && inCurrent) {
            // Move from current to addon
            nextCurrent = nextCurrent.filter(
              (item) =>
                item.selection_id !== selectionId &&
                item.card_key !== selectionId &&
                !(isDroppingBundle && (item.is_bundle_effect || item.cost_status === "bundle_included")),
            );
            nextAddons = [...nextAddons, {
              ...inCurrent,
              ...(isDroppingBundle ? { selected_bundle_tier_id: null, selected_bundle_tier_label: null } : {}),
              ...(costStatus ? { cost_status: costStatus } : {}),
              ...(labelVal ? { label: labelVal } : {}),
              ...(descVal !== undefined ? { description: descVal } : {}),
              ...(hasPrice ? { price: priceVal as any } : {}),
            }];
          } else if (state === "current" && inAddon) {
            // Move from addon to current
            nextAddons = nextAddons.filter(
              (item) =>
                item.selection_id !== selectionId &&
                item.card_key !== selectionId &&
                !(item.is_bundle_preview && (item.bundle_parent_selection_id === selectionId || (targetCard?.concept_id && item.parent_concept_id === targetCard.concept_id))),
            );
            const movedCard = {
              ...inAddon,
              ...(costStatus ? { cost_status: costStatus } : {}),
              ...(labelVal ? { label: labelVal } : {}),
              ...(descVal !== undefined ? { description: descVal } : {}),
              ...(hasPrice ? { price: priceVal as any } : {}),
            };
            nextCurrent = [...nextCurrent, movedCard];
      const effPrice = hasPrice ? priceVal : (movedCard.price || movedCard.optional_price);
      if (effPrice && effNextCostStatus !== "included" && effNextCostStatus !== "foc") {
        nextExtras = [...nextExtras.filter((ex) => ex.selection_id !== selectionId), {
          selection_id: selectionId,
          label: labelVal || movedCard.label,
          price: effPrice as any,
          sort_order: movedCard.sort_order || 0,
          included_in_premium: true,
          unapplied_amount: "0.00",
        }];
      }
    } else {
      // Update in-place
      const nextTierId = "bundle_tier_id" in operation ? (operation.bundle_tier_id as string | null) : undefined;
      const clearUncertain = "bundle_tier_id" in operation || Boolean((operation as any).confirm_plan_tier);
      const updateCard = (item: BenefitCardSummary): BenefitCardSummary => {
        if (item.selection_id !== selectionId && item.card_key !== selectionId) return item;
        const baseLbl = labelVal || item.label;
        const matchedTierOpt = nextTierId && item.available_bundle_tiers
          ? item.available_bundle_tiers.find((t) => t.id === nextTierId)
          : null;
        let nextLbl = !labelVal && (hideCov || hasTyped) ? (stripTrailingMetric(baseLbl) || baseLbl) : baseLbl;
        if (!labelVal && matchedTierOpt) {
          if (matchedTierOpt.display_title) {
            nextLbl = matchedTierOpt.display_title;
          } else if (item.has_plan_tiers) {
            nextLbl = formatBundleTitleWithTier(nextLbl, matchedTierOpt.label);
          }
        }
        const tierDescOverride = descVal === undefined && matchedTierOpt?.display_description
          ? matchedTierOpt.display_description
          : undefined;
        const clearDupVal = Boolean(!hasTyped && matchedTierOpt && isRedundantTierValue(item.value, matchedTierOpt.label));
        return {
          ...item,
          ...(costStatus ? { cost_status: costStatus } : {}),
          label: nextLbl,
          ...(clearDupVal ? { value: "" } : {}),
          ...(descVal !== undefined
            ? { description: descVal }
            : tierDescOverride !== undefined
              ? { description: tierDescOverride }
              : {}),
          ...(nextTierId !== undefined
            ? {
                selected_bundle_tier_id: nextTierId,
                ...(matchedTierOpt ? { selected_bundle_tier_label: matchedTierOpt.label } : {}),
              }
            : {}),
          ...(clearUncertain ? { plan_tier_uncertain: false, needs_review_reason: null } : {}),
          ...(hasTyped
            ? {
                value: String(typed.display_text ?? typed.value ?? ""),
                typed_value: typed,
                hide_coverage: Boolean(hideCov),
                has_manual_value_override: true,
              }
            : {}),
          ...(hasPrice ? { price: priceVal as any } : {}),
        };
      };
      nextCurrent = nextCurrent.map(updateCard);
      if (nextTierId && targetCard?.bundle_id) {
        const matchedTierOpt = targetCard.available_bundle_tiers?.find((t) => t.id === nextTierId);
        if (matchedTierOpt?.effects?.length) {
          nextCurrent = nextCurrent.map((c) => {
            if (!c.is_bundle_effect || c.parent_bundle_id !== targetCard.bundle_id) return c;
            const eff = matchedTierOpt.effects?.find(
              (e) =>
                e.target_concept_id === c.concept_id &&
                (e.effect_type === "upgrade_to_box2" || e.effect_type === "add_to_box2"),
            );
            if (!eff) return c;
            return {
              ...c,
              label: eff.display_title ? eff.display_title : c.label,
              value: eff.display_value ?? "",
              description: eff.display_description ?? c.description,
              ...(eff.icon_hint ? { icon_hint: eff.icon_hint } : {}),
            };
          });
        }
      }
      nextAddons = nextAddons.map(updateCard);
      if (labelVal) {
        nextExtras = nextExtras.map((ex) => ex.selection_id === selectionId ? { ...ex, label: labelVal } : ex);
      }
      if (hasPrice || costStatus) {
        if (effNextPriceObj && effNextCostStatus !== "included" && effNextCostStatus !== "foc") {
          const found = nextExtras.some((ex) => ex.selection_id === selectionId);
          if (found) {
            nextExtras = nextExtras.map((ex) => ex.selection_id === selectionId
              ? { ...ex, price: effNextPriceObj as any, included_in_premium: true, unapplied_amount: "0.00" }
              : ex);
          } else if (inCurrent) {
            nextExtras = [...nextExtras, {
              selection_id: selectionId,
              label: labelVal || targetCard?.label || "Add-on",
              price: effNextPriceObj as any,
              sort_order: targetCard?.sort_order || 0,
              included_in_premium: true,
              unapplied_amount: "0.00",
            }];
          }
        } else {
          nextExtras = nextExtras.filter((ex) => ex.selection_id !== selectionId);
        }
      }
    }

    // Remove from extras if a priced benefit was removed or moved to add-on
    if (state === "removed" || state === "available_addon") {
      nextExtras = nextExtras.filter((ex) => ex.selection_id !== selectionId);
    }
    const updatedSnap: WorkspaceSnapshot = {
      ...snapshot,
      benefits: nextBenefits,
      benefit_cards: {
        current_benefits: nextCurrent,
        available_addons: nextAddons,
      },
      extras: nextExtras,
    };
    const delta = newPriceNum - oldPriceNum;
    return delta !== 0 ? applyOptimisticPremiumAndTotal(updatedSnap, delta) : updatedSnap;
  }
  if (operation.op === "reset_benefits") {
    const detVal = snapshot.fields?.premium?.detected_value;
    if (detVal !== undefined && detVal !== null && String(detVal).trim() !== "") {
      return applyOptimisticPremiumAndTotal(snapshot, 0, parseMoneyVal(detVal));
    }
    return applyOptimisticPremiumAndTotal(snapshot, 0);
  }
  if (operation.op === "update_display_options") {
    const nextOptions = {
      ...(snapshot.display_options || {}),
      ...(operation.options || {}),
    };
    const nextSnap = {
      ...snapshot,
      display_options: nextOptions,
    };
    const opts = (operation.options || {}) as Record<string, unknown>;
    if ("round_total" in opts || "include_road_tax" in opts || "include_runner_fee" in opts) {
      return applyOptimisticPremiumAndTotal(nextSnap, 0);
    }
    return nextSnap;
  }
  if (operation.op === "layout_override") {
    return {
      ...snapshot,
      layout_override: operation.layout as Record<string, unknown>,
      layout_binding: {
        template_id: String(operation.template_id || "") || null,
        template_revision_id: String(operation.template_revision_id || "") || null,
        base_hash: String(operation.base_hash || "") || null,
      },
    };
                }
                if (operation.op === "pin_catalog") {
                  return {
                    ...snapshot,
                    pinned: {
                      ...snapshot.pinned,
                      company_id: String(operation.company_id || "") || null,
                      product_id: String(operation.product_id || "") || null,
                      tier_id: String(operation.tier_id || "") || null,
                      catalog_revision_id: null,
                    },
                    pinned_names: {
                      company_name: String(operation.company_name || "") || null,
                      product_name: String(operation.product_name || "") || null,
                      tier_name: String(operation.tier_name || "") || null,
                    },
                    generation_blockers: snapshot.generation_blockers.filter(
                      (blocker) => blocker.code !== "missing_catalog" || Boolean(operation.tier_id),
                    ),
                  };
                }
                if (operation.op === "template_selection") {
                  const templateRevisionId = String(operation.template_revision_id || "") || null;
                  return {
                    ...snapshot,
                    pinned: { ...snapshot.pinned, template_revision_id: templateRevisionId },
                    template: templateRevisionId ? {
                      id: String(operation.template_id || ""),
                      revision_id: templateRevisionId,
                      revision_number: Number(operation.revision_number || 0),
                      config_hash: String(operation.config_hash || ""),
                    } : null,
                    layout_override: null,
                    layout_binding: { template_id: null, template_revision_id: null, base_hash: null },
                    generation_blockers: snapshot.generation_blockers.filter((blocker) => !["missing_template", "stale_layout_override", "scalar_check_needed", "missing_catalog"].includes(blocker.code)),
                  };
                }
                return snapshot;
              }

              function normalizeComparableScalar(raw: unknown): string {
                if (raw === null || raw === undefined) return "";
                const str = String(raw).trim();
                if (!str) return "";
                // Normalize numeric formatting (e.g. "1,200.00" vs "1200.00")
                const cleanedNum = str.replace(/,/g, "");
                if (/^-?\d+(?:\.\d+)?$/.test(cleanedNum)) {
                  const parsed = Number(cleanedNum);
                  if (Number.isFinite(parsed)) {
                    return cleanedNum.includes(".") ? parsed.toFixed(2) : String(parsed);
                  }
                }
                return str;
              }

              function normalizeComparableDate(raw: unknown): string {
                const str = String(raw ?? "").trim();
                if (!str) return "";
                const parts = parseQuotationDateParts(str);
                if (!parts) return str;
                const mm = String(parts.month).padStart(2, "0");
                const dd = String(parts.day).padStart(2, "0");
                return `${parts.year}-${mm}-${dd}`;
              }

              function isOperationNoOpAgainstBase(
                base: WorkspaceSnapshot | null,
                operation: WorkspaceOperation
              ): boolean {
                if (!base) return false;
                if (operation.op === "scalar_decision") {
                  const fieldName = String(operation.field || "");
                  const baseField = base.fields?.[fieldName];
                  if (operation.decision === "confirm" && baseField?.status === "check_needed") {
                    return false;
                  }
                  if (fieldName === "valid_until" || fieldName === "quotation_validity") {
                    const baseDate = normalizeComparableDate(baseField?.value);
                    const nextDate =
                      operation.decision === "clear" ? "" : normalizeComparableDate(operation.value);
                    return baseDate === nextDate;
                  }
                  const baseVal = normalizeComparableScalar(baseField?.value);
                  const nextVal =
                    operation.decision === "clear"
                      ? ""
                      : normalizeComparableScalar(operation.value);
                  return baseVal === nextVal;
                }
                if (operation.op === "update_display_options") {
                  const opts = (operation.options || {}) as Record<string, unknown>;
                  const baseOpts = (base.display_options || {}) as Record<string, unknown>;
                  return Object.entries(opts).every(([k, v]) => {
                    const baseV =
                      baseOpts[k] !== undefined
                        ? baseOpts[k]
                        : k === "include_road_tax" || k === "include_runner_fee"
                          ? true
                          : k === "round_total"
                            ? false
                            : undefined;
                    if (
                      (typeof v === "object" && v !== null) ||
                      (typeof baseV === "object" && baseV !== null)
                    ) {
                      return JSON.stringify(v ?? null) === JSON.stringify(baseV ?? null);
                    }
                    return v === baseV || (typeof v === "boolean" && Boolean(v) === Boolean(baseV));
                  });
                }
                if (operation.op === "benefit_update") {
                  if ("bundle_tier_id" in operation || "confirm_plan_tier" in operation) {
                    return false;
                  }
                  const selId = String(operation.selection_id || "");
                  const inBaseCurrent = base.benefit_cards.current_benefits.some(
                    (c) => c.selection_id === selId || c.card_key === selId
                  );
                  const inBaseAddon = base.benefit_cards.available_addons.some(
                    (c) => c.selection_id === selId || c.card_key === selId
                  );
                  const desiredState = operation.state ? String(operation.state) : null;
                  const hasMutationPayload = (
                    "label" in operation ||
                    "label_override" in operation ||
                    "description" in operation ||
                    "description_override" in operation ||
                    "typed_value" in operation ||
                    "typed_value_override" in operation ||
                    "price" in operation ||
                    "cost_status" in operation ||
                    "icon_hint" in operation ||
                    "is_extra" in operation
                  );
                  if (desiredState === "current" && inBaseCurrent && !hasMutationPayload) {
                    return true;
                  }
                  if (desiredState === "available_addon" && inBaseAddon && !hasMutationPayload) {
                    return true;
                  }
                }
                if (operation.op === "select_catalog_offering") {
                  const hasOverrideOrPlacement = (
                    "label" in operation ||
                    "label_override" in operation ||
                    "description" in operation ||
                    "description_override" in operation ||
                    "typed_value" in operation ||
                    "typed_value_override" in operation ||
                    "price" in operation ||
                    "cost_status" in operation ||
                    "bundle_tier_id" in operation ||
                    "confirm_plan_tier" in operation ||
                    "is_extra" in operation
                  );
                  if (hasOverrideOrPlacement) {
                    return false;
                  }
                  const offeringId = String(operation.offering_id || "");
                  const inBaseCurrent = base.benefit_cards.current_benefits.some((c) => c.offering_id === offeringId);
                  const inBaseAddon = base.benefit_cards.available_addons.some((c) => c.offering_id === offeringId);
                  const desiredState = operation.state ? String(operation.state) : "current";
                  if (desiredState === "current" && inBaseCurrent) return true;
                  if (desiredState === "available_addon" && inBaseAddon) return true;
                }
                return false;
              }

              function applyPendingOperations(snapshot: WorkspaceSnapshot, operations: WorkspaceOperation[]) {
                return operations.reduce(applyWorkingOperation, snapshot);
              }

              export function SessionWorkspaceProvider({ sessionId, children }: { sessionId: string; children: ReactNode }) {
                const router = useRouter();
                const pathname = usePathname();
                const { isFollowing, reportActivity } = useAdminFollow();
                const [serverSnapshot, setServerSnapshot] = useState<WorkspaceSnapshot | null>(null);
                const [workingSnapshot, setWorkingSnapshot] = useState<WorkspaceSnapshot | null>(null);
                const [loading, setLoading] = useState(true);
                const [syncingRemote, setSyncingRemote] = useState(false);
                const [loadError, setLoadError] = useState<string | null>(null);
                const [remoteSyncNotice, setRemoteSyncNotice] = useState<string | null>(null);
                const [saveError, setSaveError] = useState<string | null>(null);
                const [saving, setSaving] = useState(false);
                const [lastSavedAt, setLastSavedAt] = useState<string | null>(null);
                const [dirtyPaths, setDirtyPaths] = useState<string[]>([]);
                const [pendingNavHref, setPendingNavHref] = useState<string | null>(null);
                const [navSaving, setNavSaving] = useState(false);
                const operationsRef = useRef<Map<string, WorkspaceOperation>>(new Map());
                const operationVersionsRef = useRef<Map<string, number>>(new Map());
                const operationSequenceRef = useRef(0);
                const serverSnapshotRef = useRef<WorkspaceSnapshot | null>(null);
                const workingSnapshotRef = useRef<WorkspaceSnapshot | null>(null);
                const saveQueueRef = useRef<Promise<WorkspaceSnapshot> | null>(null);

                const updateWorkingSnapshot = useCallback((snapshot: WorkspaceSnapshot | null) => {
                  workingSnapshotRef.current = snapshot;
                  setWorkingSnapshot(snapshot);
                }, []);

                const reload = useCallback(async (options?: { silent?: boolean }) => {
                  const isSilent = Boolean(options?.silent && serverSnapshotRef.current);
                  if (!isSilent) {
                    setLoading(true);
                  } else {
                    setSyncingRemote(true);
                  }
                  setLoadError(null);
                  try {
                    const result = await api<{ workspace: WorkspaceSnapshot }>(`/sessions/${sessionId}/workspace`);
                    serverSnapshotRef.current = result.workspace;
                    setServerSnapshot(result.workspace);
                    updateWorkingSnapshot(result.workspace);
                    operationsRef.current.clear();
                    operationVersionsRef.current.clear();
                    setDirtyPaths([]);
                  } catch (error) {
                    if (!isSilent) {
                      setLoadError(apiErrorMessage(error));
                    }
                    throw error;
                  } finally {
                    if (!isSilent) {
                      setLoading(false);
                    } else {
                      setSyncingRemote(false);
                    }
                  }
                }, [sessionId, updateWorkingSnapshot]);

                useEffect(() => {
                  reload().catch(() => undefined);
                }, [reload]);

                // Canonicalize URL between /sessions/[id] and /sessions/sandbox/[id] + tag browser tab for test sessions
                useEffect(() => {
                  if (loading || !serverSnapshot) return;
                  const isTest = Boolean(serverSnapshot.is_test);
                  const onSandboxPath = pathname?.startsWith("/sessions/sandbox/") ?? false;
                  const qs = typeof window !== "undefined" ? window.location.search : "";
                  if (isTest && !onSandboxPath) {
                    router.replace(`/sessions/sandbox/${serverSnapshot.session_id}${qs}` as Route, { scroll: false });
                  } else if (!isTest && onSandboxPath) {
                    router.replace(`/sessions/${serverSnapshot.session_id}${qs}` as Route, { scroll: false });
                  }
                }, [loading, serverSnapshot, pathname, router]);

                useEffect(() => {
                  if (!serverSnapshot?.is_test || typeof document === "undefined") return;
                  const prevTitle = document.title;
                  const refLabel = serverSnapshot.quotation_ref || "Test Quotation";
                  document.title = `[SANDBOX] ${refLabel} · RiskLocker`;
                  return () => {
                    document.title = prevTitle;
                  };
                }, [serverSnapshot?.is_test, serverSnapshot?.quotation_ref]);

                const pruneAutoTotalClearIfClean = useCallback(() => {
                  if (operationsRef.current.size === 1 && operationsRef.current.has("fields.total_amount")) {
                    const totOp = operationsRef.current.get("fields.total_amount");
                    if (totOp && totOp.op === "scalar_decision" && totOp.decision === "clear") {
                      operationsRef.current.delete("fields.total_amount");
                      operationVersionsRef.current.delete("fields.total_amount");
                    }
                  }
                }, []);

                const queueOperation = useCallback((operation: WorkspaceOperation, dirtyPath: string) => {
                  operationSequenceRef.current += 1;
                  if (operation.op === "benefit_update" && operation.state === "removed") {
                    const selId = String(operation.selection_id || "");
                    if (selId.startsWith("pending:")) {
                      const rawKey = selId.replace("pending:", "");
                      for (const k of [...operationsRef.current.keys()]) {
                        if (k.includes(rawKey)) {
                          operationsRef.current.delete(k);
                          operationVersionsRef.current.delete(k);
                        }
                      }
                      pruneAutoTotalClearIfClean();
                      setDirtyPaths([...operationsRef.current.keys()]);
                      const base = serverSnapshotRef.current;
                      if (base) updateWorkingSnapshot(applyPendingOperations(base, [...operationsRef.current.values()]));
                      setSaveError(null);
                      return;
                    }
                  }

                  const base = serverSnapshotRef.current;
                  if (dirtyPath !== "fields.total_amount" && isOperationNoOpAgainstBase(base, operation)) {
                    operationsRef.current.delete(dirtyPath);
                    operationVersionsRef.current.delete(dirtyPath);
                    pruneAutoTotalClearIfClean();
                    setDirtyPaths([...operationsRef.current.keys()]);
                    if (base) {
                      updateWorkingSnapshot(applyPendingOperations(base, [...operationsRef.current.values()]));
                    }
                    setSaveError(null);
                    return;
                  }

                  operationsRef.current.set(dirtyPath, operation);
                  operationVersionsRef.current.set(dirtyPath, operationSequenceRef.current);
                  pruneAutoTotalClearIfClean();
                  setDirtyPaths([...operationsRef.current.keys()]);
                  if (base) {
                    updateWorkingSnapshot(applyPendingOperations(base, [...operationsRef.current.values()]));
                  } else {
                    const current = workingSnapshotRef.current;
                    if (current) updateWorkingSnapshot(applyWorkingOperation(current, operation));
                  }
                  setSaveError(null);
                }, [pruneAutoTotalClearIfClean, updateWorkingSnapshot]);

                const revertOperation = useCallback((dirtyPath: string) => {
                  operationsRef.current.delete(dirtyPath);
                  operationVersionsRef.current.delete(dirtyPath);
                  if (dirtyPath === "options.include_road_tax" || dirtyPath === "fields.include_road_tax") {
                    operationsRef.current.delete("options.include_road_tax");
                    operationsRef.current.delete("fields.include_road_tax");
                    operationVersionsRef.current.delete("options.include_road_tax");
                    operationVersionsRef.current.delete("fields.include_road_tax");
                  }
                  if (dirtyPath === "options.include_runner_fee" || dirtyPath === "fields.include_runner_fee") {
                    operationsRef.current.delete("options.include_runner_fee");
                    operationsRef.current.delete("fields.include_runner_fee");
                    operationVersionsRef.current.delete("options.include_runner_fee");
                    operationVersionsRef.current.delete("fields.include_runner_fee");
                  }
                  if (dirtyPath === "fields.sum_insured") {
                    for (const alias of ["fields.coverage_amount", "fields.market_value", "fields.agreed_value"]) {
                      operationsRef.current.delete(alias);
                      operationVersionsRef.current.delete(alias);
                    }
                  }
                  pruneAutoTotalClearIfClean();
                  setDirtyPaths([...operationsRef.current.keys()]);
                  const base = serverSnapshotRef.current;
                  if (base) {
                    updateWorkingSnapshot(applyPendingOperations(base, [...operationsRef.current.values()]));
                  }
                  setSaveError(null);
                }, [pruneAutoTotalClearIfClean, updateWorkingSnapshot]);

                const decideField = useCallback((field: string, decision: ScalarDecision, value?: string | null) => {
                  queueOperation(
                    { op: "scalar_decision", field, decision, ...(value !== undefined ? { value: value ?? "" } : {}) },
                    `fields.${field}`,
                  );
                }, [queueOperation]);

                const runSave = useCallback(async (): Promise<WorkspaceSnapshot> => {
                  let baseSnapshot = serverSnapshotRef.current;
                  if (!baseSnapshot) throw new Error("The quotation workspace is not loaded.");
                  const sentEntries = [...operationsRef.current.entries()];
                  const operations = sentEntries.map(([, operation]) => operation);
                  const sentVersions = new Map(sentEntries.map(([path]) => [path, operationVersionsRef.current.get(path)]));
                  if (!operations.length) return workingSnapshotRef.current || baseSnapshot;
                  setSaving(true);
                  setSaveError(null);
                  try {
                    let patchResponse: {
                      workspace: Partial<WorkspaceSnapshot> & { revision: number };
                      snapshot?: WorkspaceSnapshot;
                    };
                    try {
                      patchResponse = await api<{
                        workspace: Partial<WorkspaceSnapshot> & { revision: number };
                        snapshot?: WorkspaceSnapshot;
                      }>(`/drafts/${baseSnapshot.draft_id}/workspace?include_snapshot=true`, {
                        method: "PATCH",
                        body: JSON.stringify({ base_revision: baseSnapshot.revision, operations }),
                      });
                    } catch (err: unknown) {
                      const msg = apiErrorMessage(err);
                      if (msg.toLowerCase().includes("changed elsewhere")) {
                        const fresh = await api<{ workspace: WorkspaceSnapshot }>(`/sessions/${sessionId}/workspace`);
                        serverSnapshotRef.current = fresh.workspace;
                        setServerSnapshot(fresh.workspace);
                        baseSnapshot = fresh.workspace;
                        patchResponse = await api<{
                          workspace: Partial<WorkspaceSnapshot> & { revision: number };
                          snapshot?: WorkspaceSnapshot;
                        }>(`/drafts/${baseSnapshot.draft_id}/workspace?include_snapshot=true`, {
                          method: "PATCH",
                          body: JSON.stringify({ base_revision: baseSnapshot.revision, operations }),
                        });
                      } else {
                        throw err;
                      }
                    }
                    const nextCanonicalSnapshot =
                      patchResponse?.snapshot ??
                      (await api<{ workspace: WorkspaceSnapshot }>(`/sessions/${sessionId}/workspace`)).workspace;
                    for (const [path, version] of sentVersions) {
                      if (operationVersionsRef.current.get(path) === version) {
                        operationsRef.current.delete(path);
                        operationVersionsRef.current.delete(path);
                      }
                    }
                    serverSnapshotRef.current = nextCanonicalSnapshot;
                    setServerSnapshot(nextCanonicalSnapshot);
                    updateWorkingSnapshot(applyPendingOperations(nextCanonicalSnapshot, [...operationsRef.current.values()]));
                    setDirtyPaths([...operationsRef.current.keys()]);
                    setLastSavedAt(new Date().toISOString());
                    return workingSnapshotRef.current || nextCanonicalSnapshot;
                  } catch (error) {
                    const message = apiErrorMessage(error);
                    setSaveError(message);
                    // Retain failed operations so `dirty` never resets to false or silently drops edits
                    setDirtyPaths([...operationsRef.current.keys()]);
                    throw error;
                  } finally {
                    setSaving(false);
                  }
                }, [sessionId, updateWorkingSnapshot]);

                const save = useCallback(() => {
                  const previous = saveQueueRef.current;
                  const queued = (previous ? previous.catch(() => serverSnapshotRef.current as WorkspaceSnapshot).then(() => runSave()) : runSave());
                  saveQueueRef.current = queued;
                  return queued.finally(() => {
                    if (saveQueueRef.current === queued) saveQueueRef.current = null;
                  });
                }, [runSave]);

                const discard = useCallback(async () => {
                  operationsRef.current.clear();
                  operationVersionsRef.current.clear();
                  setDirtyPaths([]);
                  setSaveError(null);
                  updateWorkingSnapshot(serverSnapshotRef.current);
                }, [updateWorkingSnapshot]);

                const navigate = useCallback((href: string) => {
                  if (!operationsRef.current.size) {
                    router.push(href as Route);
                    return;
                  }
                  setPendingNavHref(href);
                }, [router]);

                const handleSaveAndNavigate = useCallback(async () => {
                  const targetHref = pendingNavHref;
                  if (!targetHref) return;
                  setNavSaving(true);
                  try {
                    await save();
                    setPendingNavHref(null);
                    router.push(targetHref as Route);
                  } catch {
                    // Save error is retained in saveError & surfaced inside the dialog
                  } finally {
                    setNavSaving(false);
                  }
                }, [pendingNavHref, router, save]);

                const handleDiscardAndNavigate = useCallback(async () => {
                  const targetHref = pendingNavHref;
                  if (!targetHref) return;
                  await discard();
                  setPendingNavHref(null);
                  router.push(targetHref as Route);
                }, [discard, pendingNavHref, router]);

                useEffect(() => {
                  function beforeUnload(event: BeforeUnloadEvent) {
                    if (!operationsRef.current.size) return;
                    event.preventDefault();
                    event.returnValue = "";
                  }
                  window.addEventListener("beforeunload", beforeUnload);
                  return () => window.removeEventListener("beforeunload", beforeUnload);
                }, []);

                const dismissRemoteSyncNotice = useCallback(() => {
                  setRemoteSyncNotice(null);
                }, []);

                const data = useMemo<DataContextValue>(
                  () => ({ workspace: workingSnapshot, loading, syncingRemote, loadError, remoteSyncNotice, dismissRemoteSyncNotice }),
                  [workingSnapshot, loading, syncingRemote, loadError, remoteSyncNotice, dismissRemoteSyncNotice]
                );
                const actions = useMemo<ActionsContextValue>(() => ({ reload, queueOperation, decideField, revertOperation, save, discard, navigate }), [reload, queueOperation, decideField, revertOperation, save, discard, navigate]);
                const mutation = useMemo<MutationState>(() => ({
                  dirty: dirtyPaths.length > 0,
                  dirtyPaths,
                  saving,
                  saveError,
                  lastSavedAt,
                }), [dirtyPaths, saving, saveError, lastSavedAt]);

                // Calm manual save via Ctrl+S / Cmd+S (no surprise background auto-save wipes)
                useEffect(() => {
                  function onKeyDown(event: KeyboardEvent) {
                    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
                      event.preventDefault();
                      if (operationsRef.current.size > 0 && !saving) {
                        void save().catch(() => undefined);
                      }
                    }
                  }
                  window.addEventListener("keydown", onKeyDown);
                  return () => window.removeEventListener("keydown", onKeyDown);
                }, [save, saving]);

                const realtime = useRealtimeSync({
                  scope: "workspace",
                  resourceId: sessionId,
                  hasUnsavedChanges: dirtyPaths.length > 0,
                  registerPresenceOnMount: true,
                  observerOnly: isFollowing,
                  onRemoteUpdate: async (event) => {
                    if (
                      Array.isArray(event?.replaced_session_ids) &&
                      event.replaced_session_ids.includes(sessionId) &&
                      event.replacement_session_id
                    ) {
                      setRemoteSyncNotice("This quotation was replaced by a newer upload. Switching to the latest version...");
                      navigate(`/sessions/${event.replacement_session_id}`);
                      return;
                    }
                    await reload({ silent: true });
                    const rawSummary = (event?.summary || "Workspace updated").trim();
                    const pricedBenefitHint =
                      /\b(llp|llop|special\s*perils|motor\s*pa|windscreen|all\s*drivers?|towing)\b/i.test(rawSummary) &&
                      !/motor_premium|total_amount|premium/i.test(rawSummary);
                    setRemoteSyncNotice(
                      pricedBenefitHint
                        ? `Synced from Comparison: ${rawSummary}. Benefit synced from Comparison — verify Total Premium if insurer quote changed.`
                        : `Synced from Comparison: ${rawSummary}`
                    );
                  },
                });

                useEffect(() => {
                  if (dirtyPaths.length > 0) {
                    void realtime.reportEditing(dirtyPaths[0]);
                  } else {
                    void realtime.reportEditing(null);
                  }
                }, [dirtyPaths, realtime.reportEditing]);

                useEffect(() => {
                  if (!serverSnapshot) return;
                  const f = serverSnapshot.fields || {};
                  const vno = String(f.vehicle_no?.value || "").trim() || null;
                  const cname = String(f.customer_name?.value || "").trim() || null;
                  const company = serverSnapshot.pinned_names?.company_name || serverSnapshot.quotation_ref || null;
                  reportActivity({
                    page_kind: "quotation",
                    page_label: "Quotation Workspace",
                    resource_scope: "workspace",
                    resource_id: sessionId,
                    vehicle_no: vno,
                    customer_name: cname,
                    action_label: company,
                  });
                }, [serverSnapshot, sessionId, reportActivity]);

                const touchedSessionRef = useRef<string | null>(null);
                useEffect(() => {
                  if (!sessionId || !data.workspace || touchedSessionRef.current === sessionId) return;
                  touchedSessionRef.current = sessionId;
                  api(`/sessions/${sessionId}/touch-activity`, { method: "POST" }).catch(() => {});
                }, [sessionId, data.workspace]);

                return (
                  <DataContext.Provider value={data}>
                    <ActionsContext.Provider value={actions}>
                      <MutationContext.Provider value={mutation}>
                        <RealtimeContext.Provider value={realtime}>
                        {children}
                        <Dialog
                          open={Boolean(pendingNavHref)}
                          onOpenChange={(open) => {
                            if (!open && !navSaving) setPendingNavHref(null);
                          }}
                          title="Unsaved Quotation Changes"
                          description="You have unsaved changes staged in this quotation. Save and sync them to the ledger before leaving?"
                        >
                          {saveError ? (
                            <div
                              role="alert"
                              className="mb-3 rounded-[var(--rl-radius-sm)] border border-[var(--rl-red)]/30 bg-[var(--rl-red-light)] px-3 py-2 text-xs font-semibold text-[var(--rl-red)]"
                            >
                              {saveError}
                            </div>
                          ) : null}
                          <div className="flex flex-wrap justify-end gap-2 pt-2">
                            <Button
                              type="button"
                              variant="secondary"
                              size="sm"
                              disabled={navSaving}
                              onClick={() => setPendingNavHref(null)}
                            >
                              Stay Here
                            </Button>
                            <Button
                              type="button"
                              variant="danger"
                              size="sm"
                              disabled={navSaving}
                              onClick={handleDiscardAndNavigate}
                            >
                              Discard &amp; Leave
                            </Button>
                            <Button
                              type="button"
                              variant="primary"
                              size="sm"
                              loading={navSaving}
                              onClick={handleSaveAndNavigate}
                            >
                              {navSaving ? "Saving..." : "Save & Leave"}
                            </Button>
                          </div>
                        </Dialog>
                        </RealtimeContext.Provider>
                      </MutationContext.Provider>
                    </ActionsContext.Provider>
                  </DataContext.Provider>
                );
              }

              export function useWorkspaceRealtime() {
                return useContext(RealtimeContext);
              }

              export function useWorkspaceData() {
                const value = useContext(DataContext);
                if (!value) throw new Error("useWorkspaceData must be used inside SessionWorkspaceProvider");
                return value;
              }

              export function useWorkspaceActions() {
                const value = useContext(ActionsContext);
                if (!value) throw new Error("useWorkspaceActions must be used inside SessionWorkspaceProvider");
                return value;
              }

              export function useWorkspaceMutation() {
                const value = useContext(MutationContext);
                if (!value) throw new Error("useWorkspaceMutation must be used inside SessionWorkspaceProvider");
                return value;
              }
