/**
 * 5-Sen Ceiling Rounding Helper (1:1 parity with backend `apply_5sen_ceiling_rounding`).
 *
 * Strictly rounds UP (ceiling) to the next multiple of RM 0.05 using integer-cent
 * arithmetic to avoid IEEE-754 floating-point drift:
 *   0.00 -> 0.00
 *   0.14 -> 0.15
 *   0.15 -> 0.15
 *   0.17 -> 0.20
 *   45.97 -> 46.00
 */

function parseNumericAmount(raw: number | string | null | undefined): number {
  if (raw === null || raw === undefined || raw === "") return 0;
  if (typeof raw === "number") return Number.isFinite(raw) ? raw : 0;
  const cleaned = String(raw).replace(/[^0-9.-]/g, "");
  if (!cleaned || cleaned === "-" || cleaned === "." || cleaned === "-.") return 0;
  const parsed = Number(cleaned);
  return Number.isFinite(parsed) ? parsed : 0;
}

export function roundUp5Sen(raw: number | string | null | undefined): number {
  const num = parseNumericAmount(raw);
  const totalCents = Math.round(num * 100);
  if (totalCents === 0) return 0;
  const sign = totalCents < 0 ? -1 : 1;
  const absCents = Math.abs(totalCents);
  const rem = absCents % 5;
  const roundedAbsCents = rem === 0 ? absCents : absCents + (5 - rem);
  return (sign * roundedAbsCents) / 100;
}

export function formatRoundUp5SenMoney(raw: number | string | null | undefined): string {
  const rounded = roundUp5Sen(raw);
  return rounded.toLocaleString("en-MY", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}
