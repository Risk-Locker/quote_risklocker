"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  useWorkspaceActions,
  useWorkspaceData,
  useWorkspaceMutation,
} from "@/components/session-workspace/provider";
import type { WorkspaceField } from "@/components/session-workspace/types";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { formatValidityDisplayDate } from "@/lib/quotation-date";
import { roundUp5Sen } from "@/lib/quotation-rounding";
import type { FieldVisibilityMap } from "@/lib/quotation-field-visibility";
import {
  FORM_FIELDS,
  type FieldKind,
  type FormField,
  detectEVCategory,
  isNonSaloonCarModel,
  inferCCFromCarModel,
} from "./policy-fields-card";

export const LEARNABLE = new Map<string, string>([
  ["car_brand", "car_brand"],
  ["car_model", "car_model"],
]);

export function formatMoney(raw: string | null | undefined): string {
  const number = Number(String(raw ?? "").replace(/[^0-9.-]/g, ""));
  return Number.isFinite(number)
    ? number.toLocaleString("en-MY", { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    : "";
}

export function formatDate(raw: string | null | undefined): string {
  return formatValidityDisplayDate(raw);
}

export function formatCoverPeriod(raw: string | null | undefined): string {
  const value = String(raw ?? "").trim();
  if (value.includes(" to ")) {
    const [start, end] = value.split(" to ");
    return `${formatDate(start)} to ${formatDate(end)}`;
  }
  return value;
}

export function displayValue(kind: FieldKind, value: string | null | undefined): string {
  if (value === null || value === undefined || String(value).trim() === "") return "";
  const trimmed = String(value).trim();
  const upper = trimmed.toUpperCase();
  if (upper === "N/A" || upper === "NA") return "N/A";
  if (upper === "TBA" || upper === "TBD" || upper === "NIL" || upper === "-") return upper;
  if (kind === "money" || kind === "total") return formatMoney(trimmed);
  if (kind === "date") return formatDate(trimmed);
  return String(value);
}

export interface UseReviewWorkspaceStateProps {
  id?: string;
  companies?: Array<{ id: string; name: string }>;
  pinCatalog?: (
    companyId: string,
    productId?: string | null,
    tierId?: string | null,
    options?: { stageOnly?: boolean }
  ) => Promise<void>;
}

export function useReviewWorkspaceState(props: UseReviewWorkspaceStateProps = {}) {
  const { companies = [], pinCatalog, id: sessionIdProp } = props;
  const { workspace } = useWorkspaceData();
  const { decideField, save, queueOperation } = useWorkspaceActions();
  const mutation = useWorkspaceMutation();

  const [formValues, setFormValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(FORM_FIELDS.map((field) => [field.name, ""]))
  );
  const [actionError, setActionError] = useState<string | null>(null);
  const [toastMessage, setToastMessage] = useState<string | null>(null);
  const [savingDiscount, setSavingDiscount] = useState(false);
  const [markCheckedModalOpen, setMarkCheckedModalOpen] = useState(false);
  const [markingChecked, setMarkingChecked] = useState(false);
  const [markCheckedError, setMarkCheckedError] = useState<string | null>(null);
  const [tenureStageOverride, setTenureStageOverride] = useState<string | null>(null);
  const [checkedMetaOverride, setCheckedMetaOverride] = useState<{
    checked_at: string | null;
    checked_by: string | null;
  } | null>(null);
  const [sessionCheckedOverride, setSessionCheckedOverride] = useState<{
    checked_at: string | null;
    checked_by: string | null;
  } | null>(null);

  useEffect(() => {
    if (!toastMessage) return;
    const timer = window.setTimeout(() => {
      setToastMessage(null);
    }, 4500);
    return () => window.clearTimeout(timer);
  }, [toastMessage]);

  // Sync highlight tracking
  const [syncHighlight, setSyncHighlight] = useState<{
    field: "vehicle_type" | "product_package";
    prev: string;
    next: string;
    timestamp: number;
  } | null>(null);

  // Rounding and Schedule Toggles
  const [roundTotal, setRoundTotal] = useState<boolean>(() =>
      (workspace?.display_options as Record<string, unknown> | undefined)?.round_total === true
  );
  const [showDesign2Schedule, setShowDesign2Schedule] = useState<boolean>(() =>
    Boolean((workspace?.display_options as Record<string, unknown> | undefined)?.include_benefit_schedule)
  );
  const [extrasDisplayMode, setExtrasDisplayMode] = useState<"itemized" | "lump_sum" | "none">(() => {
    const mode = (workspace?.display_options as Record<string, unknown> | undefined)?.extras_mode;
    if (mode === "none" || mode === "lump_sum" || mode === "itemized") return mode;
    return "itemized";
  });
  const [fieldVisibility, setFieldVisibility] = useState<FieldVisibilityMap>(() => {
    const raw = (workspace?.display_options as Record<string, unknown> | undefined)?.field_visibility;
    return raw && typeof raw === "object" ? (raw as FieldVisibilityMap) : {};
  });

  const previousValuesRef = useRef<Record<string, string>>({});
  const lastSyncedRevisionRef = useRef<number | null>(null);
  const lastFormSyncKeyRef = useRef<string | null>(null);
  const wasDirtyRef = useRef<boolean>(false);

  /** Staged draft buffer: edits stay local until explicit Save & Sync or pre-flight export. */
  const scheduleSave = useCallback(() => {
    // Deliberately no silent 800ms auto-PATCH so partial edits never cross-sync mid-editing.
  }, []);

  useEffect(() => {
    if (workspace?.display_options) {
      if (lastSyncedRevisionRef.current === null || workspace.revision !== lastSyncedRevisionRef.current) {
        lastSyncedRevisionRef.current = workspace.revision;
        if ("round_total" in workspace.display_options) {
          setRoundTotal((workspace.display_options as Record<string, unknown>).round_total === true);
        }
        if ("include_benefit_schedule" in workspace.display_options) {
          setShowDesign2Schedule(Boolean((workspace.display_options as Record<string, unknown>).include_benefit_schedule));
        }
        if ("extras_mode" in workspace.display_options) {
          const mode = (workspace.display_options as Record<string, unknown>).extras_mode;
          if (mode === "none" || mode === "lump_sum" || mode === "itemized") {
            setExtrasDisplayMode(mode);
          }
        }
        if ("field_visibility" in workspace.display_options) {
          const rawFv = (workspace.display_options as Record<string, unknown>).field_visibility;
          setFieldVisibility(rawFv && typeof rawFv === "object" ? (rawFv as FieldVisibilityMap) : {});
        } else {
          setFieldVisibility({});
        }
      }
    }
  }, [workspace?.display_options, workspace?.revision]);

  const toggleFieldVisibility = useCallback(
    (fieldKey: string, mode: "hide_row" | "hide_value") => {
      setFieldVisibility((prev) => {
        const current = prev[fieldKey] || {};
        const nextRule = {
          hide_row: mode === "hide_row" ? !Boolean(current.hide_row) : Boolean(current.hide_row),
          hide_value: mode === "hide_value" ? !Boolean(current.hide_value) : Boolean(current.hide_value),
        };
        const nextMap: FieldVisibilityMap = { ...prev };
        if (nextRule.hide_row || nextRule.hide_value) {
          nextMap[fieldKey] = nextRule;
        } else {
          delete nextMap[fieldKey];
        }
        queueOperation(
          { op: "update_display_options", options: { field_visibility: nextMap } },
          "display_options"
        );
        scheduleSave();
        return nextMap;
      });
    },
    [queueOperation, scheduleSave]
  );

  const effectiveDisplayOptions = useMemo(
    () => ({
      ...((workspace?.display_options as Record<string, unknown> | undefined) || {}),
      round_total: roundTotal,
      include_benefit_schedule: showDesign2Schedule,
      extras_mode: extrasDisplayMode,
      field_visibility: fieldVisibility,
    }),
    [workspace?.display_options, roundTotal, showDesign2Schedule, extrasDisplayMode, fieldVisibility]
  );

  const handleExtrasDisplayModeChange = useCallback(
    (mode: "itemized" | "lump_sum" | "none") => {
      setExtrasDisplayMode(mode);
      queueOperation(
        { op: "update_display_options", options: { extras_mode: mode } },
        "display_options"
      );
      scheduleSave();
    },
    [queueOperation, scheduleSave]
  );

  const toggleDesign2Schedule = useCallback(() => {
    const nextVal = !showDesign2Schedule;
    setShowDesign2Schedule(nextVal);
    queueOperation(
      { op: "update_display_options", options: { include_benefit_schedule: nextVal } },
      "display_options"
    );
    scheduleSave();
  }, [showDesign2Schedule, queueOperation, scheduleSave]);

  const toggleRoundTotal = useCallback(() => {
    const nextVal = !roundTotal;
    setRoundTotal(nextVal);
    setFormValues((prev) => ({ ...prev, total_amount: "" }));
    decideField("total_amount", "clear", "");
    queueOperation(
      { op: "update_display_options", options: { round_total: nextVal } },
      "display_options"
    );
    setToastMessage(
      nextVal
        ? "5-sen Round Off enabled (staged). Click Save & Sync to apply."
        : "Exact sen display enabled (staged). Click Save & Sync to apply."
    );
  }, [roundTotal, decideField, queueOperation]);

  const getDetectedValue = useCallback((fieldName: string): string => {
    if (!workspace?.fields) return "";
    const f = workspace.fields[fieldName] as (WorkspaceField & { detected_value?: string }) | undefined;
    let det = f?.detected_value ?? f?.value ?? "";
    if (fieldName === "sum_insured" && !det) {
      const covF = workspace.fields["coverage_amount"] as (WorkspaceField & { detected_value?: string }) | undefined;
      det = covF?.detected_value ?? covF?.value ?? "";
    }
    const formField = FORM_FIELDS.find((item) => item.name === fieldName);
    return displayValue(formField?.kind || "text", det);
  }, [workspace?.fields]);

  const isFieldModified = useCallback((fieldName: string): boolean => {
    const current = String(formValues[fieldName] ?? "").trim();
    const detected = String(getDetectedValue(fieldName)).trim();
    const prev = String(previousValuesRef.current[fieldName] ?? "").trim();
    if (current === "" && detected === "") return false;
    return (detected !== "" && current !== detected) || (prev !== "" && current !== prev);
  }, [formValues, getDetectedValue]);

  // Derived preview fields with Bug FE-01 Fix: Zero direct mutation of formValues inside useMemo
  const previewFields = useMemo(() => {
    const fields: Record<string, string> = {};
    if (workspace?.fields) {
      for (const [name, field] of Object.entries(workspace.fields)) {
        fields[name] = String(field?.value ?? "");
      }
    }
    // Overlay real-time active form values on every keystroke (including explicit empty clears "")
    for (const [name, val] of Object.entries(formValues)) {
      if (val !== undefined && val !== null) {
        fields[name] = String(val);
      }
    }

    // Quotation reference aliases
    const qref =
      formValues["quotation_reference"] !== undefined
        ? String(formValues["quotation_reference"])
        : fields["quotation_reference"] || fields["quotation_ref"] || "";
    fields["quotation_reference"] = qref;
    fields["quotation_ref"] = qref;
    fields["quote_ref"] = qref;
    fields["reference_no"] = qref;

    // Validity date aliases
    if (formValues["valid_until"] !== undefined) {
      const vDate = String(formValues["valid_until"]);
      fields["valid_until"] = vDate;
      fields["quotation_validity"] = vDate;
      fields["validity_date"] = vDate;
    }

    // Vehicle plate aliases (never suppress empty clears or 'N/A' / custom text)
    const plate = formValues["vehicle_no"] !== undefined ? String(formValues["vehicle_no"]) : (fields["vehicle_no"] || "");
    fields["vehicle_no"] = plate;
    fields["vehicle_plate"] = plate;
    fields["car_plate"] = plate;
    fields["plate_no"] = plate;

    // Customer & excess aliases
    if (formValues["customer_name"] !== undefined) {
      fields["customer_name"] = String(formValues["customer_name"]);
      fields["insured_name"] = String(formValues["customer_name"]);
    }
    if (formValues["excess_amount"] !== undefined) {
      const ex = String(formValues["excess_amount"]);
      fields["excess_amount"] = ex;
      fields["policy_excess"] = ex;
      fields["excess"] = ex;
    }

    // Insurer name aliases
    const companyName = workspace?.pinned_names?.company_name || "";
    const effectiveCompany =
      formValues["insurance_company"] !== undefined
        ? String(formValues["insurance_company"])
        : (fields["insurance_company"] || companyName);
    const upperCompany = effectiveCompany.toUpperCase();
    fields["insurance_company"] = upperCompany;
    fields["insurance_name"] = upperCompany;
    fields["company_name"] = upperCompany;
    fields["insurer_name"] = upperCompany;

    // Sum insured / coverage amount
    const sumIns =
      formValues["sum_insured"] !== undefined
        ? String(formValues["sum_insured"])
        : (fields["sum_insured"] || fields["coverage_amount"] || "");
    fields["sum_insured"] = sumIns;
    fields["coverage_amount"] = sumIns;

    // Engine CC aliases
    const cc = formValues["engine_cc"] !== undefined ? String(formValues["engine_cc"]) : (fields["engine_cc"] || "");
    fields["engine_cc"] = cc;
    fields["vehicle_cc"] = cc;
    fields["engine_capacity"] = cc;

    // NCD aliases
    const ncd =
      formValues["ncd_percent"] !== undefined
        ? String(formValues["ncd_percent"])
        : (fields["ncd_percent"] || fields["ncd_percentage"] || "");
    fields["ncd_percent"] = ncd;
    fields["ncd_percentage"] = ncd;

    // Premium aliases (respect explicit clears/edits in formValues)
    const prem =
      formValues["premium"] !== undefined
        ? String(formValues["premium"])
        : (fields["premium"] || formValues["coverage_premium"] || fields["coverage_premium"] || "");
    fields["premium"] = prem;
    fields["coverage_premium"] = prem;
    fields["basic_premium_vehicle"] = prem;

    // Road tax aliases
    const custName = formValues["insured_name"] || formValues["customer_name"] || fields["insured_name"] || fields["customer_name"] || "";
    const clientType = formValues["client_type"] || fields["client_type"] || "";
    const isExplicitPrivate = String(clientType).toLowerCase().includes("individual") || String(clientType).toLowerCase().includes("private");
    const isCorpName = /(SDN\s*BHD|BHD|ENTERPRISE|TRADING|LTD|LLC|PLT|COMPANY|ENT\.|CORP|HOLDINGS|CO\.)/i.test(String(custName));
    const isCorp = !isExplicitPrivate && (String(clientType).toLowerCase().includes("company") || String(clientType).toLowerCase().includes("corp") || isCorpName);

    const carModel = formValues["car_model"] || fields["car_model"] || "";
    const carBrand = formValues["car_brand"] || fields["car_brand"] || (workspace?.fields?.car_brand as WorkspaceField | undefined)?.value || "";
    let rtax =
      formValues["roadtax"] !== undefined
        ? String(formValues["roadtax"])
        : (fields["roadtax"] || formValues["road_tax_amount"] || fields["road_tax_amount"] || "");
    const ccStr = formValues["engine_cc"] || fields["engine_cc"] || "";
    let vtype = formValues["vehicle_type"] || fields["vehicle_type"] || "Car";
    const evCat = detectEVCategory(carBrand, carModel, ccStr);

    const hasExplicitVtype = !!(formValues["vehicle_type"] || (workspace?.fields?.vehicle_type as WorkspaceField | undefined)?.value);
    if (!hasExplicitVtype) {
      if (vtype.startsWith("EV") || evCat) {
        vtype = vtype.startsWith("EV") ? vtype : (evCat || "EVSaloonCar");
        // FIX FE-01: Compute derived value purely on fields, eliminate direct mutation of formValues
        fields["vehicle_type"] = vtype;
      } else if (isNonSaloonCarModel(carModel) || vtype.toLowerCase().includes("nonsaloon") || vtype.toLowerCase().includes("non-saloon") || vtype.toLowerCase().includes("suv") || vtype.toLowerCase().includes("mpv")) {
        vtype = "NonSaloonCar";
        // FIX FE-01: Compute derived value purely on fields, eliminate direct mutation of formValues
        fields["vehicle_type"] = "NonSaloonCar";
      } else if (isCorp && (vtype === "Car" || vtype.toLowerCase().includes("saloon"))) {
        vtype = "CompanyCar";
        // FIX FE-01: Compute derived value purely on fields, eliminate direct mutation of formValues
        fields["vehicle_type"] = "CompanyCar";
      }
    }

    const isEV = vtype.startsWith("EV");
    const rawParsed = ccStr ? parseFloat(String(ccStr).replace(/[^0-9.]/g, "")) : (isEV ? null : inferCCFromCarModel(carModel));
    const rawStoredRT = (workspace?.fields?.roadtax as WorkspaceField | undefined)?.value;
    const hasStoredRT = rawStoredRT !== undefined && rawStoredRT !== null && String(rawStoredRT).trim() !== "";
    const hasFormRT = formValues["roadtax"] !== undefined && formValues["roadtax"] !== null;
    if (hasStoredRT && !hasFormRT) {
      rtax = String(rawStoredRT);
    }
    const includeRt =
      formValues["include_road_tax"] !== undefined && formValues["include_road_tax"] !== ""
        ? formValues["include_road_tax"] !== "false"
        : workspace?.display_options?.include_road_tax !== false;
    const includeRf =
      formValues["include_runner_fee"] !== undefined && formValues["include_runner_fee"] !== ""
        ? formValues["include_runner_fee"] !== "false"
        : workspace?.display_options?.include_runner_fee !== false;
    const effectiveRtax = includeRt ? rtax : "0.00";
    if (effectiveRtax !== undefined && effectiveRtax !== null && String(effectiveRtax).trim() !== "") {
      fields["roadtax"] = String(effectiveRtax);
      fields["road_tax_amount"] = String(effectiveRtax);
    }

    // Runner / Service fee aliases
    const rawFormSf =
      formValues["service_fee"] !== undefined
        ? formValues["service_fee"]
        : (fields["service_fee"] || formValues["runner_fee"] || fields["runner_fee"] || "");
    const sfee = includeRf ? String(rawFormSf) : "0.00";
    if (sfee !== "") {
      fields["service_fee"] = sfee;
      fields["runner_fee"] = sfee;
    }

    // Live staged calculation (matches backend `adjusted_total_text` + 5-sen ceiling rounding)
    const parseMoneyNum = (raw: unknown): number => {
      const cleaned = String(raw ?? "").replace(/[^0-9.-]/g, "");
      if (!cleaned) return 0;
      const n = Number(cleaned);
      return Number.isFinite(n) ? n : 0;
    };
    const totalField = workspace?.fields?.total_amount as WorkspaceField | undefined;
    const isManualTotal =
      (totalField?.decision?.decision === "edit" && Boolean(totalField?.value)) ||
      (formValues["total_amount"] !== undefined &&
        formValues["total_amount"] !== "" &&
        formValues["total_amount"] !== displayValue("money", totalField?.value ?? ""));

    const rawPremNum = parseMoneyNum(fields["premium"]);
    const extrasTotal = (workspace?.extras || []).reduce((acc, ex: any) => {
      if (ex?.included_in_premium) {
        return acc + Math.max(0, parseMoneyNum(ex?.unapplied_amount));
      }
      const amt = ex?.price?.amount ?? ex?.price?.value;
      return acc + Math.max(0, parseMoneyNum(amt));
    }, 0);
    const grossPremNum = Math.max(0, Math.round((rawPremNum + extrasTotal) * 100) / 100);
    const pctDisc = parseMoneyNum(workspace?.discount_summary?.motor_discount_pct ?? fields["motor_discount_pct"]);
    const flatDisc = parseMoneyNum(workspace?.discount_summary?.flat_discount_amount ?? fields["quotation_discount"]);
    const effDisc =
      pctDisc > 0
        ? Math.min(grossPremNum, Math.round(grossPremNum * (pctDisc / 100) * 100) / 100)
        : Math.min(grossPremNum, Math.max(0, flatDisc));
    const netMotorNum = Math.max(0, Math.round((grossPremNum - effDisc) * 100) / 100);
    const dispNetMotor = roundTotal ? roundUp5Sen(netMotorNum) : netMotorNum;
    const rtNum = includeRt ? Math.max(0, parseMoneyNum(effectiveRtax)) : 0;
    const sfNum = includeRf ? Math.max(0, parseMoneyNum(sfee)) : 0;
    const rawComputedTotal = Math.round((dispNetMotor + rtNum + sfNum) * 100) / 100;
    const computedTotal = roundTotal ? roundUp5Sen(rawComputedTotal) : rawComputedTotal;

    const effTotal =
      isManualTotal && formValues["total_amount"]
        ? (roundTotal ? formatMoney(String(roundUp5Sen(formValues["total_amount"]))) : formValues["total_amount"])
        : rawPremNum > 0 || extrasTotal > 0
        ? computedTotal.toFixed(2)
        : (formValues["total_amount"] || workspace?.total_premium_adjusted || fields["total_amount"] || "");

    if (fields["premium"]) {
      fields["insurance_premium_total"] = fields["premium"];
    }

    // Validity date aliases (respect explicit clearing in formValues)
    const hasFormValidUntil = formValues["valid_until"] !== undefined && formValues["valid_until"] !== null;
    const vUntil = hasFormValidUntil
      ? String(formValues["valid_until"])
      : (fields["valid_until"] || formValues["quotation_validity"] || fields["quotation_validity"] || "");
    fields["valid_until"] = vUntil;
    fields["quotation_validity"] = vUntil;

    // Authorized Driver aliases
    const authDriver = formValues["authorized_driver"] || fields["authorized_driver"] || "";
    if (authDriver) {
      fields["authorized_driver"] = authDriver;
      fields["authorised_driver"] = authDriver;
    } else {
      const allText = JSON.stringify(fields).toLowerCase();
      const resolvedDriver = (allText.includes("named driver") || allText.includes("named_driver")) ? "Named Driver" : "All Driver";
      fields["authorized_driver"] = resolvedDriver;
      fields["authorised_driver"] = resolvedDriver;
    }

    if (workspace?.discount_summary) {
      fields["motor_discount_pct"] = workspace.discount_summary.motor_discount_pct;
      fields["motor_discount_amount"] = workspace.discount_summary.pct_discount_amount;
      fields["quotation_discount"] = workspace.discount_summary.flat_discount_amount;
      fields["effective_discount"] = effDisc.toFixed(2);
      fields["net_motor_premium"] = dispNetMotor.toFixed(2);
    }

    fields["total_amount"] = effTotal;
    fields["total_premium_adjusted"] = effTotal;
    return fields;
  }, [workspace?.fields, workspace?.discount_summary, workspace?.total_premium_adjusted, workspace?.extras, workspace?.pinned_names?.company_name, workspace?.display_options, formValues, roundTotal]);

  function commitField(field: FormField, explicitValue?: string) {
    const current = explicitValue !== undefined ? explicitValue : formValues[field.name];
    if (current === undefined) return;

    if (current.trim() === "") {
      decideField(field.name, "clear", "");
    } else {
      decideField(field.name, "edit", current);
    }

    if (field.name === "sum_insured") {
      if (current.trim() === "") {
        decideField("coverage_amount", "clear", "");
      } else {
        decideField("coverage_amount", "edit", current);
      }
    }

    if (field.name === "insurance_company" && pinCatalog) {
      const match = companies.find(
        (c) => c.name.toLowerCase().trim() === current.toLowerCase().trim()
      );
      if (match && match.id !== workspace?.pinned.company_id) {
        pinCatalog(match.id);
      }
    }

    if (field.name === "premium" || field.name === "roadtax" || field.name === "service_fee") {
      decideField("total_amount", "clear", "");
    }

    scheduleSave();
  }

  function commitFieldDirectly(name: string, value: string) {
    if (value === undefined) return;
    if (name === "include_road_tax" || name === "include_runner_fee") {
      const boolVal = value !== "false";
      queueOperation(
        { op: "update_display_options", options: { [name]: boolVal } },
        `options.${name}`
      );
      decideField(name, "edit", value);
      decideField("total_amount", "clear", "");
      setFormValues((prev) => ({
        ...prev,
        [name]: value,
      }));
      scheduleSave();
      return;
    }
    if (value.trim() === "") {
      decideField(name, "clear", "");
      if (name === "sum_insured") {
        decideField("coverage_amount", "clear", "");
      }
      scheduleSave();
      return;
    }
    decideField(name, "edit", value);
    if (name === "sum_insured") {
      decideField("coverage_amount", "edit", value);
    }
    if (name === "insurance_company" && pinCatalog) {
      const match = companies.find(
        (c) => c.name.toLowerCase().trim() === value.toLowerCase().trim()
      );
      if (match && match.id !== workspace?.pinned.company_id) {
        pinCatalog(match.id);
      }
    }
    if (name === "premium" || name === "roadtax" || name === "service_fee") {
      decideField("total_amount", "clear", "");
    }
    scheduleSave();
  }

  const handleResetField = useCallback((field: FormField) => {
    const activeSid = sessionIdProp || workspace?.session_id;
    const stampResetActivity = () => {
      if (activeSid) {
        api(`/sessions/${activeSid}/touch-activity`, { method: "POST" }).catch(() => {});
      }
    };
    if (field.name === "total_amount") {
      const resetTotal = previewFields["total_amount"] || "";
      setFormValues((prev) => ({ ...prev, total_amount: resetTotal }));
      decideField("total_amount", "clear", "");
      delete previousValuesRef.current["total_amount"];
      stampResetActivity();
      scheduleSave();
      return;
    }
    const detVal = getDetectedValue(field.name);
    const targetVal = detVal !== "" ? detVal : (previousValuesRef.current[field.name] || "");
    setFormValues((prev) => ({ ...prev, [field.name]: targetVal }));
    commitFieldDirectly(field.name, targetVal);
    if (field.name === "sum_insured") {
      commitFieldDirectly("coverage_amount", targetVal);
    }
    delete previousValuesRef.current[field.name];
    stampResetActivity();
  }, [getDetectedValue, previewFields, decideField, scheduleSave, sessionIdProp, workspace?.session_id]);

  const syncForm = useCallback(() => {
    if (!workspace) return;
    const values: Record<string, string> = {};
    for (const field of FORM_FIELDS) {
      let stored = (workspace.fields[field.name] as WorkspaceField | undefined)?.value;
      if (field.name === "sum_insured") {
        const siField = workspace.fields["sum_insured"] as WorkspaceField | undefined;
        const siCleared = siField?.decision?.decision === "clear";
        if (!siCleared && (stored === null || stored === undefined || String(stored).trim() === "")) {
          const altCov = (workspace.fields["coverage_amount"] as WorkspaceField | undefined)?.value;
          stored = altCov ??
            (workspace.fields["market_value"] as WorkspaceField | undefined)?.value ??
            (workspace.fields["agreed_value"] as WorkspaceField | undefined)?.value;
        }
      }
      if (field.name === "quotation_reference") {
        const qrefField = workspace.fields["quotation_reference"] as WorkspaceField | undefined;
        const qrefManual =
          qrefField?.decision?.decision === "edit" ||
          qrefField?.decision?.decision === "clear" ||
          qrefField?.source === "manual";
        const qrefCandidate = stored || workspace.quotation_ref;
        if (!qrefManual && qrefCandidate && (!stored || !String(stored).startsWith("RL"))) {
          stored = workspace.quotation_ref || stored;
        }
      }
      values[field.name] = displayValue(field.kind, stored ?? null);
    }

    const excessCleared = (workspace.fields?.excess_amount as WorkspaceField | undefined)?.decision?.decision === "clear";
    if (!excessCleared && (!values.excess_amount || values.excess_amount.trim() === "" || values.excess_amount === "—")) {
      values.excess_amount = "0.00";
    }

    if (!values.compulsory_excess || values.compulsory_excess.trim() === "" || values.compulsory_excess === "—") {
      values.compulsory_excess = "0.00";
    }

    // Auto-compute road tax if missing, 0, or corporate mismatch
    const custName = values.insured_name || values.customer_name || (workspace.fields?.insured_name as WorkspaceField | undefined)?.value || "";
    const clientType = values.client_type || (workspace.fields?.client_type as WorkspaceField | undefined)?.value || "";
    const isExplicitPrivate = String(clientType).toLowerCase().includes("individual") || String(clientType).toLowerCase().includes("private");
    const isCorpName = /(SDN\s*BHD|BHD|ENTERPRISE|TRADING|LTD|LLC|PLT|COMPANY|ENT\.|CORP|HOLDINGS|CO\.)/i.test(String(custName));
    const isCorp = !isExplicitPrivate && (String(clientType).toLowerCase().includes("company") || String(clientType).toLowerCase().includes("corp") || isCorpName);

    const carModel = values.car_model || (workspace.fields?.car_model as WorkspaceField | undefined)?.value || "";
    const carBrand = values.car_brand || (workspace.fields?.car_brand as WorkspaceField | undefined)?.value || "";
    let vtype = values.vehicle_type || (workspace.fields?.vehicle_type as WorkspaceField | undefined)?.value || "Car";

    const ccStr = values.engine_cc || (workspace.fields?.engine_cc as WorkspaceField | undefined)?.value || "";
    const evCat = detectEVCategory(carBrand, carModel, ccStr);

    const hasExplicitVtype = !!(values.vehicle_type || (workspace.fields?.vehicle_type as WorkspaceField | undefined)?.value);
    if (!hasExplicitVtype) {
      if (vtype.startsWith("EV") || evCat) {
        vtype = vtype.startsWith("EV") ? vtype : (evCat || "EVSaloonCar");
        values.vehicle_type = vtype;
      } else if (isNonSaloonCarModel(carModel) || vtype.toLowerCase().includes("nonsaloon") || vtype.toLowerCase().includes("non-saloon") || vtype.toLowerCase().includes("suv") || vtype.toLowerCase().includes("mpv")) {
        vtype = "NonSaloonCar";
        values.vehicle_type = "NonSaloonCar";
      } else if (isCorp && (vtype === "Car" || vtype.toLowerCase().includes("saloon"))) {
        vtype = "CompanyCar";
        values.vehicle_type = "CompanyCar";
      } else if (isCorp && vtype === "Motorcycle") {
        vtype = "CompanyMotorcycle";
        values.vehicle_type = "CompanyMotorcycle";
      }
    }
    const nextIsLorry = (vtype || "").toLowerCase() === "lorry" || (vtype || "").toLowerCase() === "evcommercial";
    if (!values.client_type && !isExplicitPrivate && (isCorp || nextIsLorry)) {
      values.client_type = "Company";
    }
    if (!values.ownership_type) {
      const ctRaw = String(values.client_type || (workspace.fields?.client_type as WorkspaceField | undefined)?.value || "").toLowerCase();
      const vtLow = String(vtype || "").toLowerCase();
      if (ctRaw.includes("company") || ctRaw.includes("corp") || vtLow.includes("company") || nextIsLorry) {
        values.ownership_type = "Company";
      } else {
        values.ownership_type = "Private";
      }
    }

    const isEV = vtype.startsWith("EV");
    const hasExplicitEvUnit = /\b(?:kw|kilowatt|watt|watts|w)\b/i.test(String(ccStr));
    const rawParsed = ccStr ? parseFloat(String(ccStr).replace(/,/g, "").replace(/[^0-9.]/g, "")) : (isEV ? null : inferCCFromCarModel(carModel));
    const rawStoredRT = (workspace.fields?.roadtax as WorkspaceField | undefined)?.value;
    const hasStoredRT = rawStoredRT !== undefined && rawStoredRT !== null && String(rawStoredRT).trim() !== "";
    const hasExplicitRT = values.roadtax !== undefined && values.roadtax !== null && String(values.roadtax).trim() !== "";
    if (isEV && rawParsed && rawParsed > 0 && !hasExplicitEvUnit) {
      if (rawParsed >= 1000) {
        values.engine_cc = `${Number.isInteger(rawParsed) ? rawParsed : rawParsed.toFixed(1)} W`;
      } else {
        values.engine_cc = `${Number.isInteger(rawParsed) ? rawParsed : rawParsed.toFixed(1)} kW`;
      }
    }
    if (hasStoredRT && !hasExplicitRT) {
      values.roadtax = String(rawStoredRT);
    }

    const totalField = workspace.fields?.total_amount as WorkspaceField | undefined;
    const isManualTotal = totalField?.decision?.decision === "edit" && totalField?.value;
    if (isManualTotal) {
      values.total_amount = displayValue("money", totalField.value);
    } else if (workspace.total_premium_adjusted) {
      values.total_amount = formatMoney(workspace.total_premium_adjusted);
    } else if (totalField?.value) {
      values.total_amount = displayValue("money", totalField.value);
    }
    if (values.premium) {
      values.insurance_premium_total = values.premium;
    }

    const storedIncRt = (workspace.fields?.include_road_tax as WorkspaceField | undefined)?.value;
    const dispIncRt = workspace.display_options?.include_road_tax;
    if (storedIncRt !== undefined && storedIncRt !== null && String(storedIncRt).trim() !== "") {
      values.include_road_tax = String(storedIncRt).toLowerCase() === "false" ? "false" : "true";
    } else if (dispIncRt !== undefined) {
      values.include_road_tax = dispIncRt === false ? "false" : "true";
    } else {
      values.include_road_tax = "true";
    }

    const storedIncRf = (workspace.fields?.include_runner_fee as WorkspaceField | undefined)?.value;
    const dispIncRf = workspace.display_options?.include_runner_fee;
    if (storedIncRf !== undefined && storedIncRf !== null && String(storedIncRf).trim() !== "") {
      values.include_runner_fee = String(storedIncRf).toLowerCase() === "false" ? "false" : "true";
    } else if (dispIncRf !== undefined) {
      values.include_runner_fee = dispIncRf === false ? "false" : "true";
    } else {
      values.include_runner_fee = "true";
    }

    setFormValues(values);
  }, [workspace]);

  useEffect(() => {
    if (!workspace) return;
    const syncKey = `${workspace.session_id}:${workspace.draft_id}:${workspace.revision}:${mutation.lastSavedAt ?? ""}`;
    const transitionedToClean = wasDirtyRef.current && !mutation.dirty;
    wasDirtyRef.current = mutation.dirty;

    if (lastFormSyncKeyRef.current !== syncKey || transitionedToClean) {
      lastFormSyncKeyRef.current = syncKey;
      syncForm();
      return;
    }

    // Surgical update only for recalculated totals/premium during optimistic benefit or fee changes
    setFormValues((prev) => {
      const next = { ...prev };
      let changed = false;
      const premVal = displayValue("money", (workspace.fields?.premium as WorkspaceField | undefined)?.value ?? null);
      if (premVal !== (prev.premium ?? "")) {
        next.premium = premVal;
        next.insurance_premium_total = premVal;
        changed = true;
      }
      const totalField = workspace.fields?.total_amount as WorkspaceField | undefined;
      const isManualTotal = totalField?.decision?.decision === "edit" && totalField?.value;
      const computedTotal = isManualTotal
        ? displayValue("money", totalField.value)
        : workspace.total_premium_adjusted
        ? formatMoney(workspace.total_premium_adjusted)
        : totalField?.value
        ? displayValue("money", totalField.value)
        : "";
      if (computedTotal !== (prev.total_amount ?? "")) {
        next.total_amount = computedTotal;
        changed = true;
      }
      return changed ? next : prev;
    });
  }, [workspace, mutation.lastSavedAt, mutation.dirty, syncForm]);

  useEffect(() => {
    setTenureStageOverride(null);
    setCheckedMetaOverride(null);
    setSessionCheckedOverride(null);
    setMarkCheckedModalOpen(false);
    setMarkCheckedError(null);
  }, [
    workspace?.session_id,
    workspace?.tenure_stage,
    workspace?.tenure_checked_at,
    workspace?.session_checked_at,
    workspace?.is_session_checked,
  ]);

  const effectiveTenureStage = tenureStageOverride ?? workspace?.tenure_stage ?? null;
  const effectiveCheckedAt = checkedMetaOverride?.checked_at ?? workspace?.tenure_checked_at ?? null;
  const effectiveCheckedBy = checkedMetaOverride?.checked_by ?? workspace?.tenure_checked_by ?? null;
  const isCurrentSessionChecked = Boolean(
    sessionCheckedOverride?.checked_at ||
      workspace?.is_session_checked ||
      workspace?.session_checked_at
  );
  const effectiveSessionCheckedAt =
    sessionCheckedOverride?.checked_at ?? workspace?.session_checked_at ?? null;
  const effectiveSessionCheckedBy =
    sessionCheckedOverride?.checked_by ?? workspace?.session_checked_by ?? null;
  const isAutoCheckedByPolicy = Boolean(
    workspace?.is_auto_checked_by_policy && !sessionCheckedOverride?.checked_at
  );

  async function saveAndCheckLearning() {
    setActionError(null);
    const hadPendingEdits = mutation.dirty;
    try {
      const savedSnap = await save();
      const targetSnap = savedSnap || workspace;
      const currentStage = tenureStageOverride ?? targetSnap?.tenure_stage ?? "Quotations";
      const alreadyCheckedForSession = Boolean(
        sessionCheckedOverride?.checked_at ||
          targetSnap?.is_session_checked ||
          targetSnap?.session_checked_at
      );
      const isPolicyTerminal =
        currentStage === "Issue Policy" ||
        currentStage === "Close - Win" ||
        currentStage === "Close - Lose";
      if (
        hadPendingEdits &&
        targetSnap &&
        !targetSnap.is_test &&
        targetSnap.tenure_id &&
        targetSnap.document_type !== "covernote" &&
        !alreadyCheckedForSession &&
        !isPolicyTerminal
      ) {
        setMarkCheckedError(null);
        setMarkCheckedModalOpen(true);
      }
    } catch (error) {
      setActionError(apiErrorMessage(error));
    }
  }

  async function handleConfirmMarkChecked() {
    const targetId = workspace?.session_id || sessionIdProp;
    if (!targetId) return;
    setMarkingChecked(true);
    setMarkCheckedError(null);
    setActionError(null);
    try {
      const res = await api<{
        ok: boolean;
        stage: string;
        checked_at: string | null;
        checked_by: string | null;
        session_checked_at?: string | null;
        session_checked_by?: string | null;
      }>(`/sessions/${targetId}/mark-checked`, {
        method: "POST",
      });
      setTenureStageOverride(res.stage || "Checked");
      setCheckedMetaOverride({
        checked_at: res.checked_at || new Date().toISOString(),
        checked_by: res.checked_by || null,
      });
      setSessionCheckedOverride({
        checked_at: res.session_checked_at || res.checked_at || new Date().toISOString(),
        checked_by: res.session_checked_by || res.checked_by || null,
      });
      setMarkCheckedModalOpen(false);
      setToastMessage("Marked as Checked — ready to send to client.");
    } catch (error) {
      const msg = apiErrorMessage(error);
      setMarkCheckedError(msg);
      setActionError(msg);
    } finally {
      setMarkingChecked(false);
    }
  }

  const handleSyncTenureFromActivity = useCallback(
    (res: {
      tenure_stage?: string | null;
      tenure_checked_at?: string | null;
      tenure_checked_by?: string | null;
    }) => {
      if (res.tenure_stage) {
        setTenureStageOverride(res.tenure_stage);
      }
      if (res.tenure_checked_at || res.tenure_checked_by) {
        setCheckedMetaOverride({
          checked_at: res.tenure_checked_at ?? null,
          checked_by: res.tenure_checked_by ?? null,
        });
      }
    },
    []
  );

  async function handleApplyMotorDiscountPct(pct: number) {
    setSavingDiscount(true);
    setActionError(null);
    try {
      const clamped = Math.min(100, Math.max(0, Number.isFinite(pct) ? pct : 0));
      decideField("motor_discount_pct", "edit", clamped.toFixed(2));
      decideField("total_amount", "clear", "");
      await save();
      setToastMessage(clamped > 0 ? `Applied ${clamped}% motor discount.` : "Motor discount cleared (0%).");
    } catch (error) {
      setActionError(apiErrorMessage(error));
    } finally {
      setSavingDiscount(false);
    }
  }

  return {
    formValues,
    setFormValues,
    previewFields,
    isFieldModified,
    getDetectedValue,
    commitField,
    commitFieldDirectly,
    handleResetField,
    syncHighlight,
    setSyncHighlight,
    roundTotal,
    setRoundTotal,
    toggleRoundTotal,
    showDesign2Schedule,
    setShowDesign2Schedule,
    toggleDesign2Schedule,
    extrasDisplayMode,
    setExtrasDisplayMode,
    handleExtrasDisplayModeChange,
    fieldVisibility,
    toggleFieldVisibility,
    effectiveDisplayOptions,
    previousValuesRef,
    scheduleSave,
    saveAndCheckLearning,
    savingDiscount,
    handleApplyMotorDiscountPct,
    actionError,
    setActionError,
    toastMessage,
    setToastMessage,
    markCheckedModalOpen,
    setMarkCheckedModalOpen,
    markingChecked,
    markCheckedError,
    handleConfirmMarkChecked,
    effectiveTenureStage,
    effectiveCheckedAt,
    effectiveCheckedBy,
    isCurrentSessionChecked,
    effectiveSessionCheckedAt,
    effectiveSessionCheckedBy,
    isAutoCheckedByPolicy,
    handleSyncTenureFromActivity,
    syncForm,
    mutation,
  };
}
