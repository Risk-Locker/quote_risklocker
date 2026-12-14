"use client";

import React, { Suspense, useEffect } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import type { Route } from "next";
import { AppShell } from "@/components/app-shell";

function SubagentsRedirectInner() {
  const router = useRouter();
  const searchParams = useSearchParams();

  useEffect(() => {
    const qs = new URLSearchParams();
    qs.set("tab", "subagents");
    const s = searchParams.get("search");
    if (s) qs.set("search", s);
    router.replace(`/clients?${qs.toString()}` as Route);
  }, [router, searchParams]);

  return (
    <div className="p-12 text-center text-xs text-[#6e6e73]">
      Redirecting to Clients &amp; Subagents...
    </div>
  );
}

export default function SubagentsRedirectPage() {
  return (
    <AppShell>
      <Suspense
        fallback={
          <div className="p-12 text-center text-xs text-[#6e6e73]">
            Loading Subagents...
          </div>
        }
      >
        <SubagentsRedirectInner />
      </Suspense>
    </AppShell>
  );
}
