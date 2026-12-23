"use client";

import React, { useEffect, useMemo, useState } from "react";
import {
  buildUnifiedMatrixCards,
  extractFreeCoverageItems,
  formatAddonValue,
  type UnifiedAddonCard,
} from "@/lib/unified-addon-engine";
import { fileUrl } from "@/lib/api";
import { formatValidityDisplayDate } from "@/lib/quotation-date";
import { getFieldVisibility } from "@/lib/quotation-field-visibility";
import { roundUp5Sen } from "@/lib/quotation-rounding";
import { Design2BenefitIconSvg, FreeCoverageGiftSvg } from "./design2-icons";

export interface Design2CanvasProps {
  fields: Record<string, any>;
  config?: Record<string, any>;
  displayOptions?: Record<string, any>;
  currentBenefits?: any[];
  availableAddons?: any[];
  selectedIds?: Set<string> | string[];
  companyName?: string;
  assets?: Array<{ id: string; label: string; url: string }>;
  insurerLogoUrl?: string;
  includeSchedule?: boolean;
  useSampleDefaults?: boolean;
  width?: number;
  height?: number;
}

export const D2_CANVAS_FONT_FAMILY =
  "'Helvetica', 'Helvetica Light', -apple-system, BlinkMacSystemFont, Arial, 'Source Han Sans CN', 'Source Han Sans SC', 'Noto Sans SC', 'SimSun', sans-serif";

export const D2_CANVAS_NOTES_FONT_FAMILY =
  "'Calibri', 'Calibri Italic', 'Helvetica', Arial, 'Source Han Sans CN', sans-serif";

const FIELD_ALIASES: Record<string, string[]> = {
  customer_name: ["customer_name", "insured_name"],
  quotation_reference: ["quotation_reference", "quotation_ref", "quote_ref", "reference_no", "quote_no"],
  valid_until: ["valid_until", "quotation_validity", "validity_date"],
  vehicle_no: ["vehicle_no", "vehicle_plate", "car_plate", "plate_no"],
  insurance_company: ["insurance_company", "company_name", "insurer_name"],
  car_model: ["car_model"],
  cover_period: ["cover_period"],
  coverage_type: ["coverage_type"],
  ncd_percent: ["ncd_percent", "ncd_percentage"],
  valuation_type: ["valuation_type", "valuation_basis", "sum_insured_type"],
  excess_amount: ["excess_amount", "policy_excess", "excess"],
  coverage_amount: ["coverage_amount", "sum_insured", "market_value", "agreed_value"],
  premium: ["premium", "coverage_premium", "basic_premium_vehicle"],
  roadtax: ["roadtax", "road_tax_amount"],
  runner_fee: ["service_fee", "runner_fee"],
  total_amount: ["total_amount", "total_premium_adjusted", "gross_premium"],
  agency_account_name: ["agency_account_name", "account_name", "company_bank_account_name"],
  bank_name: ["bank_name", "company_bank_name"],
  bank_account_no: ["bank_account_no", "account_no", "bank_acc_no", "company_bank_account_no"],
};

function getVal(fields: Record<string, any>, key: string, fallback: string = ""): string {
  const keys = FIELD_ALIASES[key] || [key];
  for (const k of keys) {
    const f = fields[k];
    const val = f && typeof f === "object" ? f.value : f;
    if (val !== undefined && val !== null && String(val).trim()) {
      const s = String(val).trim();
      return key === "quotation_reference" ? s.replace(/[\s\-:_/]+$/, "") : s;
    }
  }
  return fallback;
}

function hasExplicitEmpty(fields: Record<string, any>, keys: string[]): boolean {
  for (const k of keys) {
    if (Object.prototype.hasOwnProperty.call(fields, k)) {
      const f = fields[k];
      const val = f && typeof f === "object" ? f.value : f;
      if (val !== undefined && val !== null && String(val).trim() === "") {
        return true;
      }
      if (f && typeof f === "object" && f.value === null && (f.source === "manual" || f.source === "manual_clear")) {
        return true;
      }
    }
  }
  return false;
}

