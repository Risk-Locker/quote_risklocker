"use client";

import React from "react";
import { AppShell } from "@/components/app-shell";
import { VerificationQueueClient } from "@/components/verification/verification-queue-client";

export default function VerificationQueuePage() {
  return (
    <AppShell>
      <div className="w-full max-w-6xl mx-auto px-2 sm:px-4 py-4 space-y-4">
        <div className="border-b border-[var(--rl-border)] pb-4">
          <h1 className="text-xl font-bold text-[var(--rl-text)] tracking-tight">
            AI Verification &amp; Purity Audit Queue
          </h1>
          <p className="text-xs text-[var(--rl-text-muted)] mt-1">
            Review pre-ledger AI conflict holds, cross-workspace value warnings, and read-only historical purity sweeps.
          </p>
        </div>
        <VerificationQueueClient />
      </div>
    </AppShell>
  );
}
