"use client";

import React from "react";
import {
  ArrowCounterClockwise,
  CaretDown,
  CaretUp,
  Check,
  Copy,
} from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { GeminiQuotaInfoButton, type GeminiQuota } from "@/components/gemini-quota-meter";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import type { WorkspaceField, WorkspaceSnapshot } from "../types";
import type { RecentChangeMarker } from "@/hooks/useRealtimeSync";
import { WorkspaceDiscountControl } from "./WorkspaceDiscountControl";
import {
  FieldQuickPresetChips,
  FieldVisibilityEyeControls,
} from "./FieldVisibilityEyeControls";
import type { FieldVisibilityMap } from "@/lib/quotation-field-visibility";
import { formatShortIssueDate } from "@/lib/quotation-date";

export type FieldKind = "text" | "date" | "percent" | "money" | "total" | "vehicle_type" | "ownership_type" | "valuation_type" | "coverage_type";

export type FormField = { name: string; label: string; kind: FieldKind };

export const HEADER_IDENTITY_FIELDS: FormField[] = [
  { name: "quotation_reference", label: "Quotation Ref", kind: "text" },
  { name: "valid_until", label: "Validity Date", kind: "date" },
  { name: "vehicle_no", label: "Vehicle No. / Plate", kind: "text" },
  { name: "insurance_company", label: "Insurer Name", kind: "text" },
];

export const VEHICLE_INFO_FIELDS: FormField[] = [
  { name: "customer_name", label: "Customer / 客户姓名", kind: "text" },
  { name: "cover_period", label: "Period Of Insurance / 保障期限", kind: "text" },
  { name: "coverage_type", label: "Coverage Type / 保障种类", kind: "coverage_type" },
  { name: "car_model", label: "Car Model / 车型", kind: "text" },
  { name: "ncd_percent", label: "NCD / 无索偿折扣", kind: "percent" },
  { name: "valuation_type", label: "Valuation Type / 估价方式", kind: "valuation_type" },
  { name: "excess_amount", label: "Policy Excess / 自负额", kind: "money" },
  { name: "sum_insured", label: "Vehicle Sum Insured / 车辆保额", kind: "money" },
];

export const AUXILIARY_VEHICLE_FIELDS: FormField[] = [
  { name: "vehicle_type", label: "Vehicle Scope & Category", kind: "vehicle_type" },
  { name: "ownership_type", label: "Ownership (Private / Company)", kind: "ownership_type" },
  { name: "car_brand", label: "Brand / Make", kind: "text" },
  { name: "engine_cc", label: "Engine CC / Capacity", kind: "text" },
  { name: "ic_or_brn", label: "NRIC / Business Reg. No.", kind: "text" },
  { name: "vehicle_year", label: "Year of Make", kind: "text" },
  { name: "chassis_no", label: "Chassis / VIN (Ledger Anchor)", kind: "text" },
  { name: "engine_no", label: "Engine No. (Ledger Anchor)", kind: "text" },
];

const QUOTATION_RENDERED_FIELDS = new Set<string>([
  "quotation_reference",
  "valid_until",
  "vehicle_no",
  "insurance_company",
  "customer_name",
  "cover_period",
  "coverage_type",
  "car_model",
  "ncd_percent",
  "valuation_type",
  "excess_amount",
  "sum_insured",
  "engine_cc",
  "premium",
  "roadtax",
  "service_fee",
  "total_amount",
]);

const FIELD_PRESET_CHIPS: Record<string, string[]> = {
  vehicle_no: ["N/A"],
  cover_period: ["N/A", "TBA"],
  valid_until: ["N/A", "TBA"],
  valuation_type: ["Market Value", "Agreed Value", "N/A", "TBA"],
  coverage_type: ["N/A", "TBA"],
};

export const PRICING_FIELDS: FormField[] = [
  { name: "premium", label: "Insurance Premium / 保费", kind: "money" },
  { name: "roadtax", label: "Road Tax / 路税", kind: "money" },
  { name: "service_fee", label: "Runner Fee / 服务费", kind: "money" },
  { name: "total_amount", label: "TOTAL PAYABLE / 应付总额", kind: "total" },
];

export const PRIMARY_POLICY_FIELDS: FormField[] = [
  ...HEADER_IDENTITY_FIELDS,
  ...VEHICLE_INFO_FIELDS,
  ...AUXILIARY_VEHICLE_FIELDS,
];

export const FORM_FIELDS: FormField[] = [
  ...PRIMARY_POLICY_FIELDS,
  ...PRICING_FIELDS,
];

