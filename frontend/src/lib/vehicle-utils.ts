/**
 * Utility helpers to format vehicle display names with 'N/A' for unplated cars
 * (never leaking chassis or engine numbers into the vehicle plate position).
 */

const UNPLATED_TOKENS = new Set([
  "",
  "N/A",
  "NA",
  "TBA",
  "TBD",
  "NONE",
  "NIL",
  "UNKNOWN",
  "UNPLATED",
  "UNREGISTERED",
  "NOTSTATED",
  "NOT STATED",
  "PENDING",
  "MISSING",
  "-",
  "--",
]);

export function isUnplatedVehicle(
  vehicleNo?: string | null,
  isProvisional?: boolean | null,
  chassisNo?: string | null,
  engineNo?: string | null
): boolean {
  if (isProvisional) return true;
  const raw = String(vehicleNo || "").trim();
  if (!raw) return true;
  const upper = raw.toUpperCase();
  if (
    UNPLATED_TOKENS.has(upper) ||
    upper.startsWith("UNPLATED") ||
    upper.startsWith("CHASSIS:") ||
    upper.startsWith("ENGINE:") ||
    upper.startsWith("NO-PLATE")
  ) {
    return true;
  }
  const compact = upper.replace(/[^A-Z0-9]/g, "");
  if (chassisNo && compact === chassisNo.trim().toUpperCase().replace(/[^A-Z0-9]/g, "")) {
    return true;
  }
  if (engineNo && compact === engineNo.trim().toUpperCase().replace(/[^A-Z0-9]/g, "")) {
    return true;
  }
  return false;
}

export function getVehicleDisplayName(
  vehicleNo?: string | null,
  chassisNo?: string | null,
  engineNo?: string | null,
  isProvisional?: boolean | null
): string {
  if (isUnplatedVehicle(vehicleNo, isProvisional, chassisNo, engineNo)) {
    return "N/A";
  }
  return String(vehicleNo || "").trim();
}

/**
 * Deduplicate brand and model when formatting full vehicle name.
 * e.g., brand: "HONDA", model: "HONDA CRF250" -> "HONDA CRF250"
 * e.g., brand: "HONDA", model: "CRF250" -> "HONDA CRF250"
 */
export function formatBrandAndModel(
  brand?: string | null,
  model?: string | null
): string {
  const b = (brand || "").trim();
  const m = (model || "").trim();
  if (!b) return m;
  if (!m) return b;
  if (m.toLowerCase().startsWith(b.toLowerCase())) {
    return m;
  }
  return `${b} ${m}`;
}

/**
 * Helper to determine if brand should be rendered alongside model in separated JSX blocks.
 */
export function shouldDisplayBrand(
  brand?: string | null,
  model?: string | null
): boolean {
  const b = (brand || "").trim();
  const m = (model || "").trim();
  if (!b) return false;
  if (!m) return true;
  return !m.toLowerCase().startsWith(b.toLowerCase());
}
