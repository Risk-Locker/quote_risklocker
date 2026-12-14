"use client";

import React, { Suspense, useEffect } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import type { Route } from "next";
import { AppShell } from "@/components/app-shell";

function ClientRecordsRedirectInner() {
  const router = useRouter();
  const searchParams = useSearchParams();

  useEffect(() => {
    const qs = new URLSearchParams();
    const tab = searchParams.get("tab");
    if (tab) qs.set("tab", tab);
    const s = searchParams.get("search");
    if (s) qs.set("search", s);
    const hc = searchParams.get("highlight_client");
    if (hc) qs.set("highlight_client", hc);
    const queryStr = qs.toString();
    router.replace((queryStr ? `/clients?${queryStr}` : "/clients") as Route);
  }, [router, searchParams]);

  return (
    <div className="p-12 text-center text-xs text-[#6e6e73]">
      Redirecting to Clients &amp; Subagents...
    </div>
  );
}

export default function ClientRecordsRedirectPage() {
  return (
    <AppShell>
      <Suspense
        fallback={
          <div className="p-12 text-center text-xs text-[#6e6e73]">
            Loading Clients &amp; Subagents...
          </div>
        }
      >
        <ClientRecordsRedirectInner />
      </Suspense>
    </AppShell>
  );
}
