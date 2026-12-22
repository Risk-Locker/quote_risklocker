"use client";

import { AppShell } from "@/components/app-shell";
import { NonMotorActivityView } from "@/components/non-motor/activity/NonMotorActivityView";

export default function NonMotorActivityPage() {
  return (
    <AppShell>
      <NonMotorActivityView />
    </AppShell>
  );
}
