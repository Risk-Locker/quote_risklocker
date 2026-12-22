"use client";

import { Suspense } from "react";
import { AppShell } from "@/components/app-shell";
import { ClientsDirectoryView } from "@/components/non-motor/clients/ClientsDirectoryView";
import { PageLoading } from "@/components/ui/page-loading";

export default function NonMotorClientsPage() {
  return (
    <AppShell>
      <Suspense fallback={<PageLoading />}>
        <ClientsDirectoryView />
      </Suspense>
    </AppShell>
  );
}