export function detectEVCategory(
  carBrand?: string | null,
  carModel?: string | null,
  capacityStr?: string | null
): "EVSaloonCar" | "EVNonSaloonCar" | "EVMotorcycle" | null {
  const brand = (carBrand || "").trim().toUpperCase();
  const model = (carModel || "").trim().toUpperCase();
  const text = `${brand} ${model}`.trim();

  // Electric Motorcycles
  if (/\b(BLUESHARK|LUMEN|E-MAX|SUPER SOCO|HORWIN|CAKE|ENERGICA|ZERO|STARK VARG|NINEBOT|YADEA|GOGORO|NIU)\b/i.test(text)) {
    return "EVMotorcycle";
  }

  // Electric Non-Saloon (SUV / MPV / Pickup / Crossover)
  if (
    /\b(MODEL Y|MODEL X|ATTO 3|ATTO|SEALION|TANG|SONG|E6|DENZA D9|DENZA|MIFA 9|MIFA 7|MIFA|IONIQ 5|IONIQ 7|EV6|EV9|NEXO|KONA ELECTRIC|KONA EV|EQA|EQB|EQC|EQE SUV|EQS SUV|IX1|IX2|IX3|IX|E-TRON|Q4 E-TRON|Q8 E-TRON|MACAN EV|TIGUAN EV|ID\.4|ID\.5|ID\.BUZZ|EX30|EX90|XC40 RECHARGE|C40 RECHARGE|C40|SMART #1|SMART #3|NETA V|NETA U|NETA X|GWM TANK|TANK 500|ZEEKR X|ZEEKR 009|XPENG G6|XPENG G9|AVATR 11|CHERY OMODA E5|OMODA E5|JAECOO J6|DEEPAL S07|LOTUS ELETRE|POLESTAR 3|POLESTAR 4)\b/i.test(
      text
    )
  ) {
    return "EVNonSaloonCar";
  }

  // Electric Saloon (Sedan / Coupe / Hatchback)
  if (
    /\b(MODEL 3|MODEL S|SEAL|HAN|QIN|DOLPHIN|SEAGULL|IONIQ 6|TAYCAN|EQE|EQS|I4|I5|I7|E-TRON GT|ID\.3|ID\.7|POLESTAR 2|ORA GOOD CAT|GOOD CAT|ORA 07|ZEEKR 001|ZEEKR 007|XPENG P7|XPENG P5|DEEPAL L07|LOTUS EMEYA)\b/i.test(
      text
    )
  ) {
    return "EVSaloonCar";
  }

  // Generic EV brands/markers
  if (
    /\b(TESLA|BYD|ZEEKR|XPENG|NIO|POLESTAR|RIVIAN|LUCID|VINFAST|SMART #)\b/i.test(text) ||
    /\b(BEV|ZEV|ELECTRIC VEHICLE|EV)\b/i.test(text)
  ) {
    if (/\b(SUV|MPV|CROSSOVER|4X4|PICKUP)\b/i.test(text)) return "EVNonSaloonCar";
    return "EVSaloonCar";
  }

  return null;
}

export function isNonSaloonCarModel(modelStr: string | null | undefined): boolean {
  if (!modelStr) return false;
  const s = modelStr.toUpperCase();
  if (
    /\b(ALZA|EXORA|INNOVA|VELLFIRE|ALPHARD|SERENA|AVANZA|VELOZ|SIENTA|CARNIVAL|STARIA|VOXY|NOAH|ESQUIRE|ESTIMA|WISH|STREAM|FREED|BIANTE|ERTIGA|LIVINA|GRAND LIVINA|LODGY|SPACIO|TOURAN|SHARAN|ODYSSEY|CITAN|TRAVET|HIACE|URVAN|VAN|MPV)\b/i.test(
      s
    )
  )
    return true;
  if (
    /\b(ATIVA|ARUZ|X50|X70|X90|CR-V|CRV|HR-V|HRV|BR-V|BRV|WR-V|WRV|ZR-V|ZRV|FORTUNER|HARRIER|COROLLA CROSS|CROSS|CX-3|CX-5|CX-8|CX-30|CX-60|CX-90|TUCSON|SANTA FE|CRETA|KONA|SPORTAGE|SORENTO|SELTOS|FORESTER|XV|OUTBACK|CROSSTREK|RAV4|KICKS|X-TRAIL|XTRAIL|TIGUAN|TOUAREG|Q3|Q5|Q7|GLA|GLB|GLC|GLE|GLS|X1|X3|X4|X5|X6|X7|MACAN|CAYENNE|URUS|DEFENDER|DISCOVERY|RANGE ROVER|EVOQUE|VELAR|CHEROKEE|WRANGLER|COMPASS|RENEGADE|DMAX|D-MAX|HILUX|RANGER|TRITON|NAVARA|BT-50|BT50|GLADIATOR|AMAROK|COLORADO|4X4|4WD|PICKUP|SUV)\b/i.test(
      s
    )
  )
    return true;
  return false;
}

export function inferCCFromCarModel(modelStr: string | null | undefined): number | null {
  if (!modelStr) return null;
  const matchDirect = modelStr.match(/\b([0-9]{3,4})\s*(?:cc|c\.c\.)\b/i);
  if (matchDirect) return parseInt(matchDirect[1], 10);

  const matchLitre = modelStr.match(/\b([1-9]\.[0-9])\b/i);
  if (matchLitre) {
    const litres = parseFloat(matchLitre[1]);
    const mapping: Record<number, number> = {
      1.0: 998,
      1.2: 1197,
      1.3: 1329,
      1.4: 1395,
      1.5: 1496,
      1.6: 1598,
      1.8: 1798,
      2.0: 1998,
      2.2: 2198,
      2.4: 2362,
      2.5: 2494,
      2.8: 2755,
      3.0: 2997,
      3.5: 3456,
    };
    return mapping[litres] || Math.round(litres * 1000);
  }
  return null;
}

export function getProductVehicleCategory(productName: string): "Car" | "Motorcycle" | "Lorry" {
  const lower = (productName || "").toLowerCase();
  if (/motorcycle|motor\s*cycle|motosikal|bike/i.test(lower)) {
    return "Motorcycle";
  }
  if (/lorry|truck|rigid|trailer|tipper|prime mover|haulage|commercial\s*vehicle|c\s*permit|a\s*permit/i.test(lower)) {
    return "Lorry";
  }
  return "Car";
}

export function formatProductLabel(rawName: string): string {
  let label = rawName;
  if (!/\b(Comprehensive|TPFT|TPO|Third Party)\b/i.test(rawName)) {
    const lowerName = rawName.toLowerCase();
    let covLabel = "Comprehensive";
    if (lowerName.includes("tpft") || (lowerName.includes("third party") && lowerName.includes("fire"))) {
      covLabel = "TPFT";
    } else if (lowerName.includes("third") || lowerName.includes("tpo") || lowerName.includes("party")) {
      covLabel = "TPO";
    }
    label = `${rawName} (${covLabel})`;
  }
  return label;
}

export interface PolicyFieldsCardProps {
  workspace: WorkspaceSnapshot;
  formValues: Record<string, string>;
  setFormValues: React.Dispatch<React.SetStateAction<Record<string, string>>>;
  previousValuesRef: React.MutableRefObject<Record<string, string>>;
  extractedValuesCollapsed: boolean;
  setExtractedValuesCollapsed: React.Dispatch<React.SetStateAction<boolean>>;
  copiedInfo: boolean;
  handleCopyExtractedInfo: () => void;
  geminiQuotaInfo: GeminiQuota | null;
  previewFields: Record<string, string>;
  companies: Array<{ id: string; name: string }>;
  roundTotal: boolean;
  toggleRoundTotal: () => void;
  isFieldModified: (fieldName: string) => boolean;
  getDetectedValue: (fieldName: string) => string | null;
  handleResetField: (field: FormField) => void;
  commitField: (field: FormField, explicitValue?: string) => void;
  commitFieldDirectly: (name: string, value: string) => void;
  syncHighlight: { field: "vehicle_type" | "product_package"; prev: string; next: string; timestamp: number } | null;
  setSyncHighlight: React.Dispatch<React.SetStateAction<{ field: "vehicle_type" | "product_package"; prev: string; next: string; timestamp: number } | null>>;
  companyWorkspace: any | null;
  categorizedProducts: { cars: any[]; motorcycles: any[]; lorries: any[] };
  pinCatalog: (
    companyId: string,
    productId: string,
    tierId?: string | null,
    options?: { stageOnly?: boolean }
  ) => void;
  onConfirmField?: (fieldName: string, value: string) => void;
  highlightedFieldKey?: string | null;
  savingDiscount?: boolean;
  onApplyMotorDiscountPct?: (pct: number) => Promise<void> | void;
  isReadOnly?: boolean;
  remoteFocus?: string | null;
  remoteEditorName?: string | null;
  recentChanges?: Record<string, RecentChangeMarker>;
  onHoverFocus?: (focusKey: string | null) => void;
  fieldVisibility?: FieldVisibilityMap;
  onToggleFieldVisibility?: (fieldKey: string, mode: "hide_row" | "hide_value") => void;
}

export function PolicyFieldsCard({
  workspace,
  formValues,
  setFormValues,
  previousValuesRef,
  extractedValuesCollapsed,
  setExtractedValuesCollapsed,
  copiedInfo,
  handleCopyExtractedInfo,
  geminiQuotaInfo,
  previewFields,
  companies,
  roundTotal,
  toggleRoundTotal,
  isFieldModified,
  getDetectedValue,
  handleResetField,
  commitField,
  commitFieldDirectly,
  syncHighlight,
  setSyncHighlight,
  companyWorkspace,
  categorizedProducts,
  pinCatalog,
  onConfirmField,
  highlightedFieldKey = null,
  savingDiscount = false,
  onApplyMotorDiscountPct,
  isReadOnly = false,
  remoteFocus = null,
  remoteEditorName = null,
  recentChanges = {},
  onHoverFocus,
  fieldVisibility = {},
  onToggleFieldVisibility,
}: PolicyFieldsCardProps) {
  // Streamlined Canonical Layout: 3 focused sections without technical clutter

  const renderField = (field: FormField, isPricing: boolean = false) => {
    let stored = workspace.fields[field.name] as WorkspaceField | undefined;
    if (field.name === "sum_insured") {
      const siCleared = stored?.decision?.decision === "clear";
      if (!siCleared && !stored?.value) {
        const covField = workspace.fields["coverage_amount"] as WorkspaceField | undefined;
        stored =
          (covField?.value ? covField : undefined) ||
          (workspace.fields["market_value"] as WorkspaceField | undefined) ||
          (workspace.fields["agreed_value"] as WorkspaceField | undefined);
      }
    }
    const empty = !stored?.value;
    const needsCheck = !empty && stored?.status === "check_needed";
    const isCurrentEV = (
      formValues["vehicle_type"] ||
      (workspace.fields?.vehicle_type as WorkspaceField | undefined)?.value ||
      ""
    )
      .toLowerCase()
      .includes("ev");
    const fieldLabel =
      field.name === "engine_cc"
        ? isCurrentEV
          ? "Motor Output (kW)"
          : "Engine Capacity (CC)"
        : field.label;
    const fieldModified = isFieldModified(field.name);
    const isHighlighted = highlightedFieldKey === field.name;
    const recentMarker = recentChanges?.[field.name] || recentChanges?.[`fields.${field.name}`];
    const isRemoteViewing =
      isReadOnly && (remoteFocus === field.name || remoteFocus === `fields.${field.name}`);

    const visRule = fieldVisibility[field.name] || {};
    const hasEyeControls = Boolean(onToggleFieldVisibility && QUOTATION_RENDERED_FIELDS.has(field.name));
    const presetChips = FIELD_PRESET_CHIPS[field.name];
    const isAnchorField = field.name === "chassis_no" || field.name === "engine_no";

    return (
      <label
        key={field.name}
        id={`workspace-field-${field.name}`}
        data-field-key={field.name}
        onMouseEnter={() => !isReadOnly && onHoverFocus?.(`fields.${field.name}`)}
        onMouseLeave={() => !isReadOnly && onHoverFocus?.(null)}
        className={`grid gap-1 text-xs font-semibold text-[var(--rl-text-strong)] transition-all duration-300 ${
          isHighlighted
            ? "rounded-[var(--rl-radius-sm)] ring-2 ring-amber-400 bg-amber-50/90 p-1.5 -m-1.5 shadow-sm"
            : recentMarker
              ? "rounded-[var(--rl-radius-sm)] ring-2 ring-emerald-400 bg-emerald-50/60 p-1 -m-1"
              : isRemoteViewing
                ? "rounded-[var(--rl-radius-sm)] ring-1 ring-amber-400 bg-amber-50/60 p-1 -m-1"
                : ""
        }`}
      >
        <span className="flex items-center justify-between gap-1">
          <span className="truncate flex items-center gap-1">
            <span className={`truncate ${visRule.hide_row ? "line-through text-[var(--rl-text-muted)]" : ""}`}>
              {fieldLabel}
            </span>
            {isAnchorField ? (
              <span className="rounded bg-neutral-100 border border-[var(--rl-border)] px-1 py-0.2 text-[9px] font-semibold text-[var(--rl-text-muted)] shrink-0">
                Ledger only
              </span>
            ) : null}
            {recentMarker && (
              <span className="rounded bg-emerald-100 border border-emerald-300 px-1 py-0.2 text-[9px] font-bold text-emerald-900 animate-pulse shrink-0">
                Updated by {recentMarker.actorName.split(" ")[0]}
              </span>
            )}
            {!recentMarker && isRemoteViewing && (
              <span className="rounded bg-amber-100 border border-amber-300 px-1 py-0.2 text-[9px] font-bold text-amber-900 shrink-0">
                {(remoteEditorName || "Editor").split(" ")[0]} viewing
              </span>
            )}
          </span>
          <div className="flex items-center gap-1.5 shrink-0">
            {needsCheck ? (
              <span className="group/verify inline-flex items-center overflow-hidden rounded border border-amber-300 bg-amber-50 px-1.5 py-0.5 text-[10px] font-bold text-amber-800">
                <span>⚠ Verify</span>
                {onConfirmField ? (
                  <button
                    type="button"
                    onClick={(e) => {
                      e.preventDefault();
                      e.stopPropagation();
                      onConfirmField(field.name, formValues[field.name] ?? "");
                    }}
                    className="ml-0 group-hover/verify:ml-1 group-focus-within/verify:ml-1 inline-flex items-center justify-center overflow-hidden max-w-0 opacity-0 group-hover/verify:max-w-[28px] group-hover/verify:opacity-100 group-focus-within/verify:max-w-[28px] group-focus-within/verify:opacity-100 rounded bg-emerald-600 px-0 group-hover/verify:px-1 group-focus-within/verify:px-1 py-0.5 text-[9px] font-bold text-white hover:bg-emerald-700 transition-all duration-150 cursor-pointer"
                    title="Approve extracted value"
                    aria-label={`Approve ${fieldLabel}`}
                  >
                    <Check size={10} weight="bold" />
                  </button>
                ) : null}
              </span>
            ) : null}
            {field.name === "roadtax" ? (
              <label className="flex items-center gap-1 text-[10px] text-[var(--rl-text-muted)] cursor-pointer">
                <input
                  type="checkbox"
                  checked={formValues.include_road_tax !== "false"}
                  onChange={(e) => {
                    const checked = e.target.checked;
                    setFormValues((v) => ({ ...v, include_road_tax: checked ? "true" : "false" }));
                    commitFieldDirectly("include_road_tax", checked ? "true" : "false");
                  }}
                  className="size-3 rounded border-[var(--rl-border)] text-[var(--rl-black)] focus:ring-0 cursor-pointer"
                />
                <span className="font-semibold">Include</span>
              </label>
            ) : null}
            {field.name === "service_fee" ? (
              <label className="flex items-center gap-1 text-[10px] text-[var(--rl-text-muted)] cursor-pointer">
                <input
                  type="checkbox"
                  checked={formValues.include_runner_fee !== "false"}
                  onChange={(e) => {
                    const checked = e.target.checked;
                    setFormValues((v) => ({ ...v, include_runner_fee: checked ? "true" : "false" }));
                    commitFieldDirectly("include_runner_fee", checked ? "true" : "false");
                  }}
                  className="size-3 rounded border-[var(--rl-border)] text-[var(--rl-black)] focus:ring-0 cursor-pointer"
                />
                <span className="font-semibold">Include</span>
              </label>
            ) : null}
            {field.name === "total_amount" ? (
              <button
                type="button"
                onClick={toggleRoundTotal}
                className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[10px] font-bold transition-all shadow-2xs cursor-pointer ${
                  roundTotal
                    ? "bg-emerald-600 text-white border border-emerald-700"
                    : "bg-gray-100 text-gray-700 border border-gray-300 hover:bg-gray-200"
                }`}
                title="Round up to next 5 sen (e.g. 0.14 -> 0.15, 0.17 -> 0.20, 45.97 -> 46.00). Click Save & Sync to save."
              >
                <Check size={11} weight="bold" className={roundTotal ? "opacity-100" : "opacity-0"} />
                <span>Round Off (5 sen)</span>
              </button>
            ) : null}
            {fieldModified ? (
              <button
                type="button"
                onClick={(e) => {
                  e.preventDefault();
                  handleResetField(field);
                }}
                className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[10px] font-bold text-amber-800 bg-amber-50 border border-amber-300 hover:bg-amber-100 hover:text-amber-950 transition-colors shadow-2xs"
                title={`Reset to detected: "${getDetectedValue(field.name)}"`}
              >
                <ArrowCounterClockwise size={11} weight="bold" />
                <span>Reset</span>
              </button>
            ) : null}
            {presetChips && !isReadOnly ? (
              <FieldQuickPresetChips
                presets={presetChips}
                currentValue={formValues[field.name] ?? ""}
                onSelect={(preset) => {
                  if (previousValuesRef.current[field.name] === undefined) {
                    previousValuesRef.current[field.name] = formValues[field.name] || "";
                  }
                  setFormValues((v) => ({ ...v, [field.name]: preset }));
                  commitFieldDirectly(field.name, preset);
                }}
                disabled={isReadOnly}
              />
            ) : null}
            {hasEyeControls && onToggleFieldVisibility ? (
              <FieldVisibilityEyeControls
                fieldKey={field.name}
                fieldLabel={fieldLabel}
                hideRow={Boolean(visRule.hide_row)}
                hideValue={Boolean(visRule.hide_value)}
                onToggle={onToggleFieldVisibility}
                disabled={isReadOnly}
              />
            ) : null}
          </div>
          {field.kind === "vehicle_type" &&
          syncHighlight &&
          syncHighlight.field === "vehicle_type" &&
          Date.now() - syncHighlight.timestamp < 6000 ? (
            <span className="inline-flex items-center gap-1 rounded-md bg-emerald-50 border border-emerald-300 px-2 py-0.5 text-[11px] font-semibold text-emerald-800 shadow-xs animate-pulse">
              <span className="text-[10px] text-emerald-600 font-bold uppercase tracking-wider">Auto-synced</span>
              <span className="line-through text-slate-400 font-normal">{syncHighlight.prev}</span>
              <span className="text-emerald-500 font-bold">→</span>
              <span className="bg-emerald-100 text-emerald-900 px-1 rounded font-bold">{syncHighlight.next}</span>
            </span>
          ) : null}
        </span>
        {field.kind === "vehicle_type" ? (
          <div className="grid gap-1.5">
            {/* Usage Scope Segmented Toggle: Private vs Commercial */}
            <div className="flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-0.5 text-xs">
              {[
                { id: "Individual", label: "👤 Private", isCommercial: false },
                { id: "Company", label: "🏢 Commercial / Company", isCommercial: true },
              ].map((usage) => {
                const currentVtype = String(formValues[field.name] || "");
                const currentClientType = String(formValues["client_type"] || "");
                const isExplicitPrivate = currentClientType.toLowerCase().includes("individual") || currentClientType.toLowerCase().includes("private");
                const isCurrentlyCompany =
                  !isExplicitPrivate &&
                  (currentClientType.toLowerCase().includes("company") ||
                    currentVtype.toLowerCase().includes("company") ||
                    currentVtype.toLowerCase().includes("lorry") ||
                    currentVtype.toLowerCase().includes("commercial"));
                const active = usage.isCommercial ? isCurrentlyCompany : !isCurrentlyCompany;
                return (
                  <button
                    key={usage.id}
                    type="button"
                    onClick={() => {
                      if (usage.isCommercial && !isCurrentlyCompany) {
                        const newVtype =
                          currentVtype === "Car"
                            ? "CompanyCar"
                            : currentVtype === "Motorcycle"
                            ? "CompanyMotorcycle"
                            : currentVtype;
                        setFormValues((v) => ({ ...v, [field.name]: newVtype, client_type: "Company", ownership_type: "Company" }));
                        commitFieldDirectly(field.name, newVtype);
                        commitFieldDirectly("client_type", "Company");
                        commitFieldDirectly("ownership_type", "Company");

                        const companyProds = companyWorkspace?.products || [];
                        const commProd = companyProds.find((p: any) =>
                          /commercial.*car|company.*car|corporate/i.test(p.name || "")
                        );
                        if (commProd && workspace?.pinned.company_id) {
                          pinCatalog(workspace.pinned.company_id as string, commProd.id, null, { stageOnly: true });
                          setSyncHighlight({
                            field: "product_package",
                            prev: "Private Package",
                            next: formatProductLabel(commProd.name),
                            timestamp: Date.now(),
                          });
                        }
                      } else if (!usage.isCommercial && isCurrentlyCompany) {
                        const newVtype =
                          currentVtype === "CompanyCar"
                            ? "Car"
                            : currentVtype === "CompanyMotorcycle"
                            ? "Motorcycle"
                            : currentVtype;
                        setFormValues((v) => ({ ...v, [field.name]: newVtype, client_type: "Individual", ownership_type: "Private" }));
                        commitFieldDirectly(field.name, newVtype);
                        commitFieldDirectly("client_type", "Individual");
                        commitFieldDirectly("ownership_type", "Private");

                        const companyProds = companyWorkspace?.products || [];
                        const privProd = companyProds.find(
                          (p: any) =>
                            /private.*car.*comprehensive|auto365.*lite|auto365.*plus|sompo motor|private car/i.test(
                              p.name || ""
                            ) && !/commercial|company/i.test(p.name || "")
                        );
                        if (privProd && workspace?.pinned.company_id) {
                          pinCatalog(workspace.pinned.company_id as string, privProd.id, null, { stageOnly: true });
                          setSyncHighlight({
                            field: "product_package",
                            prev: "Commercial Package",
                            next: formatProductLabel(privProd.name),
                            timestamp: Date.now(),
                          });
                        }
                      }
                    }}
                    className={`flex-1 py-1 text-center font-bold text-[11px] rounded-[3px] transition-all ${
                      active
                        ? "bg-[var(--rl-black)] text-white shadow-xs"
                        : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                    }`}
                  >
                    {usage.label}
                  </button>
                );
              })}
            </div>

            {/* Engine Type Segmented Toggle */}
            <div className="flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] p-0.5 text-xs">
              {(["ICE", "EV"] as const).map((eng) => {
                const currentVal = String(formValues[field.name] || "");
                const isCurrentEVVal = currentVal.startsWith("EV");
                const active = eng === "EV" ? isCurrentEVVal : !isCurrentEVVal;
                return (
                  <button
                    key={eng}
                    type="button"
                    onClick={() => {
                      if (eng === "EV" && !isCurrentEVVal) {
                        const newVtype =
                          currentVal === "NonSaloonCar"
                            ? "EVNonSaloonCar"
                            : currentVal.toLowerCase().includes("motor")
                            ? "EVMotorcycle"
                            : currentVal.toLowerCase().includes("lorry") || currentVal.toLowerCase().includes("other")
                            ? "EVCommercial"
                            : "EVSaloonCar";
                        setFormValues((v) => ({ ...v, [field.name]: newVtype }));
                        commitFieldDirectly(field.name, newVtype);

                        const currentProd = (companyWorkspace?.products || []).find(
                          (p: any) => p.id === workspace?.pinned?.product_id
                        );
                        const companyProds = companyWorkspace?.products || [];
                        const matchingEv = companyProds.find((p: any) => {
                          const nm = (p.name || "").toLowerCase();
                          if (!/\(ev\)|(\bev\b)|electric/i.test(nm)) return false;
                          if (newVtype.includes("Motor")) return /motor/i.test(nm);
                          if (newVtype.includes("Commercial") || newVtype.toLowerCase().includes("lorry"))
                            return /lorry|commercial/i.test(nm);
                          return !/motor|lorry|commercial/i.test(nm);
                        });
                        if (matchingEv && workspace?.pinned.company_id) {
                          pinCatalog(workspace.pinned.company_id as string, matchingEv.id, null, { stageOnly: true });
                          setSyncHighlight({
                            field: "product_package",
                            prev: currentProd ? formatProductLabel(currentProd.name) : "Petrol Package",
                            next: formatProductLabel(matchingEv.name),
                            timestamp: Date.now(),
                          });
                        }
                      } else if (eng === "ICE" && isCurrentEVVal) {
                        const newVtype =
                          currentVal === "EVNonSaloonCar"
                            ? "NonSaloonCar"
                            : currentVal === "EVMotorcycle"
                            ? "Motorcycle"
                            : currentVal === "EVCommercial"
                            ? "Lorry"
                            : "Car";
                        setFormValues((v) => ({ ...v, [field.name]: newVtype }));
                        commitFieldDirectly(field.name, newVtype);

                        const currentProd = (companyWorkspace?.products || []).find(
                          (p: any) => p.id === workspace?.pinned?.product_id
                        );
                        const companyProds = companyWorkspace?.products || [];
                        const matchingIce = companyProds.find((p: any) => {
                          const nm = (p.name || "").toLowerCase();
                          if (/\(ev\)|(\bev\b)|electric/i.test(nm)) return false;
                          if (newVtype.includes("Motor")) return /motor/i.test(nm);
                          if (newVtype.includes("Commercial") || newVtype.toLowerCase().includes("lorry"))
                            return /lorry|commercial/i.test(nm);
                          return !/motor|lorry|commercial/i.test(nm);
                        });
                        if (matchingIce && workspace?.pinned.company_id) {
                          pinCatalog(workspace.pinned.company_id as string, matchingIce.id, null, { stageOnly: true });
                          setSyncHighlight({
                            field: "product_package",
                            prev: currentProd ? formatProductLabel(currentProd.name) : "EV Package",
                            next: formatProductLabel(matchingIce.name),
                            timestamp: Date.now(),
                          });
                        }
                      }
                    }}
                    className={`flex-1 py-1 text-center font-bold text-[11px] rounded-[3px] transition-all ${
                      active
                        ? "bg-[var(--rl-black)] text-white shadow-xs"
                        : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                    }`}
                  >
                    {eng === "ICE" ? "Petrol" : "EV (Electric)"}
                  </button>
                );
              })}
            </div>

            {/* Filtered Vehicle Type Dropdown */}
            <Select
              value={
                formValues[field.name] ||
                (String(formValues[field.name] || "").startsWith("EV") ? "EVSaloonCar" : "Car")
              }
              onChange={(event) => {
                const newVtype = event.target.value;
                const prevVtype = String(formValues[field.name] || "");
                const prevIsLorry = prevVtype.toLowerCase().includes("lorry") || prevVtype.toLowerCase().includes("commercial");
                const nextIsLorry = newVtype.toLowerCase().includes("lorry") || newVtype.toLowerCase().includes("commercial");
                const isCompany =
                  newVtype.toLowerCase().includes("company") ||
                  newVtype.toLowerCase().includes("corp") ||
                  (nextIsLorry && !prevIsLorry);
                const isPrivateNamed = newVtype === "Car" || newVtype === "Motorcycle";
                setFormValues((values) => ({
                  ...values,
                  [field.name]: newVtype,
                  ...(isCompany
                    ? { client_type: "Company", ownership_type: "Company" }
                    : isPrivateNamed
                    ? { client_type: "Individual", ownership_type: "Private" }
                    : {}),
                }));
                commitFieldDirectly(field.name, newVtype);
                if (isCompany) {
                  commitFieldDirectly("client_type", "Company");
                  commitFieldDirectly("ownership_type", "Company");
                } else if (isPrivateNamed) {
                  commitFieldDirectly("client_type", "Individual");
                  commitFieldDirectly("ownership_type", "Private");
                }

                const currentProd = (companyWorkspace?.products || []).find(
                  (p: any) => p.id === workspace?.pinned?.product_id
                );
                const currentProdCat = currentProd ? getProductVehicleCategory(currentProd.name || "") : null;
                const targetCat: "Car" | "Motorcycle" | "Lorry" = newVtype.toLowerCase().includes("motor")
                  ? "Motorcycle"
                  : newVtype.toLowerCase().includes("lorry") ||
                    newVtype.toLowerCase().includes("other") ||
                    newVtype.toLowerCase().includes("commercial")
                  ? "Lorry"
                  : "Car";

                if ((!currentProd || currentProdCat !== targetCat) && workspace?.pinned.company_id) {
                  const targetPool =
                    targetCat === "Motorcycle"
                      ? categorizedProducts.motorcycles
                      : targetCat === "Lorry"
                      ? categorizedProducts.lorries
                      : categorizedProducts.cars;

                  const bestMatching =
                    targetPool.find((p) =>
                      /private car protector|auto365.*lite|sompo motor|private car secure|comprehensive private car|takaful mymotor|tune protect motor easy|commercial lorry.*own goods.*c permit|c permit|own goods|motorcycle policy \(private\)/i.test(
                        p.name
                      )
                    ) || targetPool[0];

                  if (bestMatching) {
                    pinCatalog(workspace.pinned.company_id, bestMatching.id, null, { stageOnly: true });
                    setSyncHighlight({
                      field: "product_package",
                      prev: currentProd ? formatProductLabel(currentProd.name) : "Previous Package",
                      next: formatProductLabel(bestMatching.name),
                      timestamp: Date.now(),
                    });
                  }
                }
              }}
              className={`text-xs font-medium transition-all duration-300 ${
                syncHighlight &&
                syncHighlight.field === "vehicle_type" &&
                Date.now() - syncHighlight.timestamp < 6000
                  ? "border-emerald-500 ring-2 ring-emerald-300 bg-emerald-50/20"
                  : ""
              }`}
            >
              {String(formValues[field.name] || "").startsWith("EV") ? (
                <>
                  <option value="EVSaloonCar">EV Saloon (Sedan / Coupe - Private & Company)</option>
                  <option value="EVNonSaloonCar">EV Non-Saloon (SUV / MPV / Crossover / Pickup)</option>
                  <option value="EVMotorcycle">Electric Motorcycle (Private & Company)</option>
                  <option value="EVCommercial">EV Commercial (Van / Lorry / Fleet)</option>
                </>
              ) : (
                <>
                  <option value="Car">Car (Private Saloon)</option>
                  <option value="CompanyCar">Car (Company / Corporate Saloon)</option>
                  <option value="NonSaloonCar">Non-Saloon (SUV / MPV / 4x4 / Pickup)</option>
                  <option value="Motorcycle">Motorcycle (Private)</option>
                  <option value="CompanyMotorcycle">Motorcycle (Corporate)</option>
                  <option value="Lorry">Lorry / Commercial</option>
                  <option value="Others">Others</option>
                </>
              )}
            </Select>
          </div>
        ) : field.kind === "ownership_type" ? (
          <Select
            disabled={isReadOnly}
            value={
              String(formValues[field.name] || "").toLowerCase().includes("company")
                ? "Company"
                : "Private"
            }
            onChange={(event) => {
              const nextOwn = event.target.value === "Company" ? "Company" : "Private";
              const nextClient = nextOwn === "Company" ? "Company" : "Individual";
              const curVt = String(formValues["vehicle_type"] || "Car");
              const mappedVt =
                nextOwn === "Company"
                  ? curVt === "Car"
                    ? "CompanyCar"
                    : curVt === "Motorcycle"
                    ? "CompanyMotorcycle"
                    : curVt
                  : curVt === "CompanyCar"
                  ? "Car"
                  : curVt === "CompanyMotorcycle"
                  ? "Motorcycle"
                  : curVt;
              setFormValues((values) => ({
                ...values,
                ownership_type: nextOwn,
                client_type: nextClient,
                vehicle_type: mappedVt,
              }));
              commitFieldDirectly("ownership_type", nextOwn);
              commitFieldDirectly("client_type", nextClient);
              if (mappedVt !== curVt) {
                commitFieldDirectly("vehicle_type", mappedVt);
              }
            }}
            className="text-xs font-medium"
          >
            <option value="Private">Private (Individual)</option>
            <option value="Company">Company (Corporate / Fleet)</option>
          </Select>
        ) : field.kind === "valuation_type" ? (
          <Input
            list="valuation-type-presets"
            value={formValues[field.name] ?? ""}
            placeholder="Market Value, Agreed Value, N/A, TBA..."
            className="text-xs font-medium"
            onChange={(event) => {
              const newVal = event.target.value;
              if (previousValuesRef.current[field.name] === undefined) {
                previousValuesRef.current[field.name] = formValues[field.name] || "";
              }
              setFormValues((values) => ({ ...values, [field.name]: newVal }));
            }}
            onBlur={(event) => {
              commitField(field, event.target.value);
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter") (event.target as HTMLInputElement).blur();
            }}
          />
        ) : field.kind === "coverage_type" ? (
          (() => {
            const isMmipInsurer = /mmip|motor insurance pool/i.test(String(formValues["insurance_company"] || ""));
            return (
              <div className="grid gap-1">
                <Input
                  list="coverage-type-presets"
                  value={formValues[field.name] ?? ""}
                  placeholder={isMmipInsurer ? "Third Party (MMIP)" : "Comprehensive, TPFT, Third Party, N/A, TBA..."}
                  className="text-xs font-medium"
                  onChange={(event) => {
                    const newVal = event.target.value;
                    if (previousValuesRef.current[field.name] === undefined) {
                      previousValuesRef.current[field.name] = formValues[field.name] || "";
                    }
                    setFormValues((values) => ({ ...values, [field.name]: newVal }));
                  }}
                  onBlur={(event) => {
                    const rawVal = event.target.value;
                    const trimmedUpper = rawVal.trim().toUpperCase();
                    const finalVal =
                      isMmipInsurer && trimmedUpper !== "" && trimmedUpper !== "N/A" && trimmedUpper !== "TBA"
                        ? "Third Party"
                        : rawVal;
                    if (finalVal !== rawVal) {
                      setFormValues((values) => ({ ...values, [field.name]: finalVal }));
                    }
                    commitField(field, finalVal);
                  }}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") (event.target as HTMLInputElement).blur();
                  }}
                />
                {isMmipInsurer ? (
                  <span className="text-[10px] font-semibold text-amber-700">
                    MMIP policy: defaults to Third Party (or set N/A / TBA / blank).
                  </span>
                ) : null}
              </div>
            );
          })()
        ) : (
          <span className="relative">
            {field.kind === "money" || field.kind === "total" ? (
              <span className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-xs font-bold text-[var(--rl-text-muted)]">
                RM
              </span>
            ) : null}
            <Input
              disabled={
                (field.name === "roadtax" && formValues.include_road_tax === "false") ||
                (field.name === "service_fee" && formValues.include_runner_fee === "false")
              }
              value={
                field.name === "roadtax" && formValues.include_road_tax === "false"
                  ? "0.00"
                  : field.name === "service_fee" && formValues.include_runner_fee === "false"
                  ? "0.00"
                  : field.kind === "total"
                  ? (formValues[field.name] !== undefined && formValues[field.name] !== "" ? formValues[field.name] : (previewFields[field.name] || ""))
                  : formValues[field.name] ?? ""
              }
              placeholder={
                field.name === "valid_until"
                  ? "e.g. 6 December 2026 or 06-12-2026"
                  : empty
                  ? "Missing"
                  : field.name === "engine_cc"
                  ? isCurrentEV
                    ? "150 kW"
                    : "1498 CC"
                  : ""
              }
              list={field.name === "insurance_company" ? "company-suggestions" : undefined}
              className={`${
                field.kind === "money" || field.kind === "total"
                  ? "pl-8 text-xs font-mono font-medium"
                  : "text-xs font-medium"
              } ${
                field.name === "total_amount"
                  ? "font-bold text-[var(--rl-red)] bg-red-50/40 border-red-200"
                  : ""
              } ${needsCheck ? "border-amber-400 bg-amber-50/50 ring-1 ring-amber-300" : ""} disabled:bg-gray-100 disabled:text-gray-400 disabled:cursor-not-allowed`}
              onChange={(event) => {
                const newVal = event.target.value;
                if (previousValuesRef.current[field.name] === undefined) {
                  previousValuesRef.current[field.name] = formValues[field.name] || "";
                }
                setFormValues((values) => ({ ...values, [field.name]: newVal }));
              }}
              onBlur={(event) => {
                const val = event.target.value;
                commitField(field, val);

                // Cross-sync customer name and insured name cleanly
                if (field.name === "insured_name" && formValues["customer_name"] !== val) {
                  setFormValues((v) => ({ ...v, customer_name: val }));
                  commitFieldDirectly("customer_name", val);
                } else if (field.name === "customer_name" && formValues["insured_name"] !== val) {
                  setFormValues((v) => ({ ...v, insured_name: val }));
                  commitFieldDirectly("insured_name", val);
                }

                // Format engine CC when modified (skip EV kW and Commercial Lorry KG capacities)
                if (field.name === "engine_cc" || field.name === "car_model") {
                  const vtypeVal = String(
                    formValues["vehicle_type"] ||
                      (workspace.fields?.vehicle_type as WorkspaceField | undefined)?.value ||
                      ""
                  );
                  const currentModel = field.name === "car_model" ? val : formValues["car_model"] || "";
                  const currentCCInput = field.name === "engine_cc" ? val : formValues["engine_cc"] || "";
                  const isEvVehicle =
                    isCurrentEV ||
                    Boolean(detectEVCategory(formValues["car_brand"] || "", currentModel, currentCCInput));
                  const isLorryVehicle =
                    /lorry|truck|commercial|haulage|trailer/i.test(vtypeVal) ||
                    /\b(?:kg|ton|tons|tonne|tonnes|mt)\b/i.test(currentCCInput);
                  const hasExplicitNonCCUnit = /\b(?:kw|kwh|watt|watts|w|kg|kgs|kgm|ton|tons|tonne|tonnes|mt|tan|hp|bhp|ps)\b/i.test(currentCCInput);

                  if (!isEvVehicle && !isLorryVehicle && !hasExplicitNonCCUnit) {
                    const currentCCStr =
                      currentCCInput ||
                      (field.name === "car_model" ? inferCCFromCarModel(val)?.toString() : null);
                    const rawParsed = currentCCStr
                      ? parseFloat(String(currentCCStr).replace(/[^0-9.]/g, ""))
                      : null;
                    if (rawParsed && rawParsed > 0 && rawParsed <= 7000) {
                      const parsedCC = Math.round(rawParsed);
                      if (!currentCCInput || !currentCCInput.toUpperCase().includes("CC")) {
                        const formatted = `${parsedCC} CC`;
                        setFormValues((values) => ({ ...values, engine_cc: formatted }));
                        commitFieldDirectly("engine_cc", formatted);
                      }
                    }
                  }
                }
              }}
              onKeyDown={(event) => {
                if (event.key === "Enter") (event.target as HTMLInputElement).blur();
              }}
            />
          </span>
        )}
        {field.name === "valid_until" && (() => {
          const valField = workspace.fields?.valid_until as WorkspaceField | undefined;
          const isManualToday =
            valField?.source === "manual" ||
            valField?.source === "manual_clear" ||
            isFieldModified("valid_until");
          const companyLabel = String(
            workspace.pinned_names?.company_name ||
              formValues.insurance_company ||
              workspace.fields?.insurance_company?.value ||
              ""
          );
          const isStmbRule =
            valField?.source === "workspace_today_stmb_1d" ||
            /\bSTMB\b|SYARIKAT[\s_-]+TAKAFUL|^\s*TAKAFUL[\s_-]+MALAYSIA(?:\b|$)/i.test(companyLabel);
          const baseDateLabel = valField?.base_date
            ? formatShortIssueDate(String(valField.base_date))
            : "";
          return (
            <span className="text-[10px] font-medium text-[var(--rl-text-muted)]">
              {isManualToday
                ? isStmbRule
                  ? "Custom for today · resets to today (STMB · 1 day) next day"
                  : "Custom for today · resets to today (+6d) next day"
                : isStmbRule
                ? baseDateLabel
                  ? `Auto-set from today: ${baseDateLabel} (STMB · 1 day)`
                  : "Auto-set from today (STMB · 1 day)"
                : baseDateLabel
                ? `Auto-set from today: ${baseDateLabel} (+6d)`
                : "Auto-set from today (+6d)"}
            </span>
          );
        })()}
      </label>
    );
  };

  return (
    <Card className="rl-tour-fields grid gap-3 p-4">
      <div className="flex flex-wrap items-center justify-between border-b border-[var(--rl-border)] pb-2 gap-2">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-sm font-bold text-[var(--rl-text-strong)]">Extracted values</h2>
            <Badge variant="success">Gemini AI Active</Badge>
          </div>
          <p className="text-xs text-[var(--rl-text-muted)]">Verified quotation details formatted for the master template.</p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="secondary"
            onClick={handleCopyExtractedInfo}
            className="h-7 text-xs font-semibold gap-1.5"
            title="Copy all extracted policy, vehicle, and extra benefit information to clipboard"
          >
            {copiedInfo ? <Check size={13} weight="bold" className="text-emerald-600" /> : <Copy size={13} weight="bold" />}
            <span>{copiedInfo ? "Copied Info!" : "Copy Info"}</span>
          </Button>
          <GeminiQuotaInfoButton quota={geminiQuotaInfo} />
          <Badge variant="default">{PRIMARY_POLICY_FIELDS.length + PRICING_FIELDS.length} fields</Badge>
          <button
            type="button"
            onClick={() => setExtractedValuesCollapsed((v) => !v)}
            className="flex items-center gap-1 rounded-[var(--rl-radius-sm)] px-2 py-0.5 text-xs font-semibold text-[var(--rl-text-muted)] hover:bg-gray-100 hover:text-[var(--rl-text-strong)] transition-colors"
            title={extractedValuesCollapsed ? "Expand Extracted Values" : "Collapse Extracted Values"}
          >
            {extractedValuesCollapsed ? <CaretDown size={14} weight="bold" /> : <CaretUp size={14} weight="bold" />}
            <span>{extractedValuesCollapsed ? "Expand" : "Collapse"}</span>
          </button>
        </div>
      </div>

      {extractedValuesCollapsed ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded bg-gray-50 p-2.5 text-xs">
          <div>
            <span className="text-[var(--rl-text-muted)]">Plate:</span>{" "}
            <strong className="text-[var(--rl-text-strong)] font-mono">{formValues.vehicle_no || "—"}</strong>
          </div>
          <div>
            <span className="text-[var(--rl-text-muted)]">Insured:</span>{" "}
            <strong className="text-[var(--rl-text-strong)] truncate max-w-[140px] inline-block align-bottom">
              {formValues.customer_name || "—"}
            </strong>
          </div>
          <div>
            <span className="text-[var(--rl-text-muted)]">TOTAL PAYABLE:</span>{" "}
            <strong className="text-[var(--rl-red)] font-mono font-bold">
              RM {previewFields["total_amount"] || formValues.total_amount || "0.00"}
            </strong>
          </div>
        </div>
      ) : (
        <>
          {/* Section 1: Top Header & Identity */}
          <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-gray-50/70 p-3 grid gap-3 sm:grid-cols-2">
            {HEADER_IDENTITY_FIELDS.map((field) => renderField(field, false))}
          </div>

          {/* Section 2: Vehicle Information (车辆资料) */}
          <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-3.5 grid gap-3">
            <div className="flex items-center justify-between border-b border-gray-200 pb-1.5">
              <span className="font-bold text-xs text-[var(--rl-text-strong)] uppercase tracking-wider">
                Vehicle Information (车辆资料)
              </span>
              <span className="text-[10px] text-gray-500 font-medium">8 Canonical Fields</span>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              {VEHICLE_INFO_FIELDS.map((field) => renderField(field, false))}
            </div>
            <div className="pt-2 border-t border-gray-100 grid gap-3 sm:grid-cols-2">
              {AUXILIARY_VEHICLE_FIELDS.map((field) => renderField(field, false))}
            </div>
          </div>

          {/* Section 3: Premium Summary (保费) */}
          <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-gray-50/80 p-3.5 grid gap-3">
            <div className="flex flex-wrap items-center justify-between border-b border-gray-200/80 pb-2 gap-2">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="font-bold text-xs text-[var(--rl-text-strong)] uppercase tracking-wider">
                  Premium Summary (保费)
                </span>
                <span className="text-[10px] text-emerald-800 bg-emerald-50 border border-emerald-200 font-semibold px-2 py-0.5 rounded-md">
                  Active in Quotation
                </span>
                <button
                  type="button"
                  onClick={toggleRoundTotal}
                  className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[10px] font-bold transition-all shadow-2xs cursor-pointer ${
                    roundTotal
                      ? "bg-emerald-600 text-white border border-emerald-700"
                      : "bg-white text-gray-700 border border-gray-300 hover:bg-gray-100"
                  }`}
                  title="Round up to next 5 sen (e.g. 0.14 -> 0.15, 0.17 -> 0.20, 45.97 -> 46.00). Click Save & Sync to save."
                >
                  <Check size={11} weight="bold" className={roundTotal ? "opacity-100" : "opacity-0"} />
                  <span>Round Off (5 sen)</span>
                </button>
              </div>
              <p className="text-[11px] text-[var(--rl-text-muted)]">
                Net Premium + Road Tax + Runner Fee = Total Payable
              </p>
            </div>

            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {PRICING_FIELDS.map((field) => renderField(field, true))}
            </div>

            {onApplyMotorDiscountPct && (
              <WorkspaceDiscountControl
                currentPct={
                  parseFloat(
                    String(
                      workspace.discount_summary?.motor_discount_pct ||
                        previewFields.motor_discount_pct ||
                        (workspace.fields?.motor_discount_pct as WorkspaceField | undefined)?.value ||
                        "0"
                    )
                  ) || 0
                }
                effectiveDiscount={
                  workspace.discount_summary?.effective_discount || previewFields.effective_discount || null
                }
                netMotorPremium={
                  workspace.discount_summary?.net_motor_premium || previewFields.net_motor_premium || null
                }
                isLinkedToComparison={Boolean(workspace.tenure_id)}
                saving={savingDiscount}
                onApplyDiscountPct={onApplyMotorDiscountPct}
              />
            )}
          </div>
          <datalist id="company-suggestions">
            {companies.map((c) => (
              <option key={c.id} value={c.name} />
            ))}
          </datalist>
          <datalist id="coverage-type-presets">
            <option value="Comprehensive" />
            <option value="Third Party Fire &amp; Theft" />
            <option value="Third Party" />
            <option value="N/A" />
            <option value="TBA" />
          </datalist>
          <datalist id="valuation-type-presets">
            <option value="Market Value" />
            <option value="Agreed Value" />
            <option value="Not Applicable" />
            <option value="N/A" />
            <option value="TBA" />
          </datalist>
          <p className="text-[11px] text-[var(--rl-text-muted)]">
            Amounts are formatted in RM. Totals compute automatically from premium, road tax, and runner fee.
          </p>
        </>
      )}
    </Card>
  );
}
