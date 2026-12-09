export const MALAYSIA_TIME_ZONE = "Asia/Kuala_Lumpur";

export function parseIsoDate(value: string | number | Date | null | undefined): Date | null {
  if (value === null || value === undefined || value === "") return null;
  if (value instanceof Date) {
    return Number.isNaN(value.getTime()) ? null : value;
  }
  if (typeof value === "number") {
    const dt = new Date(value);
    return Number.isNaN(dt.getTime()) ? null : dt;
  }
  const raw = String(value).trim();
  if (!raw) return null;
  // Normalize naive ISO datetime timestamps without explicit offset to UTC before converting to MYT.
  const needsUtc =
    /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?$/.test(raw);
  const normalized = needsUtc ? `${raw.replace(" ", "T")}Z` : raw;
  const dt = new Date(normalized);
  return Number.isNaN(dt.getTime()) ? null : dt;
}

export function formatMalaysiaDateTime(
  value: string | number | Date | null | undefined,
  fallback = "—",
): string {
  const dt = parseIsoDate(value);
  if (!dt) return fallback;
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: MALAYSIA_TIME_ZONE,
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: true,
  }).format(dt);
}

export function formatMalaysiaDate(
  value: string | number | Date | null | undefined,
  fallback = "—",
  options?: Intl.DateTimeFormatOptions,
): string {
  const dt = parseIsoDate(value);
  if (!dt) return fallback;
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: MALAYSIA_TIME_ZONE,
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    ...options,
  }).format(dt);
}

export function formatMalaysiaTime(
  value: string | number | Date | null | undefined,
  options?: { hour12?: boolean; includeSeconds?: boolean },
  fallback = "—",
): string {
  const dt = parseIsoDate(value);
  if (!dt) return fallback;
  const includeSeconds = options?.includeSeconds ?? true;
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: MALAYSIA_TIME_ZONE,
    hour: "2-digit",
    minute: "2-digit",
    ...(includeSeconds ? { second: "2-digit" } : {}),
    hour12: options?.hour12 ?? true,
  }).format(dt);
}
