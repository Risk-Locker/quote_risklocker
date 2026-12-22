"use client";

import { Suspense } from "react";
import { AppShell } from "@/components/app-shell";
import { NonMotorStudioShell } from "@/components/non-motor/studio/NonMotorStudioShell";
import { PageLoading } from "@/components/ui/page-loading";

export default function NonMotorStudioPage() {
  return (
    <AppShell>
      <Suspense fallback={<PageLoading />}>
        <NonMotorStudioShell />
      </Suspense>
    </AppShell>
  );
}
