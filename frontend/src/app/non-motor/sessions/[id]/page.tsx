"use client";

import { useParams } from "next/navigation";
import { AppShell } from "@/components/app-shell";
import { NonMotorWorkspace } from "@/components/non-motor/NonMotorWorkspace";

export default function NonMotorSessionDetailPage() {
  const params = useParams<{ id: string }>();
  const sessionId = typeof params?.id === "string" ? params.id : "";

  return (
    <AppShell>
      <NonMotorWorkspace sessionId={sessionId} />
    </AppShell>
  );
}
