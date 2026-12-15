"use client";

import { AppShell } from "@/components/app-shell";
import { NonMotorTrashView } from "@/components/non-motor/trash/NonMotorTrashView";

export default function NonMotorTrashPage() {
  return (
    <AppShell>
      <NonMotorTrashView />
    </AppShell>
  );
}
