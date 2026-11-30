/**
 * Canonical Vehicle Capacity parser & formatter for Risklocker frontend.
 *
 * Mirrors `backend/app/domain/motor/vehicle_capacity.py`:
 * - ICE: `CC`
 * - EV: `kW` or `W`
 * - Commercial Heavy (Lorry / Truck): `KG` or `TON`
 *
 * Rejects non-capacity label noise (e.g. "Tempat Duduk Termasuk Pemandu",
 * "Seating Capacity", NRICs, plates, unanchored bare numbers) -> "".
 */

export type CapacityUnit = "cc" | "kw" | "w" | "kg" | "ton";
export type CapacityFamily = "ice" | "ev" | "commercial";

export interface ParsedVehicleCapacity {
  num: string;
  numericValue: number;
  unit: CapacityUnit;
  family: CapacityFamily;
  isValid: boolean;
}

const COMMERCIAL_TYPES = new Set(["lorry", "truck", "commercial", "evcommercial"]);

const REJECT_RE =
  /tempat\s*duduk|pemandu|penumpang|seating|passenger|seats?|comprehensive|market\s*value|agreed\s*value|sum\s*insured|chassis|policy|quotation|excess|not\s*applicable|^n\/a$|^none$|^nil$|^unknown$|^\s*(?:rm|myr)\b/i;

