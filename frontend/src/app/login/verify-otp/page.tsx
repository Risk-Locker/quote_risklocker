"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowCounterClockwise, Clock, WarningCircle } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { clearAuthCache } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

function VerifyOtpInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialTtl = Math.max(30, Math.min(300, Number(searchParams?.get("ttl") || "120") || 120));
  const codeLength = Number(searchParams?.get("len") || "8") === 6 ? 6 : 8;

  const [code, setCode] = useState("");
  const [secondsLeft, setSecondsLeft] = useState(initialTtl);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [restartRequired, setRestartRequired] = useState(false);

  useEffect(() => {
    if (restartRequired || secondsLeft <= 0) return;
    const timer = setInterval(() => {
      setSecondsLeft((prev) => {
        if (prev <= 1) {
          clearInterval(timer);
          setRestartRequired(true);
          setError("Verification code expired. Please sign in again.");
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => clearInterval(timer);
  }, [restartRequired, secondsLeft]);

  const cleanDigits = useMemo(() => code.replace(/\D/g, "").slice(0, codeLength), [code, codeLength]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (restartRequired || cleanDigits.length < 6) return;
    setSubmitting(true);
    setError("");
    try {
      const res = await api<{ user: unknown; redirect_to?: string }>("/auth/otp/verify", {
        method: "POST",
        body: JSON.stringify({ code: cleanDigits }),
      });
      clearAuthCache();
      router.replace((res.redirect_to || "/upload/marketing-comparison") as never);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Verification failed.";
      setError(msg);
      const status = (err as { status?: number })?.status;
      if (
        status === 401 &&
        (msg.toLowerCase().includes("restart") || msg.toLowerCase().includes("expired") || msg.toLowerCase().includes("invalidated"))
      ) {
        setRestartRequired(true);
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="flex min-h-screen flex-col items-center justify-center bg-[var(--rl-bg)] px-5 py-10">
      <div className="w-full max-w-[400px]">
        <div className="mb-6 text-center">
          <img src="/assets/brand/logo-black.png" alt="RiskLocker" className="mx-auto h-9 w-auto" />
          <h1 className="mt-5 text-[22px] font-bold tracking-tight text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
            Verification
          </h1>
          <p className="mt-1 text-[13px] text-[var(--rl-text-muted)]">
            Enter the {codeLength}-digit verification code sent to your registered inbox.
          </p>
        </div>

        <Card className="p-6">
          <div className="mb-4 flex items-center justify-between rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-3.5 py-2 text-[12.5px]">
            <span className="flex items-center gap-1.5 font-medium text-[var(--rl-text-muted)]">
              <Clock size={15} weight="bold" className={secondsLeft <= 15 ? "text-[var(--rl-red)]" : "text-[var(--rl-text-muted)]"} />
              Time remaining
            </span>
            <span className={`font-mono text-[14px] font-bold ${secondsLeft <= 15 ? "text-[var(--rl-red)]" : "text-[var(--rl-text-strong)]"}`}>
              {Math.floor(secondsLeft / 60)}:{String(secondsLeft % 60).padStart(2, "0")}
            </span>
          </div>

          <form onSubmit={handleSubmit} className="grid gap-4">
            <label className="grid gap-1.5">
              <span className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">
                Verification Code
              </span>
              <Input
                type="text"
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={codeLength}
                placeholder={"0".repeat(codeLength)}
                value={cleanDigits}
                disabled={restartRequired || submitting}
                onChange={(e) => setCode(e.target.value)}
                className="h-12 text-center font-mono text-[22px] font-bold tracking-[0.28em]"
                autoFocus
                required
              />
            </label>

            {error ? (
              <div className="flex items-start gap-2 rounded-[var(--rl-radius-sm)] bg-[var(--rl-red-light)] px-3 py-2.5 text-[12.5px] font-medium text-[var(--rl-red)]">
                <WarningCircle size={16} weight="fill" className="mt-0.5 shrink-0" />
                <span>{error}</span>
              </div>
            ) : null}

            {restartRequired ? (
              <Link
                href="/login"
                className="inline-flex h-10 w-full items-center justify-center gap-2 rounded-[var(--rl-radius-sm)] bg-[var(--rl-primary)] px-4 text-[13.5px] font-semibold text-white transition-colors hover:bg-[var(--rl-primary-hover)]"
              >
                <ArrowCounterClockwise size={15} weight="bold" />
                <span>Sign in again</span>
              </Link>
            ) : (
              <Button
                type="submit"
                loading={submitting}
                disabled={cleanDigits.length < codeLength}
                className="w-full"
              >
                Verify
              </Button>
            )}
          </form>

          <p className="mt-4 text-center text-[12px] text-[var(--rl-text-muted)]">
            <Link href="/login" className="font-medium text-[var(--rl-text-strong)] underline underline-offset-2">
              Back to sign in
            </Link>
          </p>
        </Card>
      </div>
    </main>
  );
}

export default function VerifyOtpPage() {
  return (
    <Suspense
      fallback={
        <main className="grid min-h-screen place-items-center bg-[var(--rl-bg)] px-5">
          <p className="text-sm text-[var(--rl-text-muted)]">Loading…</p>
        </main>
      }
    >
      <VerifyOtpInner />
    </Suspense>
  );
}
