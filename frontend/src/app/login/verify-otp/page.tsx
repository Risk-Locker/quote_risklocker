"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowCounterClockwise, Clock, EnvelopeSimple, ShieldCheck, WarningCircle } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { clearAuthCache } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

function VerifyOtpInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const maskedEmail = searchParams?.get("masked_email") || "your assigned Outlook inbox";
  const initialTtl = Math.max(30, Math.min(300, Number(searchParams?.get("ttl") || "60") || 60));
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
          setError("Verification code expired after 60 seconds. Please restart Google sign-in from the beginning.");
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
    <main className="flex min-h-screen flex-col items-center justify-center bg-[var(--rl-bg)] px-5 py-8">
      <div className="w-full max-w-[430px]">
        <div className="mb-6 text-center">
          <img src="/assets/brand/logo-black.png" alt="RiskLocker" className="mx-auto h-10 w-auto" />
          <h1 className="mt-4 text-[23px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
            Outlook Verification Code
          </h1>
          <p className="mt-1.5 flex items-center justify-center gap-1.5 text-[13px] text-[var(--rl-text-muted)]">
            <EnvelopeSimple size={16} weight="duotone" />
            <span>
              Sent to <strong>{maskedEmail}</strong>
            </span>
          </p>
        </div>

        <Card className="p-6">
          <div className="mb-4 flex items-center justify-between rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-3.5 py-2.5 text-[13px]">
            <span className="flex items-center gap-1.5 font-semibold text-[var(--rl-text-strong)]">
              <Clock size={16} weight="bold" className={secondsLeft <= 15 ? "text-[var(--rl-red)]" : "text-[var(--rl-text-muted)]"} />
              Time Remaining
            </span>
            <span className={`font-mono text-[15px] font-bold ${secondsLeft <= 15 ? "text-[var(--rl-red)]" : "text-[var(--rl-text-strong)]"}`}>
              {secondsLeft}s
            </span>
          </div>

          <form onSubmit={handleSubmit} className="grid gap-4">
            <label className="grid gap-1.5">
              <span className="text-[13px] font-semibold text-[var(--rl-text-strong)]">
                Enter {codeLength}-Digit Code (Max 3 Attempts · No Resend)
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
                className="text-center font-mono text-[22px] tracking-[0.28em] font-bold h-12"
                autoFocus
                required
              />
            </label>

            {error ? (
              <div className="flex items-start gap-2 rounded-[var(--rl-radius-sm)] bg-[var(--rl-red-light)] px-3 py-2.5 text-[12.5px] font-semibold text-[var(--rl-red)]">
                <WarningCircle size={16} weight="fill" className="shrink-0 mt-0.5" />
                <span>{error}</span>
              </div>
            ) : null}

            {restartRequired ? (
              <Link
                href="/login"
                className="inline-flex h-10 w-full items-center justify-center gap-2 rounded-[var(--rl-radius-sm)] bg-[var(--rl-red)] px-4 text-[13.5px] font-semibold text-white transition-colors hover:opacity-95"
              >
                <ArrowCounterClockwise size={16} weight="bold" />
                <span>Restart Login from Beginning</span>
              </Link>
            ) : (
              <Button
                type="submit"
                loading={submitting}
                disabled={cleanDigits.length < codeLength}
                className="w-full"
                icon={<ShieldCheck size={16} weight="bold" />}
              >
                Verify &amp; Enter System
              </Button>
            )}
          </form>

          <p className="mt-4 text-center text-[12px] text-[var(--rl-text-muted)]">
            For security, expired or failed codes cannot be resent.{" "}
            <Link href="/login" className="font-semibold text-[var(--rl-text-strong)] underline underline-offset-2">
              Start over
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
          <p className="text-sm text-[var(--rl-text-muted)]">Loading verification…</p>
        </main>
      }
    >
      <VerifyOtpInner />
    </Suspense>
  );
}
