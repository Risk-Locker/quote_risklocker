"use client";

import type { Route } from "next";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { AppShell } from "@/components/app-shell";
import { PageLoading } from "@/components/ui/page-loading";

export default function NonMotorLegacyCompareRedirect() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/non-motor" as Route);
  }, [router]);
  return (
    <AppShell>
      <PageLoading />
    </AppShell>
  );
}
