"use client";

import React, { Suspense } from "react";
import { AppShell } from "@/components/app-shell";
import { AccountsPartnersHub } from "@/components/accounts/AccountsPartnersHub";

export default function ClientsPage() {
  return (
    <AppShell>
      <Suspense
        fallback={
          <div className="p-12 text-center text-xs text-neutral-400">
            Loading Clients &amp; Subagents...
          </div>
        }
      >
        <AccountsPartnersHub />
      </Suspense>
    </AppShell>
  );
}
