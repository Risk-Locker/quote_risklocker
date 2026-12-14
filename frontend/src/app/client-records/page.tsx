import { redirect } from "next/navigation";
import type { Route } from "next";

export default async function ClientRecordsRedirectPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const sp = await searchParams;
  const qs = new URLSearchParams();
  for (const key of ["tab", "search", "highlight_client"] as const) {
    const raw = sp[key];
    const val = Array.isArray(raw) ? raw[0] : raw;
    if (val) qs.set(key, val);
  }
  const queryStr = qs.toString();
  redirect((queryStr ? `/clients?${queryStr}` : "/clients") as Route);
}
