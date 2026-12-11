"use client";

import Link from "next/link";
import type { Route } from "next";
import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { PageLoading } from "@/components/ui/page-loading";
import { api } from "@/lib/api";
import type {
  NonMotorSessionDetail,
  NonMotorSessionListItem,
} from "@/components/non-motor/types";

const LAST_SESSION_STORAGE_KEY = "rl_nm_last_session_id";

export default function NonMotorCompareLauncherPage() {
  const router = useRouter();
  const [errorMsg, setErrorMsg] = useState("");
  const launchInFlightRef = useRef(false);

  const launchWorkspace = useCallback(async () => {
    if (launchInFlightRef.current) return;
    launchInFlightRef.current = true;
    setErrorMsg("");

    try {
      const listRes = await api<{ sessions: NonMotorSessionListItem[] }>("/non-motor/sessions");
      const sessions = listRes.sessions || [];

      let targetId: string | null = null;
      if (typeof window !== "undefined") {
        try {
          const lastId = window.localStorage.getItem(LAST_SESSION_STORAGE_KEY);
          if (lastId && sessions.some((s) => s.id === lastId)) {
            targetId = lastId;
          }
        } catch {}
      }

      if (!targetId && sessions.length > 0) {
        targetId = sessions[0].id;
      }

      if (!targetId) {
        const created = await api<NonMotorSessionDetail>("/non-motor/sessions", {
          method: "POST",
          body: JSON.stringify({
            title: "New Comparison",
            policy_class: null,
          }),
        });
        targetId = created.id;
      }

      router.replace(`/non-motor/sessions/${targetId}` as Route);
    } catch (err) {
      launchInFlightRef.current = false;
      setErrorMsg(
        err instanceof Error
          ? err.message
          : "Could not open Non-Motor Comparison Workspace.",
      );
    }
  }, [router]);

  useEffect(() => {
    void launchWorkspace();
  }, [launchWorkspace]);

  return (
    <AppShell>
      {errorMsg ? (
        <div className="mx-auto max-w-md rounded-lg border border-[var(--rl-border)] bg-[var(--rl-surface)] p-6 text-center shadow-card">
          <h1 className="text-base font-semibold text-[var(--rl-text-strong)]">
            Unable to open Comparison Workspace
          </h1>
          <p className="mt-2 text-sm text-[var(--rl-text-muted)]">{errorMsg}</p>
          <div className="mt-5 flex items-center justify-center gap-2">
            <Button type="button" onClick={() => void launchWorkspace()}>
              Retry
            </Button>
            <Link href={"/non-motor" as Route}>
              <Button type="button" variant="secondary">
                Go to Sessions
              </Button>
            </Link>
          </div>
        </div>
      ) : (
        <PageLoading />
      )}
    </AppShell>
  );
}
