/**
 * Timezone-free date display formatters for RiskLocker Quotation Validity & Issue Dates.
 *
 * Strictly parses DMY, YMD, and named-month strings via regex so JS `new Date()`
 * never swaps DD/MM into MM/DD or shifts dates across UTC/local midnight.
 */

const MONTH_NAMES = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
] as const;

const MONTH_SHORT = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
] as const;

const MONTH_LOOKUP: Record<string, number> = {
  jan: 1,
  january: 1,
  januari: 1,
  feb: 2,
  february: 2,
  februari: 2,
  mar: 3,
  march: 3,
  mac: 3,
  apr: 4,
  april: 4,
  may: 5,
  mei: 5,
  jun: 6,
  june: 6,
  jul: 7,
  july: 7,
  julai: 7,
  aug: 8,
  august: 8,
  ogos: 8,
  sep: 9,
  sept: 9,
  september: 9,
  oct: 10,
  october: 10,
  okt: 10,
  oktober: 10,
  nov: 11,
  november: 11,
  dec: 12,
  december: 12,
  dis: 12,
  disember: 12,
};

interface ParsedDateParts {
  year: number;
  month: number; // 1..12
  day: number; // 1..31
}

function isValidCalendarDate(year: number, month: number, day: number): boolean {
  if (year < 2000 || year > 2099 || month < 1 || month > 12 || day < 1 || day > 31) {
    return false;
  }
  const dt = new Date(Date.UTC(year, month - 1, day));
  return (
    dt.getUTCFullYear() === year &&
    dt.getUTCMonth() === month - 1 &&
    dt.getUTCDate() === day
  );
}

export function parseQuotationDateParts(raw: string | null | undefined): ParsedDateParts | null {
  if (!raw) return null;
  let s = String(raw).trim();
  if (!s) return null;

  // Strip trailing time suffixes (e.g. "12:15:09 PM", "T12:15:09Z")
  s = s.replace(/[T\s]+\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:\s*(?:AM|PM|UTC|GMT|MYT|[+-]\d{2}:?\d{2})|Z)?$/i, "").trim();
  // Collapse loose spaces around delimiters (e.g. "2026 - 01 -07", "30 -11-2026")
  s = s.replace(/\s*([-/.])\s*/g, "$1").replace(/\s+/g, " ").trim();

  const ymd = s.match(/^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$/);
  if (ymd) {
    const year = Number(ymd[1]);
    const month = Number(ymd[2]);
    const day = Number(ymd[3]);
    return isValidCalendarDate(year, month, day) ? { year, month, day } : null;
  }

  const dmy = s.match(/^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$/);
  if (dmy) {
    const day = Number(dmy[1]);
    const month = Number(dmy[2]);
    const year = Number(dmy[3]);
    return isValidCalendarDate(year, month, day) ? { year, month, day } : null;
  }

  const named = s.match(/^(\d{1,2})[\s-]+([A-Za-z]+),?[\s-]+(\d{4})$/);
  if (named) {
    const day = Number(named[1]);
    const month = MONTH_LOOKUP[named[2].toLowerCase()];
    const year = Number(named[3]);
    if (month && isValidCalendarDate(year, month, day)) {
      return { year, month, day };
    }
  }

  return null;
}

/**
 * Formats a date string as "6 December 2026" (no leading zero on single-digit day).
 * Returns trimmed input if unparseable (to avoid clobbering live typing), or "" if empty.
 */
export function formatValidityDisplayDate(raw: string | null | undefined): string {
  const s = String(raw ?? "").trim();
  if (!s) return "";
  const parts = parseQuotationDateParts(s);
  if (!parts) return s;
  return `${parts.day} ${MONTH_NAMES[parts.month - 1]} ${parts.year}`;
}

/**
 * Formats a source PDF issue date compactly as "30 Nov 2026" for workspace helper captions.
 */
export function formatShortIssueDate(raw: string | null | undefined): string {
  const s = String(raw ?? "").trim();
  if (!s) return "";
  const parts = parseQuotationDateParts(s);
  if (!parts) return s;
  return `${parts.day} ${MONTH_SHORT[parts.month - 1]} ${parts.year}`;
}
