"use client";

import { AppShell } from "@/components/app-shell";
import { NonMotorIntakeShell } from "@/components/non-motor/intake/NonMotorIntakeShell";

export default function NonMotorIntakePage() {
  return (
    <AppShell>
      <NonMotorIntakeShell />
    </AppShell>
  );
}
