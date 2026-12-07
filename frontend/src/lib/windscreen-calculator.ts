import { api } from "@/lib/api";

export interface WindscreenLookupPayload {
  brand?: string | null;
  model?: string | null;
  manufacture_year?: number | string | null;
  vehicle_type?: string | null;
  tenure_id?: string | null;
  session_id?: string | null;
}

export interface WindscreenLookupResponse {
  matched: boolean;
  coverage_amount: number | null;
  premium_amount: number | null;
  matched_label: string | null;
  matched_brand: string | null;
  reason: string | null;
}

/**
 * Call the read-only Windscreen2U catalog calculator endpoint on demand.
 */
export async function calculateWindscreenFromCatalog(
  payload: WindscreenLookupPayload
): Promise<WindscreenLookupResponse> {
  return api<WindscreenLookupResponse>("/comparison/calculate-windscreen", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
