"use client";

import { AppShell } from "@/components/app-shell";
import { NonMotorSessionsView } from "@/components/non-motor/NonMotorSessionsView";

export default function NonMotorPage() {
  return (
    <AppShell>
      <NonMotorSessionsView />
    </AppShell>
  );
}