function formatMoney(val: any): string {
  if (val === undefined || val === null || val === "") return "";
  const s = String(val).trim();
  const upper = s.toUpperCase();
  if (upper === "N/A" || upper === "NA") return "N/A";
  if (upper === "TBA" || upper === "TBD" || upper === "NIL" || upper === "-") return upper;
  const clean = s.replace(/[^0-9.]/g, "");
  if (!clean) return s;
  const num = parseFloat(clean);
  return isNaN(num)
    ? s
    : `RM ${num.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function getLocalCompanyLogoPath(insurer: string): string {
  const n = (insurer || "").toLowerCase();
  if (n.includes("mmip") || n.includes("motor insurance pool")) return "/assets/companies/mmip.png";
  if (n.includes("kurnia")) return "/assets/companies/kurnia.png";
  if (n.includes("etiqa")) return "/assets/companies/etiqa.png";
  if (n.includes("amassurance") || n.includes("amgen")) return "/assets/companies/amassurance.webp";
  if (n.includes("sompo")) return "/assets/companies/sompo.jpeg";
  if (n.includes("liberty")) return "/assets/companies/liberty.png";
  if (n.includes("lonpac")) return "/assets/companies/lonpac.png";
  if (n.includes("qbe")) return "/assets/companies/qbe.jpg";
  if (n.includes("takaful")) return "/assets/companies/takaful.png";
  if (n.includes("tune")) return "/assets/companies/tune.png";
  return "";
}

const trimmedLogoCache = new Map<string, string>();

/**
 * Non-destructively crops excessive transparent/white square padding from loaded
 * insurer logos (e.g., Takaful 600x600 DB blobs) on client canvas without touching DB assets.
 */
function useTrimmedLogoSrc(src: string): string {
  const [trimmed, setTrimmed] = useState<string>(() => (src && trimmedLogoCache.get(src)) || src);

  useEffect(() => {
    setTrimmed((src && trimmedLogoCache.get(src)) || src);
    if (!src || typeof window === "undefined") return;
    if (trimmedLogoCache.has(src)) return;

    let cancelled = false;
    const img = new Image();
    try {
      const parsed = new URL(src, window.location.origin);
      if (parsed.origin !== window.location.origin) {
        img.crossOrigin = "anonymous";
      }
    } catch {
      // Relative URL, same-origin
    }

    img.onload = () => {
      if (cancelled) return;
      const w = img.naturalWidth || 0;
      const h = img.naturalHeight || 0;
      if (w < 8 || h < 8) return;
      try {
        const probe = document.createElement("canvas");
        probe.width = w;
        probe.height = h;
        const pctx = probe.getContext("2d");
        if (!pctx) return;
        pctx.drawImage(img, 0, 0);
        const { data } = pctx.getImageData(0, 0, w, h);

        let minX = w;
        let minY = h;
        let maxX = -1;
        let maxY = -1;
        for (let y = 0; y < h; y++) {
          const rowOff = y * w * 4;
          for (let x = 0; x < w; x++) {
            const idx = rowOff + x * 4;
            const a = data[idx + 3];
            if (a > 20 && (data[idx] < 245 || data[idx + 1] < 245 || data[idx + 2] < 245)) {
              if (x < minX) minX = x;
              if (x > maxX) maxX = x;
              if (y < minY) minY = y;
              if (y > maxY) maxY = y;
            }
          }
        }
        if (maxX < minX || maxY < minY) return;
        const pad = 2;
        const x0 = Math.max(0, minX - pad);
        const y0 = Math.max(0, minY - pad);
        const x1 = Math.min(w, maxX + 1 + pad);
        const y1 = Math.min(h, maxY + 1 + pad);
        const bw = x1 - x0;
        const bh = y1 - y0;
        if (bw >= 0.92 * w && bh >= 0.92 * h) {
          trimmedLogoCache.set(src, src);
          return;
        }
        const out = document.createElement("canvas");
        out.width = bw;
        out.height = bh;
        const octx = out.getContext("2d");
        if (!octx) return;
        octx.drawImage(probe, x0, y0, bw, bh, 0, 0, bw, bh);
        const result = out.toDataURL("image/png");
        trimmedLogoCache.set(src, result);
        if (!cancelled) setTrimmed(result);
      } catch {
        // Fallback safely to original src if canvas read fails
      }
    };
    img.src = src;
    return () => {
      cancelled = true;
    };
  }, [src]);

  return trimmed || src;
}

function GreenTickSvg({ size = 14 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="12" cy="12" r="10" fill="#5ABA00" />
      <path d="m8.2 12.2 2.5 2.5 5-5.2" stroke="#FFF" strokeWidth="2.6" fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function Box2CheckedStampSvg() {
  return (
    <svg
      width={20}
      height={20}
      viewBox="0 0 22 22"
      aria-hidden="true"
      style={{ transform: "skewX(-6deg)", filter: "drop-shadow(0 1px 1px rgba(21,128,61,0.18))" }}
    >
      <rect x="1.5" y="3" width="15.5" height="15.5" rx="3.5" fill="#DCFCE7" stroke="#16A34A" strokeWidth="2.0" />
      <path d="M4.8 11.2 L9.2 15.4 L20.2 2.2" stroke="#15803D" strokeWidth="3.2" fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function Design2CardIconMedia({
  iconHint,
  size = 38,
}: {
  assetId?: string;
  iconHint?: string;
  size?: number;
}) {
  // Always render the bespoke crisp 2D line-art SVG vector icon for Design 2
  // (Rejecting raster 3D images/logos to maintain 1:1 parity with quotation_A9243A)
  return <Design2BenefitIconSvg hint={iconHint} size={size} />;
}

function Design2Footer({
  whatsappQrSrc,
  agencyName = "RISKLOCKER SDN. BHD.",
  agencyRegNo = "202301041962(1535879-U)",
  agencyEmail = "admin@risklocker.com",
  agencyPhone = "011 1011 6880 ( Office )",
}: {
  whatsappQrSrc: string;
  agencyName?: string;
  agencyRegNo?: string;
  agencyEmail?: string;
  agencyPhone?: string;
}) {
  return (
    <div
      style={{
        flex: "0 0 98px",
        height: "98px",
        background: "#E52320",
        color: "#FFFFFF",
        padding: "0 38px",
        display: "flex",
        justifyContent: "space-between",
        alignItems: "center",
        boxSizing: "border-box",
      }}
    >
      <div style={{ minWidth: 0 }}>
        <div style={{ fontSize: "14.5px", fontWeight: 800, letterSpacing: "0.1px", lineHeight: 1.1 }}>
          {agencyName}
        </div>
        <div style={{ fontSize: "6.8px", fontWeight: 500, opacity: 0.92, marginTop: "2px", marginBottom: "6px" }}>
          {agencyRegNo}
        </div>
        <div style={{ fontSize: "11.2px", fontWeight: 500, display: "flex", alignItems: "center", gap: "6px", lineHeight: 1.3 }}>
          <svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor" style={{ flexShrink: 0 }}>
            <path d="M20 4H4c-1.1 0-1.99.9-1.99 2L2 18c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V6c0-1.1-.9-2-2-2zm0 4l-8 5-8-5V6l8 5 8-5v2z" />
          </svg>
          <span>{agencyEmail}</span>
        </div>
        <div style={{ fontSize: "11.2px", fontWeight: 500, display: "flex", alignItems: "center", gap: "6px", marginTop: "2px", lineHeight: 1.3 }}>
          <svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor" style={{ flexShrink: 0 }}>
            <path d="M4 21h16v-2h-1V9h-5V4H5v15H4v2zm3-15h5v13H7V6zm7 5h3v8h-3v-8zM9 8h1.5v2H9V8zm0 3.5h1.5v2H9v-2zm0 3.5h1.5v2H9v-2z" />
          </svg>
          <span>{agencyPhone}</span>
        </div>
      </div>

      <div style={{ width: "1px", height: "46px", background: "rgba(255, 255, 255, 0.72)", flexShrink: 0 }} />

      <div style={{ fontSize: "11px", fontWeight: 600, lineHeight: 1.35, display: "flex", alignItems: "flex-start", gap: "7px" }}>
        <svg width="14" height="18" viewBox="0 0 24 24" fill="currentColor" style={{ flexShrink: 0, marginTop: "1px" }}>
          <path d="M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7zm0 9.5c-1.38 0-2.5-1.12-2.5-2.5s1.12-2.5 2.5-2.5 2.5 1.12 2.5 2.5-1.12 2.5-2.5 2.5z" />
        </svg>
        <div>
          No. 77-02, Jalan Setia Tropika 1/8,<br />
          Taman Setia Tropika,<br />
          81200 Johor Bahru, Johor.
        </div>
      </div>

      <div style={{ width: "1px", height: "46px", background: "rgba(255, 255, 255, 0.72)", flexShrink: 0 }} />

      <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
        <img
          src={whatsappQrSrc}
          alt="WhatsApp QR"
          style={{ width: "64px", height: "64px", objectFit: "contain", display: "block", flexShrink: 0 }}
        />
        <div>
          <div style={{ fontSize: "10.5px", fontWeight: 800, lineHeight: 1.2 }}>
            Scan For<br />More Information
          </div>
          <div style={{ fontSize: "9px", fontWeight: 600, fontStyle: "italic", opacity: 0.96, marginTop: "3px" }}>
            Contact Us On Whatsapp
          </div>
        </div>
      </div>
    </div>
  );
}

export function Design2CanvasView({
  fields,
  config,
  displayOptions,
  currentBenefits = [],
  availableAddons = [],
  selectedIds,
  companyName,
  assets = [],
  insurerLogoUrl,
  includeSchedule = false,
  useSampleDefaults = false,
  width = 794,
  height = 1123,
}: Design2CanvasProps) {
  const selSet = useMemo(() => {
    if (!selectedIds) return new Set<string>();
    return selectedIds instanceof Set ? selectedIds : new Set(selectedIds);
  }, [selectedIds]);

  const effectiveDispOpts = (displayOptions ?? config?.display_options) as Record<string, any> | undefined;
  const vis = (fieldKey: string) => getFieldVisibility(effectiveDispOpts, fieldKey);

  const quoteRef = getVal(fields, "quotation_reference", useSampleDefaults ? "QT-SAMPLE-001" : "");
  const rawValidity = getVal(fields, "valid_until", "");
  const trimmedValidUpper = rawValidity.trim().toUpperCase();
  const validityDisplay =
    trimmedValidUpper === "N/A" || trimmedValidUpper === "TBA"
      ? trimmedValidUpper
      : formatValidityDisplayDate(rawValidity);
  const rawVehPlate = getVal(fields, "vehicle_no", "");
  const vehPlate = rawVehPlate || (useSampleDefaults ? "ABC 1234" : "");
  const insurer = getVal(fields, "insurance_company", companyName || (useSampleDefaults ? "ETIQA GENERAL INSURANCE BERHAD" : ""));
  const custName = getVal(fields, "customer_name", useSampleDefaults ? "Valued Customer" : "");
  const period = getVal(fields, "cover_period", useSampleDefaults ? "04-06-2026 TO 03-06-2027" : "");
  const covType = getVal(fields, "coverage_type", useSampleDefaults ? "Comprehensive" : "");
  const vehicleType = getVal(fields, "vehicle_type", "Car");
  const rawCarBrand = getVal(fields, "car_brand", "");
  const rawCarModel = getVal(fields, "car_model", useSampleDefaults ? "Tesla Model 3 Performance" : "");
  const carModel =
    rawCarBrand && rawCarModel && !rawCarModel.toLowerCase().startsWith(rawCarBrand.toLowerCase())
      ? `${rawCarBrand} ${rawCarModel}`
      : rawCarModel || rawCarBrand;
  const ncd = getVal(fields, "ncd_percent", useSampleDefaults ? "25.00%" : "");
  const valType = getVal(fields, "valuation_type", useSampleDefaults ? "Market Value" : "");
  const excessCleared = hasExplicitEmpty(fields, ["excess_amount", "policy_excess", "excess"]);
  const excess = getVal(fields, "excess_amount", excessCleared ? "" : "0.00");
  const sumCleared = hasExplicitEmpty(fields, ["coverage_amount", "sum_insured", "market_value", "agreed_value"]);
  const sumInsured = getVal(fields, "coverage_amount", sumCleared ? "" : (useSampleDefaults ? "198000.00" : "0.00"));

  const incRt =
    displayOptions?.include_road_tax !== false &&
    getVal(fields, "include_road_tax", "true").toLowerCase() !== "false";
  const incRf =
    displayOptions?.include_runner_fee !== false &&
    getVal(fields, "include_runner_fee", "true").toLowerCase() !== "false";
  const premCleared = hasExplicitEmpty(fields, ["premium", "coverage_premium", "basic_premium_vehicle"]);
  const premium = getVal(fields, "premium", premCleared ? "" : (useSampleDefaults ? "5328.10" : "0.00"));
  const rtCleared = hasExplicitEmpty(fields, ["roadtax", "road_tax_amount"]);
  const roadtax = incRt
    ? getVal(fields, "roadtax", rtCleared ? "" : (useSampleDefaults ? "40.00" : "0.00"))
    : "0.00";
  const runnerCleared = hasExplicitEmpty(fields, ["runner_fee", "service_fee"]);
  const runner = incRf ? getVal(fields, "runner_fee", runnerCleared ? "" : "0.00") : "0.00";
  const shouldRound5Sen = displayOptions?.round_total === true;
  const totCleared = hasExplicitEmpty(fields, ["total_amount", "total_premium_adjusted", "gross_premium"]);
  const rawTotalPayable = getVal(fields, "total_amount", totCleared ? "" : (useSampleDefaults ? "5447.30" : "0.00"));
  const effectiveDiscountAmt = parseFloat(String(getVal(fields, "effective_discount", "0")).replace(/[^0-9.]/g, "") || "0");
  const flatDiscountAmt = parseFloat(String(getVal(fields, "quotation_discount", "0")).replace(/[^0-9.]/g, "") || "0");
  const netMotorPrem = getVal(fields, "net_motor_premium", "");
  const resolvedDiscountAmt = effectiveDiscountAmt > 0 ? effectiveDiscountAmt : flatDiscountAmt;
  const hasDiscount = resolvedDiscountAmt > 0;
  const premLabelWidth = hasDiscount ? "214px" : "186px";
  const discountDisplay = formatMoney(resolvedDiscountAmt.toFixed(2));
  const rawDisplayedPremium = hasDiscount && netMotorPrem ? netMotorPrem : premium;
  const displayedPremium = shouldRound5Sen && rawDisplayedPremium !== ""
    ? roundUp5Sen(rawDisplayedPremium).toFixed(2)
    : rawDisplayedPremium;
  const totalFieldMeta = fields?.total_amount as { decision?: { decision?: string }; value?: string } | undefined;
  const isManualTotal = totalFieldMeta?.decision?.decision === "edit" && Boolean(totalFieldMeta?.value);
  const rtNumD2 = parseFloat(String(roadtax).replace(/[^0-9.]/g, "") || "0") || 0;
  const rfNumD2 = parseFloat(String(runner).replace(/[^0-9.]/g, "") || "0") || 0;
  const premNumD2 = parseFloat(String(displayedPremium).replace(/[^0-9.]/g, "") || "0") || 0;
  const totalPayable = shouldRound5Sen
    ? (!isManualTotal && premNumD2 > 0
        ? roundUp5Sen(premNumD2 + rtNumD2 + rfNumD2).toFixed(2)
        : (rawTotalPayable !== "" ? roundUp5Sen(rawTotalPayable).toFixed(2) : ""))
    : rawTotalPayable;

  const rtCombined = useMemo(() => {
    try {
      const r1 = parseFloat(String(roadtax).replace(/[^0-9.]/g, "") || "0");
      const r2 = parseFloat(String(runner).replace(/[^0-9.]/g, "") || "0");
      return `RM ${(r1 + r2).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    } catch {
      return formatMoney(roadtax);
    }
  }, [roadtax, runner]);

  const logoOverride = displayOptions?.insurer_logo_override as
    | { mode?: string; asset_id?: string; text?: string }
    | null
    | undefined;
  const logoOverrideText =
    logoOverride?.mode === "text" && typeof logoOverride.text === "string"
      ? logoOverride.text.trim().replace(/\s+/g, " ").slice(0, 20)
      : "";
  const logoOverrideAssetUrl =
    logoOverride?.mode === "asset" && typeof logoOverride.asset_id === "string" && logoOverride.asset_id.trim()
      ? fileUrl(`/business/assets/${logoOverride.asset_id.trim()}/content?profile=print`)
      : "";

  const localCompanyLogo = useMemo(() => getLocalCompanyLogoPath(insurer), [insurer]);
  const effectiveInsurerLogo = useMemo(() => {
    if (logoOverrideText) return "";
    if (logoOverrideAssetUrl) return logoOverrideAssetUrl;
    if (insurerLogoUrl) return insurerLogoUrl.startsWith("/assets/") ? insurerLogoUrl : fileUrl(insurerLogoUrl);
    const found = assets.find((a) => a.label === "insurer_logo");
    if (found?.url) return found.url.startsWith("/assets/") ? found.url : fileUrl(found.url);
    return localCompanyLogo;
  }, [logoOverrideText, logoOverrideAssetUrl, insurerLogoUrl, assets, localCompanyLogo]);
  const [rawLogoSrc, setRawLogoSrc] = useState(effectiveInsurerLogo);
  useEffect(() => {
    setRawLogoSrc(effectiveInsurerLogo);
  }, [effectiveInsurerLogo]);
  const logoSrc = useTrimmedLogoSrc(rawLogoSrc);

  const rlFallbackAssetUrl = useMemo(() => {
    const foundRl = assets.find((a) => a.label === "risklocker_logo" || a.label === "company_logo");
    if (foundRl?.url) return foundRl.url.startsWith("/assets/") ? foundRl.url : fileUrl(foundRl.url);
    return fileUrl("/business/assets/e9685e1f-ac95-410c-a2e9-eccb7ca35d5f/content?profile=print");
  }, [assets]);
  const [rlLogoSrc, setRlLogoSrc] = useState("/assets/brand/logo-horizontal-black.png");

  const excludeBetterment = useMemo(() => {
    const covL = covType.toLowerCase();
    if ((covL.includes("third party") || covL.includes("tpft") || covL === "tpo") && !covL.includes("comprehensive")) {
      return true;
    }
    const rawYear = getVal(fields, "vehicle_year", "") || getVal(fields, "manufacture_year", "");
    const yomNum = parseInt(rawYear, 10);
    if (!Number.isNaN(yomNum) && yomNum > 1900) {
      let refYear = new Date().getFullYear();
      const rawStart =
        getVal(fields, "cover_start_date", "") ||
        getVal(fields, "coverage_start_date", "") ||
        getVal(fields, "inception_date", "");
      const startCandidate = rawStart
        ? rawStart
        : (getVal(fields, "cover_period", "") || "").split(/\s+to\s+|\s+[-–—]\s+/i)[0] || "";
      const yearMatch = startCandidate.match(/\b(19\d{2}|20\d{2})\b/);
      if (yearMatch) {
        refYear = parseInt(yearMatch[1], 10);
      }
      if (refYear - yomNum > 10) return true;
    }
    return false;
  }, [covType, fields]);

  const langMode = String(config?.language_mode || fields?.language_mode?.value || fields?.language_mode || "bilingual").trim().toLowerCase();
  const isEnglishOnly = langMode === "en" || langMode === "english" || langMode === "english_only";
  const hideAddonUpgrades = Boolean(config?.hide_addon_upgrades);
  const maxFreeItems = Number(config?.max_free_items || 6);
  const maxAddonSlots = hideAddonUpgrades ? 0 : Number(config?.max_addon_slots || 24);
  const checkboxLayout = String(config?.checkbox_layout || "bottom").trim().toLowerCase();
  const isRightRail = checkboxLayout === "right_rail";
  const isFree8Compact = maxFreeItems >= 8;
  const cardMinH = isRightRail ? 54 : 68;
  const gridGap = isRightRail ? "4.5px 6px" : "5px 6.5px";
  const iconSize = isRightRail ? 34 : 38;
  const freeGridPad = isFree8Compact ? "10px 14px 8px 14px" : "12px 14px 10px 14px";
  const freeGridGap = isFree8Compact ? "8px 10px" : "11px 10px";
  const bankPad = isFree8Compact ? "6px 14px 9px 14px" : "8px 14px 12px 14px";
  const midDividerMargin = isFree8Compact ? "8px 0 7px 0" : "12px 0 9px 0";

  const addonCards = useMemo(() => {
    return buildUnifiedMatrixCards(currentBenefits, availableAddons, selSet, 0, maxAddonSlots, insurer, vehicleType, carModel, fields, excludeBetterment);
  }, [currentBenefits, availableAddons, selSet, maxAddonSlots, insurer, vehicleType, carModel, fields, excludeBetterment]);

  const freeItems = useMemo(() => {
    return extractFreeCoverageItems(currentBenefits, insurer, maxFreeItems, vehicleType, carModel, fields);
  }, [currentBenefits, insurer, maxFreeItems, vehicleType, carModel, fields]);

  const rawPageH = config?.page_profile?.height ?? config?.canvas?.height;
  const effectiveHeight = hideAddonUpgrades ? Number(rawPageH || 580) : height;

  const ncdUpper = ncd.trim().toUpperCase();
  const ncdDisplay = ncd
    ? ncd.includes("%") || ncdUpper === "N/A" || ncdUpper === "NA" || ncdUpper === "TBA" || ncdUpper === "-"
      ? ncdUpper === "NA"
        ? "N/A"
        : ncd
      : `${ncd}%`
    : "";
  const refVis = vis("quotation_reference");
  const validVis = vis("valid_until");
  const vehVis = vis("vehicle_no");
  const insVis = vis("insurance_company");
  const discVis = vis("quotation_discount");
  const premVis = vis("premium");
  const rtVis = vis("roadtax");
  const rfVis = vis("runner_fee");
  const totVis = vis("total_amount");
  const page1Cards = addonCards.slice(0, maxAddonSlots);
  const overflowCards = addonCards.slice(maxAddonSlots);
  // Strictly single-page quotation: Sheet 2 disabled so document is 1 page only
  const showPage2 = false;
  const selectedScheduleRows = useMemo(() => {
    return [
      ...freeItems.map((fi) => ({
        title: fi.title,
        description: fi.description || "Standard underwriter complimentary coverage.",
        value: "",
        hint: "generic",
        badge: "INCLUDED FOC",
      })),
      ...addonCards
        .filter((c) => c.is_selected)
        .map((c) => ({
          title: c.title,
          description: c.description || "Included rider / selected upgrade.",
          value: c.value || "",
          hint: c.icon_hint || "generic",
          badge: c.cost_status === "bundle_included" ? "" : "SELECTED",
        })),
    ];
  }, [freeItems, addonCards]);

  return (
    <div style={{ width: `${width}px`, display: "flex", flexDirection: "column", gap: "16px", background: "transparent" }}>
      {/* PAGE 1: Primary Motor Quotation Design 2 */}
      <div
        className="d2-page-preview"
        style={{
          width: `${width}px`,
          height: `${effectiveHeight}px`,
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          background: "#FFFFFF",
          color: "#0F172A",
          fontFamily: D2_CANVAS_FONT_FAMILY,
          boxSizing: "border-box",
          overflow: "hidden",
        }}
      >
        <div style={{ flex: "1 1 auto", minHeight: 0, padding: "18px 38px 8px 38px", display: "flex", flexDirection: "column" }}>
          {/* Header */}
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <div style={{ display: "flex", alignItems: "center" }}>
              {rlLogoSrc ? (
                <img
                  src={rlLogoSrc}
                  alt="RISK LOCKER"
                  onError={() => {
                    if (rlLogoSrc === "/assets/brand/logo-horizontal-black.png" && rlFallbackAssetUrl) {
                      setRlLogoSrc(rlFallbackAssetUrl);
                    } else {
                      setRlLogoSrc("");
                    }
                  }}
                  style={{ height: "46px", maxWidth: "215px", objectFit: "contain", display: "block" }}
                />
              ) : (
                <div style={{ fontSize: "16px", fontWeight: 900, letterSpacing: "0.06em", color: "#0F172A" }}>
                  RISK<span style={{ color: "#E52320" }}>LOCKER</span>
                </div>
              )}
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: "14px" }}>
              <div style={{ textAlign: "right" }}>
                <div style={{ fontSize: "17.3px", fontWeight: 800, letterSpacing: "-0.3px", lineHeight: 1.15 }}>
                  <span style={{ color: "#535353", fontWeight: 700 }}>Motor Insurance</span>
                  <span style={{ color: "#94A3B8", fontWeight: 300, margin: "0 4px" }}>|</span>
                  <span style={{ color: "#E52320", fontWeight: 800 }}>Quotation</span>
                </div>
                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns: "auto auto",
                    justifyContent: "end",
                    columnGap: "6px",
                    rowGap: "1px",
                    marginTop: "3px",
                    fontSize: "9.2px",
                    lineHeight: 1.3,
                  }}
                >
                  {!refVis.hideRow ? (
                    <>
                      <span style={{ fontWeight: 600, color: "#334155" }}>Quotation Ref :</span>
                      <span style={{ fontWeight: 700, color: "#010000" }}>{refVis.hideValue ? "" : quoteRef}</span>
                    </>
                  ) : null}
                  {!validVis.hideRow && validityDisplay ? (
                    <>
                      <span style={{ fontWeight: 600, color: "#334155" }}>Validity :</span>
                      <span style={{ fontWeight: 700, color: "#010000" }}>{validVis.hideValue ? "" : validityDisplay}</span>
                    </>
                  ) : null}
                  {!vehVis.hideRow ? (
                    <>
                      <span style={{ fontWeight: 600, color: "#334155" }}>Vehicle No :</span>
                      <span style={{ fontWeight: 700, color: "#010000" }}>{vehVis.hideValue ? "" : vehPlate}</span>
                    </>
                  ) : null}
                  {!insVis.hideRow ? (
                    <>
                      <span style={{ fontWeight: 600, color: "#334155" }}>Insurer :</span>
                      <span style={{ fontWeight: 700, color: "#010000", textTransform: "uppercase" }}>
                        {insVis.hideValue ? "" : insurer}
                      </span>
                    </>
                  ) : null}
                </div>
              </div>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "flex-end" }}>
                {logoOverrideText ? (
                  <div
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      justifyContent: "center",
                      minWidth: "44px",
                      maxWidth: "132px",
                      height: "34px",
                      padding: "0 10px",
                      border: "1.5px solid #0F172A",
                      borderRadius: "6px",
                      background: "#FFFFFF",
                      color: "#0F172A",
                      fontSize:
                        logoOverrideText.length <= 5
                          ? "13px"
                          : logoOverrideText.length <= 10
                            ? "11px"
                            : "9.5px",
                      fontWeight: 800,
                      letterSpacing: "0.03em",
                      lineHeight: 1.1,
                      textAlign: "center",
                      whiteSpace: "nowrap",
                      overflow: "hidden",
                      textOverflow: "ellipsis",
                      boxSizing: "border-box",
                    }}
                  >
                    {logoOverrideText}
                  </div>
                ) : logoSrc ? (
                  <img
                    src={logoSrc}
                    alt={insurer}
                    onError={() => {
                      if (localCompanyLogo && rawLogoSrc !== localCompanyLogo) {
                        setRawLogoSrc(localCompanyLogo);
                      } else {
                        setRawLogoSrc("");
                      }
                    }}
                    style={{ maxHeight: "38px", maxWidth: "132px", width: "auto", height: "auto", objectFit: "contain", display: "block" }}
                  />
                ) : (
                  <div style={{ fontSize: "12px", fontWeight: 900, color: "#0F172A", textTransform: "uppercase" }}>
                    {insurer.split(" ")[0]}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Structural Hairline 1: Header Bottom Divider */}
          <div style={{ height: "1px", background: "#64748B", margin: "9px 0 11px 0", flexShrink: 0 }} />

          {/* Upper Section: 2 Columns separated by Vertical Center Hairline */}
          <div style={{ display: "flex", alignItems: "stretch" }}>
            {/* Left Column (Specs + Premium) */}
            <div style={{ flex: 1.02, paddingRight: "18px", display: "flex", flexDirection: "column", justifyContent: "space-between" }}>
              <div>
                <div style={{ fontSize: "15.0px", fontWeight: 700, color: "#E52320", marginBottom: "5px", lineHeight: 1.2 }}>
                  Vehicle Information{!isEnglishOnly && <>{" "}<span style={{ fontSize: "14.0px", fontWeight: 600, color: "#544F4E" }}>车辆资料</span></>}
                </div>
                {[
                  { key: "customer_name", label: isEnglishOnly ? "Customer" : "Customer / 客户姓名", val: custName },
                  { key: "cover_period", label: isEnglishOnly ? "Period Of Insurance" : "Period Of Insurance / 保障期限", val: period },
                  { key: "coverage_type", label: isEnglishOnly ? "Coverage Type" : "Coverage Type / 保障种类", val: covType },
                  { key: "car_model", label: isEnglishOnly ? "Car Model" : "Car Model / 车型", val: carModel },
                  { key: "ncd_percent", label: isEnglishOnly ? "NCD" : "NCD / 无索偿折扣", val: ncdDisplay },
                  { key: "valuation_type", label: isEnglishOnly ? "Valuation Type" : "Valuation Type / 估价方式", val: valType },
                  { key: "excess_amount", label: isEnglishOnly ? "Policy Excess" : "Policy Excess / 自负额", val: formatMoney(excess) },
                  { key: "coverage_amount", label: isEnglishOnly ? "Vehicle Sum Insured" : "Vehicle Sum Insured / 车辆保额", val: formatMoney(sumInsured) },
                ]
                  .filter((row) => !vis(row.key).hideRow)
                  .map((row) => {
                    const rowVis = vis(row.key);
                    return (
                      <div
                        key={row.key}
                        style={{
                          display: "flex",
                          alignItems: "flex-end",
                          fontSize: "10.6px",
                          padding: "4px 0 2.5px 0",
                          minHeight: "22.5px",
                          boxSizing: "border-box",
                        }}
                      >
                        <div style={{ width: "186px", whiteSpace: "nowrap", fontWeight: 400, color: "#334155", flexShrink: 0, paddingBottom: "2px" }}>
                          {row.label}
                        </div>
                        <div style={{ width: "14px", textAlign: "center", color: "#475569", flexShrink: 0, paddingBottom: "2px" }}>:</div>
                        <div
                          style={{
                            fontSize: "10.8px",
                            fontWeight: 600,
                            color: "#0F172A",
                            wordBreak: "break-word",
                            flexGrow: 1,
                            borderBottom: "1px solid #334155",
                            paddingBottom: "2px",
                            lineHeight: 1.2,
                            minHeight: "15px",
                          }}
                        >
                          {rowVis.hideValue ? "" : row.val}
                        </div>
                      </div>
                    );
                  })}
              </div>

              <div style={{ marginTop: "10px" }}>
                <div style={{ fontSize: "15.0px", fontWeight: 700, color: "#E52320", marginBottom: "4px", lineHeight: 1.2 }}>
                  Premium Summary{!isEnglishOnly && <>{" "}<span style={{ fontSize: "14.0px", fontWeight: 600, color: "#544F4E" }}>保费</span></>}
                </div>
                {hasDiscount && !discVis.hideRow && (
                  <div style={{ display: "flex", alignItems: "flex-end", fontSize: "10.6px", padding: "4px 0 2.5px 0", minHeight: "22.5px", boxSizing: "border-box" }}>
                    <div style={{ width: premLabelWidth, whiteSpace: "nowrap", fontWeight: 400, color: "#334155", flexShrink: 0, paddingBottom: "2px" }}>
                      {isEnglishOnly ? "Discount" : "Discount / 折扣"}
                    </div>
                    <div style={{ width: "14px", textAlign: "center", color: "#475569", flexShrink: 0, paddingBottom: "2px" }}>:</div>
                    <div style={{ fontSize: "10.8px", fontWeight: 600, color: "#0F172A", flexGrow: 1, borderBottom: "1px solid #334155", paddingBottom: "2px", lineHeight: 1.2, whiteSpace: "nowrap", minHeight: "15px" }}>
                      {discVis.hideValue ? "" : discountDisplay}
                    </div>
                  </div>
                )}
                {!premVis.hideRow && (
                  <div style={{ display: "flex", alignItems: "flex-end", fontSize: "10.6px", padding: "4px 0 2.5px 0", minHeight: "22.5px", boxSizing: "border-box" }}>
                    <div style={{ width: premLabelWidth, whiteSpace: "nowrap", fontWeight: 400, color: "#334155", flexShrink: 0, paddingBottom: "2px" }}>
                      {hasDiscount
                        ? isEnglishOnly
                          ? "Insurance Premium (after discount)"
                          : "Insurance Premium / 保费 (after discount)"
                        : isEnglishOnly
                          ? "Insurance Premium"
                          : "Insurance Premium / 保费"}
                    </div>
                    <div style={{ width: "14px", textAlign: "center", color: "#475569", flexShrink: 0, paddingBottom: "2px" }}>:</div>
                    <div style={{ fontSize: "10.8px", fontWeight: 600, color: "#0F172A", flexGrow: 1, borderBottom: "1px solid #334155", paddingBottom: "2px", lineHeight: 1.2, minHeight: "15px" }}>
                      {premVis.hideValue ? "" : formatMoney(displayedPremium)}
                    </div>
                  </div>
                )}
                {!(rtVis.hideRow || rfVis.hideRow) && (
                  <div style={{ display: "flex", alignItems: "flex-end", fontSize: "10.6px", padding: "4px 0 2.5px 0", minHeight: "22.5px", boxSizing: "border-box" }}>
                    <div style={{ width: premLabelWidth, whiteSpace: "nowrap", fontWeight: 400, color: "#334155", flexShrink: 0, paddingBottom: "2px" }}>
                      {isEnglishOnly ? "Roadtax and Runner Fee" : "Roadtax and Runner Fee / 路税及服务费"}
                    </div>
                    <div style={{ width: "14px", textAlign: "center", color: "#475569", flexShrink: 0, paddingBottom: "2px" }}>:</div>
                    <div style={{ fontSize: "10.8px", fontWeight: 600, color: "#0F172A", flexGrow: 1, borderBottom: "1px solid #334155", paddingBottom: "2px", lineHeight: 1.2, minHeight: "15px" }}>
                      {rtVis.hideValue || rfVis.hideValue ? "" : rtCombined}
                    </div>
                  </div>
                )}
                {!totVis.hideRow && (
                  <div style={{ display: "flex", alignItems: "baseline", gap: "8px", marginTop: "12px" }}>
                    <div style={{ fontSize: "13.8px", fontWeight: 700, color: "#E52320", whiteSpace: "nowrap" }}>
                      {isEnglishOnly ? "TOTAL PAYABLE :" : "TOTAL PAYABLE 应付总额 :"}
                    </div>
                    <div style={{ fontSize: "22px", fontWeight: 800, color: "#E52320", letterSpacing: "-0.4px", lineHeight: 1, whiteSpace: "nowrap" }}>
                      {totVis.hideValue ? "" : formatMoney(totalPayable)}
                    </div>
                  </div>
                )}
              </div>
            </div>

            {/* Structural Hairline 2: Vertical Center Divider */}
            <div style={{ width: "1px", background: "#64748B", flexShrink: 0 }} />

            {/* Right Column: Unified Soft Grey Container (#F8F9FC) */}
            <div style={{ flex: 0.98, paddingLeft: "18px", display: "flex", flexDirection: "column" }}>
              <div
                style={{
                  flex: 1,
                  background: "#F8F9FC",
                  borderRadius: "10px",
                  overflow: "hidden",
                  display: "flex",
                  flexDirection: "column",
                  justifyContent: "space-between",
                }}
              >
                <div>
                  <div
                    style={{
                      background: "#E52320",
                      color: "#FFFFFF",
                      height: "40px",
                      padding: "0 15px",
                      fontSize: "12.2px",
                      fontWeight: 700,
                      display: "flex",
                      alignItems: "center",
                      gap: "9px",
                    }}
                  >
                    <FreeCoverageGiftSvg width={28} height={24} />
                    <span>{insurer ? <><span style={{ textTransform: "uppercase" }}>{insurer.split(" ")[0]}</span>{" "}</> : null}Free Added Coverage</span>
                  </div>
                  <div style={{ padding: freeGridPad, display: "grid", gridTemplateColumns: "1fr 1fr", gap: freeGridGap, alignContent: "start" }}>
                    {freeItems.length > 0 ? (
                      freeItems.map((fi, idx) => (
                        <div key={idx} style={{ display: "flex", alignItems: "flex-start", gap: "6px" }}>
                          <div style={{ flexShrink: 0, marginTop: "1px" }}>
                            <GreenTickSvg size={15} />
                          </div>
                          <div style={{ minWidth: 0 }}>
                            <div style={{ fontSize: "11.4px", fontWeight: 700, color: "#0F172A", lineHeight: 1.18 }}>{fi.title}</div>
                            {fi.description && (
                              <div
                                style={{
                                  fontSize: "9.8px",
                                  fontWeight: 400,
                                  color: "#334155",
                                  lineHeight: 1.24,
                                  marginTop: "2px",
                                  overflow: "hidden",
                                  display: "-webkit-box",
                                  WebkitLineClamp: 4,
                                  WebkitBoxOrient: "vertical",
                                }}
                              >
                                {fi.description}
                              </div>
                            )}
                          </div>
                        </div>
                      ))
                    ) : (
                      <div style={{ gridColumn: "1 / -1", fontSize: "9.0px", color: "#52525B" }}>
                        Standard comprehensive policy benefits included under underwriter terms.
                      </div>
                    )}
                  </div>
                </div>

                <div style={{ padding: bankPad, display: "flex", justifyContent: "space-between", alignItems: "flex-end", gap: "6px" }}>
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <div style={{ fontSize: "11.4px", fontWeight: 800, color: "#E52320", marginBottom: "4px", lineHeight: 1.2, whiteSpace: "nowrap" }}>
                      Company Bank Details{!isEnglishOnly && <>{" "}<span style={{ fontSize: "10.2px", fontWeight: 700, color: "#544F4E" }}>公司银行戶口</span></>}
                    </div>
                    <div style={{ fontSize: "11.8px", fontWeight: 800, color: "#0F172A", lineHeight: 1.28 }}>
                      {getVal(fields, "agency_account_name", String(config?.agency_account_name || "RISKLOCKER SDN. BHD."))}
                    </div>
                    <div style={{ fontSize: "11.5px", fontWeight: 400, color: "#1E293B", lineHeight: 1.28 }}>
                      {getVal(fields, "bank_name", String(config?.bank_name || "Hong Leong Bank"))}
                    </div>
                    <div style={{ fontSize: "11.8px", fontWeight: 400, color: "#1E293B", letterSpacing: "0.2px", lineHeight: 1.28 }}>
                      {getVal(fields, "bank_account_no", String(config?.bank_account_no || "12300318500"))}
                    </div>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: "6px", flexShrink: 0 }}>
                    <img
                      src="/assets/duitnow_badge.png"
                      alt="DuitNow"
                      style={{ height: "45px", width: "auto", objectFit: "contain", display: "block" }}
                    />
                    <div
                      style={{
                        position: "relative",
                        width: "68px",
                        height: "68px",
                        padding: "4px",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        flexShrink: 0,
                      }}
                    >
                      <svg style={{ position: "absolute", inset: 0, width: "68px", height: "68px", pointerEvents: "none" }} viewBox="0 0 68 68" fill="none">
                        <path d="M2 14V4C2 2.9 2.9 2 4 2H14" stroke="#E11D48" strokeWidth="2.2" strokeLinecap="round" />
                        <path d="M54 2H64C65.1 2 66 2.9 66 4V14" stroke="#E11D48" strokeWidth="2.2" strokeLinecap="round" />
                        <path d="M2 54V64C2 65.1 2.9 66 4 66H14" stroke="#E11D48" strokeWidth="2.2" strokeLinecap="round" />
                        <path d="M54 66H64C65.1 66 66 65.1 66 64V54" stroke="#E11D48" strokeWidth="2.2" strokeLinecap="round" />
                      </svg>
                      <img
                        src="/assets/duitnow_qr.jpeg"
                        alt="DuitNow QR"
                        style={{ width: "58px", height: "58px", objectFit: "contain", display: "block" }}
                      />
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>

          {!hideAddonUpgrades && (
            <>
              {/* Structural Hairline 3: Mid-Page Horizontal Divider */}
              <div style={{ height: "1px", background: "#64748B", margin: midDividerMargin, flexShrink: 0 }} />

              {/* Lower Section: Add-On Upgrades ++ */}
              <div style={{ flex: "1 1 auto", minHeight: 0, display: "flex", flexDirection: "column" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", marginBottom: "8px" }}>
                  <div style={{ fontSize: "24.5px", fontWeight: 900, letterSpacing: "-0.4px", lineHeight: 1 }}>
                    <span style={{ color: "#E52320" }}>Add-On</span>{" "}
                    <span style={{ color: "#1D1D1B" }}>Upgrades</span>{" "}
                    <span style={{ color: "#E52320" }}>++</span>
                  </div>
                  <div style={{ fontSize: "11.2px", fontWeight: 700, fontStyle: "italic", fontFamily: D2_CANVAS_NOTES_FONT_FAMILY, color: "#353331", letterSpacing: "0.2px", textTransform: "uppercase" }}>
                    ADDITIONAL PROTECTION FOR GREATER PEACE OF MIND
                  </div>
                </div>

                <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gridAutoRows: `minmax(${cardMinH}px, auto)`, gap: gridGap }}>
                  {page1Cards.map((card: UnifiedAddonCard) =>
                    isRightRail ? (
                      <div
                        key={card.id}
                        style={{
                          borderRadius: "6px",
                          background: "#F8F9FC",
                          boxShadow: "0 1px 2px rgba(15, 23, 42, 0.045)",
                          display: "flex",
                          alignItems: "stretch",
                          minHeight: `${cardMinH}px`,
                          height: "auto",
                          boxSizing: "border-box",
                        }}
                      >
                        <div style={{ flex: "0 0 34px", display: "flex", alignItems: "center", justifyContent: "center", paddingLeft: "2px" }}>
                          <Design2CardIconMedia assetId={card.asset_id} iconHint={card.icon_hint} size={iconSize} />
                        </div>
                        <div style={{ flex: 1, minWidth: 0, padding: "3.5px 2px 3.5px 1.5px", display: "flex", flexDirection: "column", justifyContent: "center" }}>
                          <div
                            style={{
                              fontSize: "11.8px",
                              fontWeight: 700,
                              color: "#0F172A",
                              lineHeight: 1.15,
                              wordBreak: "break-word",
                              whiteSpace: "pre-line",
                            }}
                          >
                            {card.title}
                          </div>
                          {card.value && (
                            <div style={{ fontSize: "11.0px", fontWeight: 700, color: "#15803D", marginTop: "1px", lineHeight: 1.15, wordBreak: "break-word" }}>
                              {card.value}
                            </div>
                          )}
                          {card.description && (
                            <div
                              style={{
                                fontSize: "10.0px",
                                fontWeight: 500,
                                color: "#1E293B",
                                lineHeight: 1.17,
                                marginTop: "1.5px",
                                letterSpacing: "-0.25px",
                                wordBreak: "break-word",
                                whiteSpace: "pre-line",
                              }}
                            >
                              {card.description}
                            </div>
                          )}
                        </div>
                        <div
                          style={{
                            flex: "0 0 22px",
                            padding: "3.5px 4px 3.5px 0",
                            display: "flex",
                            flexDirection: "column",
                            justifyContent: "space-between",
                            alignItems: "flex-end",
                          }}
                        >
                          <div style={{ fontSize: "9.4px", fontWeight: 700, color: "#475569", flexShrink: 0, lineHeight: 1 }}>
                            {card.serial_number}
                          </div>
                          <div style={{ flexShrink: 0 }}>
                            {card.is_selected ? (
                              <Box2CheckedStampSvg />
                            ) : (
                              <div style={{ width: "13.5px", height: "13.5px", border: "1.8px solid #64748B", borderRadius: "3px", background: "#FFFFFF" }} />
                            )}
                          </div>
                        </div>
                      </div>
                    ) : (
                      <div
                        key={card.id}
                        style={{
                          borderRadius: "6px",
                          background: "#F8F9FC",
                          boxShadow: "0 1px 2px rgba(15, 23, 42, 0.045)",
                          display: "flex",
                          alignItems: "stretch",
                          minHeight: "68px",
                          height: "auto",
                          boxSizing: "border-box",
                        }}
                      >
                        <div style={{ flex: "0 0 36px", display: "flex", alignItems: "center", justifyContent: "center", paddingLeft: "2px" }}>
                          <Design2CardIconMedia assetId={card.asset_id} iconHint={card.icon_hint} size={38} />
                        </div>
                        <div style={{ flex: 1, minWidth: 0, padding: "3.5px 4px 3px 1.5px", display: "flex", flexDirection: "column", justifyContent: "space-between" }}>
                          <div style={{ minHeight: 0 }}>
                            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "2px" }}>
                              <div
                                style={{
                                  fontSize: "11.8px",
                                  fontWeight: 700,
                                  color: "#0F172A",
                                  lineHeight: 1.15,
                                  wordBreak: "break-word",
                                  whiteSpace: "pre-line",
                                }}
                              >
                                {card.title}
                              </div>
                              <div style={{ fontSize: "9.4px", fontWeight: 700, color: "#475569", flexShrink: 0, lineHeight: 1, paddingTop: "1px" }}>
                                {card.serial_number}
                              </div>
                            </div>
                            {card.value && (
                              <div style={{ fontSize: "11.0px", fontWeight: 700, color: "#15803D", marginTop: "1px", lineHeight: 1.15, wordBreak: "break-word" }}>
                                {card.value}
                              </div>
                            )}
                            {card.description && (
                              <div
                                style={{
                                  fontSize: "10.0px",
                                  fontWeight: 500,
                                  color: "#1E293B",
                                  lineHeight: 1.17,
                                  marginTop: "1.5px",
                                  letterSpacing: "-0.25px",
                                  wordBreak: "break-word",
                                  whiteSpace: "pre-line",
                                }}
                              >
                                {card.description}
                              </div>
                            )}
                          </div>
                          <div style={{ display: "flex", justifyContent: "flex-end", alignItems: "center", marginTop: "auto", paddingTop: "1px", flexShrink: 0 }}>
                            {card.is_selected ? (
                              <Box2CheckedStampSvg />
                            ) : (
                              <div style={{ width: "13.5px", height: "13.5px", border: "1.8px solid #64748B", borderRadius: "3px", background: "#FFFFFF" }} />
                            )}
                          </div>
                        </div>
                      </div>
                    )
                  )}
                </div>
                {overflowCards.length > 0 && showPage2 && (
                  <div style={{ fontSize: "6.8px", fontWeight: 700, color: "#E52320", marginTop: "4px", textAlign: "right" }}>
                    + {overflowCards.length} additional add-ons &amp; full terms continued on Sheet 2 &rarr;
                  </div>
                )}
              </div>
            </>
          )}
        </div>

        <Design2Footer
          whatsappQrSrc="/assets/whatsapp_qr.png"
          agencyName={getVal(fields, "agency_name", "RISKLOCKER SDN. BHD.")}
          agencyRegNo={getVal(fields, "agency_reg_no", "202301041962(1535879-U)")}
        />
      </div>

      {/* PAGE 2: Overflow Continuation & Detailed Benefits Schedule */}
      {showPage2 && (
        <div
          className="d2-page-preview"
          style={{
            width: `${width}px`,
            height: `${height}px`,
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
            background: "#FFFFFF",
            color: "#0F172A",
            fontFamily: D2_CANVAS_FONT_FAMILY,
            boxSizing: "border-box",
            overflow: "hidden",
            boxShadow: "0 4px 14px rgba(0,0,0,0.08)",
          }}
        >
          <div style={{ flex: "1 1 auto", minHeight: 0, padding: "28px 44px 16px 44px", display: "flex", flexDirection: "column" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "12px", borderBottom: "1.5px solid #E2E8F0", paddingBottom: "8px" }}>
              <img src="/assets/brand/logo-horizontal-black.png" alt="RISK LOCKER" style={{ height: "30px", maxWidth: "150px", objectFit: "contain" }} />
              <div style={{ textAlign: "right", flexGrow: 1, padding: "0 12px" }}>
                <div style={{ fontSize: "13px", fontWeight: 900 }}>
                  <span style={{ color: "#0F172A" }}>Benefits &amp; Endorsements Schedule</span>
                  <span style={{ color: "#E52320" }}> | {quoteRef}</span>
                </div>
                <div style={{ fontSize: "8px", fontWeight: 600, color: "#475569", marginTop: "2px" }}>
                  Client: <strong style={{ color: "#0F172A" }}>{custName}</strong> · Vehicle: <strong style={{ color: "#0F172A" }}>{vehPlate}</strong> · Sheet 2
                </div>
              </div>
              {logoSrc && (
                <img src={logoSrc} alt={insurer} style={{ maxHeight: "30px", maxWidth: "98px", width: "auto", height: "auto", objectFit: "contain" }} />
              )}
            </div>

            {overflowCards.length > 0 && (
              <div style={{ marginBottom: "10px" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", borderBottom: "1px solid #64748B", paddingBottom: "3px", marginBottom: "7px" }}>
                  <div style={{ fontSize: "11px", fontWeight: 900, color: "#E52320" }}>
                    Add-On Upgrades <span style={{ color: "#1E293B" }}>++</span>{" "}
                    <span style={{ fontSize: "9.5px", color: "#64748B", fontWeight: 700 }}>
                      (Continued Slots {overflowCards[0].serial_number}–{overflowCards[overflowCards.length - 1].serial_number})
                    </span>
                  </div>
                  <div style={{ fontSize: "7.2px", fontWeight: 700, fontStyle: "italic", color: "#353331" }}>EXTENDED COVERAGE OPTIONS</div>
                </div>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: "7px 8px" }}>
                  {overflowCards.map((card) => (
                    <div
                      key={card.id}
                      style={{
                        background: "#F8F9FC",
                        borderRadius: "6px",
                        boxShadow: "0 1px 2px rgba(15, 23, 42, 0.05)",
                        height: "68px",
                        display: "flex",
                        alignItems: "stretch",
                        overflow: "hidden",
                      }}
                    >
                      <div style={{ flex: "0 0 38px", display: "flex", alignItems: "center", justifyContent: "center", paddingLeft: "3px" }}>
                        <Design2CardIconMedia assetId={card.asset_id} iconHint={card.icon_hint} size={36} />
                      </div>
                      <div style={{ flex: 1, minWidth: 0, padding: "4px 7px 4px 2px", display: "flex", flexDirection: "column", justifyContent: "space-between" }}>
                        <div>
                          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "3px" }}>
                            <div style={{ fontSize: "8.6px", fontWeight: 750, color: "#0F172A", lineHeight: 1.14, paddingTop: "1px", overflow: "hidden", display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical" }}>
                              {card.title}
                            </div>
                            <div style={{ fontSize: "7.2px", fontWeight: 600, color: "#94A3B8", flexShrink: 0, lineHeight: 1 }}>
                              {card.serial_number}
                            </div>
                          </div>
                          {card.value && (
                            <div style={{ fontSize: "7.8px", fontWeight: 800, color: "#15803D", marginTop: "1px", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                              {card.value}
                            </div>
                          )}
                          {card.description && (
                            <div style={{ fontSize: "7.4px", color: "#334155", lineHeight: 1.18, marginTop: "1px", overflow: "hidden", display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical" }}>
                              {card.description}
                            </div>
                          )}
                        </div>
                        <div style={{ display: "flex", justifyContent: "flex-end", alignItems: "center" }}>
                          {card.is_selected ? (
                            <GreenTickSvg size={14} />
                          ) : (
                            <div style={{ width: "10.5px", height: "10.5px", border: "1.8px solid #677184", borderRadius: "1.5px", background: "#FFF" }} />
                          )}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div style={{ marginBottom: "10px" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", borderBottom: "1.5px solid #0F172A", paddingBottom: "3px", marginBottom: "6px" }}>
                <div style={{ fontSize: "11px", fontWeight: 900, color: "#0F172A" }}>
                  Active Coverages &amp; Selected Endorsements <span style={{ color: "#E52320" }}>({selectedScheduleRows.length})</span>
                </div>
                <div style={{ fontSize: "7px", fontWeight: 700, color: "#64748B" }}>FULL POLICY TERMS &amp; LIMITS</div>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "5px 8px" }}>
                {selectedScheduleRows.slice(0, 12).map((row, idx) => (
                  <div key={idx} style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: "8px", padding: "6px 8px", border: "1px solid #E2E8F0", borderRadius: "6px", background: "#FFF" }}>
                    <div style={{ display: "flex", alignItems: "flex-start", gap: "8px", minWidth: 0, flex: 1 }}>
                      <div style={{ width: "26px", height: "26px", borderRadius: "5px", background: "#F8F9FC", border: "1px solid #E2E8F0", display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}>
                        <Design2BenefitIconSvg hint={row.hint} size={20} />
                      </div>
                      <div style={{ minWidth: 0, flex: 1 }}>
                        <div style={{ fontSize: "9.8px", fontWeight: 800, color: "#0F172A" }}>
                          {row.title} {formatAddonValue(row.value) && <span style={{ color: "#15803D", fontSize: "8.6px" }}>({formatAddonValue(row.value)})</span>}
                        </div>
                        <div style={{ fontSize: "8.2px", color: "#334155", lineHeight: 1.28, marginTop: "1px" }}>{row.description}</div>
                      </div>
                    </div>
                    {row.badge && (
                      <span style={{ fontSize: "7.6px", fontWeight: 800, padding: "2px 6px", borderRadius: "4px", whiteSpace: "nowrap", background: "#ECFDF5", color: "#15803D", border: "1px solid #A7F3D0" }}>
                        {row.badge}
                      </span>
                    )}
                  </div>
                ))}
              </div>
            </div>

            {(() => {
              const optionalCards = addonCards.filter((c) => !c.is_selected);
              const overflowGridRows = overflowCards.length > 0 ? Math.ceil(overflowCards.length / 4) : 0;
              const overflowH = overflowGridRows * 75 + (overflowCards.length > 0 ? 34 : 0);
              const activeGridRows = selectedScheduleRows.length > 0 ? Math.ceil(Math.min(selectedScheduleRows.length, 12) / 2) : 0;
              const activeH = activeGridRows * 50 + (selectedScheduleRows.length > 0 ? 32 : 0);
              const remainingBudget = Math.max(0, 875 - overflowH - activeH - 28);
              const optLimit = Math.max(0, Math.floor(remainingBudget / 42) * 2);
              const optSlice = optionalCards.slice(0, optLimit);
              if (optSlice.length === 0) return null;
              return (
                <div style={{ marginBottom: "6px" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", borderBottom: "1px solid #CBD5E1", paddingBottom: "2px", marginBottom: "5px" }}>
                    <div style={{ fontSize: "10px", fontWeight: 800, color: "#334155" }}>
                      Optional Add-On Upgrades Reference <span style={{ fontWeight: 600, color: "#64748B" }}>({optionalCards.length} Available)</span>
                    </div>
                    <div style={{ fontSize: "6.8px", fontWeight: 700, color: "#94A3B8" }}>ASK YOUR ADVISOR TO INCLUDE ANY RIDER</div>
                  </div>
                  <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "4px 8px" }}>
                    {optSlice.map((oc) => (
                      <div key={oc.id} style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: "6px", padding: "4px 7px", border: "1px solid #F1F5F9", borderRadius: "5px", background: "#F8FAFC" }}>
                        <div style={{ display: "flex", alignItems: "flex-start", gap: "6px", minWidth: 0, flex: 1 }}>
                          <div style={{ flexShrink: 0, marginTop: "1px" }}>
                            <Design2BenefitIconSvg hint={oc.icon_hint} size={18} />
                          </div>
                          <div style={{ minWidth: 0 }}>
                            <div style={{ fontSize: "8.5px", fontWeight: 700, color: "#0F172A" }}>
                              {oc.serial_number} · {oc.title} {formatAddonValue(oc.value) && <span style={{ color: "#15803D" }}>({formatAddonValue(oc.value)})</span>}
                            </div>
                            {oc.description && <div style={{ fontSize: "7.4px", color: "#475569", lineHeight: 1.25 }}>{oc.description}</div>}
                          </div>
                        </div>
                        <span style={{ fontSize: "7.0px", fontWeight: 700, padding: "1.5px 4.5px", borderRadius: "3px", whiteSpace: "nowrap", background: "#F8FAFC", color: "#475569", border: "1px solid #E2E8F0" }}>
                          OPTIONAL
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              );
            })()}
          </div>

          <Design2Footer
            whatsappQrSrc="/assets/whatsapp_qr.png"
            agencyName={getVal(fields, "agency_name", "RISKLOCKER SDN. BHD.")}
            agencyRegNo={getVal(fields, "agency_reg_no", "202301041962(1535879-U)")}
          />
        </div>
      )}
    </div>
  );
}