const EXPLICIT_CAP_RE =
  /^(?:\(\s*)?(?:(?:BDM|BTM|GVW)\s*[:\-]?\s*)?((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*(C\.C\.?|CC|KILOWATTS?|KW|WATTS?|W|KILOGRAMS?|KGM|KGS?|TONNES?|TONS?|TON|MT|TAN)(?:\s*\))?$/i;

const PURE_NUM_RE = /^((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)$/;

export function getDefaultUnitForVehicleType(vehicleType?: string | null): CapacityUnit {
  const vt = (vehicleType || "").trim().toLowerCase();
  if (COMMERCIAL_TYPES.has(vt)) return "kg";
  if (vt.startsWith("ev")) return "kw";
  return "cc";
}

export function getFamilyForUnit(unit: CapacityUnit): CapacityFamily {
  if (unit === "kw" || unit === "w") return "ev";
  if (unit === "kg" || unit === "ton") return "commercial";
  return "ice";
}

function normalizeUnitToken(rawUnit: string): CapacityUnit | null {
  const u = rawUnit.trim().toLowerCase().replace(/\./g, "");
  if (u === "cc") return "cc";
  if (u === "kw" || u === "kilowatt" || u === "kilowatts") return "kw";
  if (u === "w" || u === "watt" || u === "watts") return "w";
  if (u === "kg" || u === "kgs" || u === "kgm" || u === "kilogram" || u === "kilograms") return "kg";
  if (u === "ton" || u === "tons" || u === "tonne" || u === "tonnes" || u === "mt" || u === "tan") return "ton";
  return null;
}

function isWithinUnitBounds(val: number, unit: CapacityUnit): boolean {
  if (!Number.isFinite(val) || val <= 0) return false;
  switch (unit) {
    case "cc":
      return val >= 50 && val <= 16000;
    case "kw":
      return val >= 1 && val <= 2500;
    case "w":
      return val >= 1000 && val <= 2500000;
    case "kg":
      return val >= 100 && val <= 100000;
    case "ton":
      return val >= 0.5 && val <= 100;
  }
}

function formatNumberPlain(val: number): string {
  if (Number.isInteger(val)) return String(val);
  return String(Number(val.toFixed(2)));
}

export function parseVehicleCapacity(
  raw?: string | null,
  vehicleType?: string | null
): ParsedVehicleCapacity {
  const defaultUnit = getDefaultUnitForVehicleType(vehicleType);
  const fallback: ParsedVehicleCapacity = {
    num: "",
    numericValue: 0,
    unit: defaultUnit,
    family: getFamilyForUnit(defaultUnit),
    isValid: false,
  };

  const trimmed = (raw || "").trim();
  if (!trimmed || REJECT_RE.test(trimmed)) {
    return fallback;
  }

  const mExplicit = trimmed.match(EXPLICIT_CAP_RE);
  if (mExplicit) {
    const rawNum = mExplicit[1].replace(/,/g, "");
    const numericValue = Number(rawNum);
    let unit = normalizeUnitToken(mExplicit[2]);
    if (!unit || !Number.isFinite(numericValue) || numericValue <= 0) {
      return fallback;
    }
    const vtLow = (vehicleType || "").trim().toLowerCase();
    if (unit === "ton" && COMMERCIAL_TYPES.has(vtLow) && numericValue >= 500 && numericValue <= 100000) {
      unit = "kg";
    }
    if (!isWithinUnitBounds(numericValue, unit)) {
      return fallback;
    }
    return {
      num: formatNumberPlain(numericValue),
      numericValue,
      unit,
      family: getFamilyForUnit(unit),
      isValid: true,
    };
  }

  const mBare = trimmed.match(PURE_NUM_RE);
  if (mBare) {
    const rawNum = mBare[1].replace(/,/g, "");
    const numericValue = Number(rawNum);
    if (!Number.isFinite(numericValue) || numericValue <= 0) {
      return fallback;
    }
    const vtLow = (vehicleType || "").trim().toLowerCase();
    let unit: CapacityUnit = defaultUnit;
    if (COMMERCIAL_TYPES.has(vtLow)) {
      if (numericValue >= 0.5 && numericValue <= 100) unit = "ton";
      else if (numericValue >= 500 && numericValue <= 100000) unit = "kg";
      else return fallback;
    } else if (vtLow.startsWith("ev")) {
      if (numericValue >= 5000 && numericValue <= 2500000) unit = "w";
      else if (numericValue >= 1 && numericValue <= 2500) unit = "kw";
      else return fallback;
    } else if (!isWithinUnitBounds(numericValue, "cc")) {
      return fallback;
    }
    return {
      num: formatNumberPlain(numericValue),
      numericValue,
      unit,
      family: getFamilyForUnit(unit),
      isValid: true,
    };
  }

  return fallback;
}

export function formatCapacityInput(num: string, unit: CapacityUnit): string {
  const cleanNum = num.replace(/,/g, "").trim();
  if (!cleanNum) return "";
  switch (unit) {
    case "kg":
      return `${cleanNum} KG`;
    case "ton":
      return `${cleanNum} TON`;
    case "kw":
      return `${cleanNum} kW`;
    case "w":
      return `${cleanNum} W`;
    default:
      return `${cleanNum} CC`;
  }
}

export function formatVehicleCapacity(raw?: string | null, vehicleType?: string | null): string {
  const parsed = parseVehicleCapacity(raw, vehicleType);
  if (!parsed.isValid || !parsed.num) return "";
  return formatCapacityInput(parsed.num, parsed.unit);
}

export function formatVehicleCapacityForPdf(raw?: string | null, vehicleType?: string | null): string {
  const parsed = parseVehicleCapacity(raw, vehicleType);
  if (!parsed.isValid || !parsed.num) return "";
  return parsed.unit === "cc" ? `${parsed.num} cc` : formatCapacityInput(parsed.num, parsed.unit);
}

export function getCapacityConversionHint(num: string, unit: CapacityUnit): string | null {
  const val = Number(num.replace(/,/g, "").trim());
  if (!Number.isFinite(val) || val <= 0) return null;
  if (unit === "ton") {
    return `= ${(val * 1000).toLocaleString("en-MY")} KG`;
  }
  if (unit === "kg" && val >= 500) {
    const tons = Number((val / 1000).toFixed(2));
    return `= ${tons} TON`;
  }
  if (unit === "w") {
    const kw = Number((val / 1000).toFixed(2));
    return `= ${kw} kW`;
  }
  if (unit === "kw") {
    return `= ${(val * 1000).toLocaleString("en-MY")} W`;
  }
  return null;
}
