import { redirect } from "next/navigation";
import type { Route } from "next";

export default async function SubagentsRedirectPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const sp = await searchParams;
  const qs = new URLSearchParams();
  qs.set("tab", "subagents");
  const rawSearch = sp.search;
  const searchVal = Array.isArray(rawSearch) ? rawSearch[0] : rawSearch;
  if (searchVal) qs.set("search", searchVal);
  redirect(`/clients?${qs.toString()}` as Route);
}
