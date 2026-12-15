"use client";

import { AppShell } from "@/components/app-shell";
import { NonMotorCopilotWorkspace } from "@/components/non-motor/copilot/NonMotorCopilotWorkspace";

export default function NonMotorCopilotPage() {
  return (
    <AppShell>
      <div className="h-[calc(100vh-100px)] min-h-[560px] rounded-[var(--rl-radius)] border border-[var(--rl-border)] overflow-hidden shadow-card">
        <NonMotorCopilotWorkspace variant="page" />
      </div>
    </AppShell>
  );
}
