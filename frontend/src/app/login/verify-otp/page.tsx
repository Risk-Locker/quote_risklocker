"use client";

import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowCounterClockwise, Clock, WarningCircle } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { clearAuthCache } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

type OtpStatusResponse = {
  active: boolean;
  reason?: string;
  remaining_seconds?: number;
  code_length?: number;
  attempts_remaining?: number;
};

function normalizeArabicDigits(input: string): string {
  return input
    .normalize("NFKC")
    .replace(/[\u0660-\u0669]/g, (ch) => String(ch.charCodeAt(0) - 0x0660))
    .replace(/[\u06f0-\u06f9]/g, (ch) => String(ch.charCodeAt(0) - 0x06f0));
}

function extractOtpDigits(raw: string, length: number): string {
  const normalized = normalizeArabicDigits(raw || "");
  const exactTokenMatch = normalized.match(new RegExp(`(?:^|\\D)(\\d{${length}})(?:\\D|$)`));
  if (exactTokenMatch?.[1]) {
    return exactTokenMatch[1];
  }
  return normalized.replace(/\D/g, "").slice(0, length);
}

function VerifyOtpInner() {
  const searchParams = useSearchParams();
  const initialTtl = Math.max(30, Math.min(300, Number(searchParams?.get("ttl") || "120") || 120));
  const initialCodeLength = Number(searchParams?.get("len") || "8") === 6 ? 6 : 8;

  const [codeLength, setCodeLength] = useState(initialCodeLength);
  const [code, setCode] = useState("");
  const [secondsLeft, setSecondsLeft] = useState(initialTtl);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [restartRequired, setRestartRequired] = useState(false);
  const expiresAtRef = useRef<number>(Date.now() + initialTtl * 1000);

  useEffect(() => {
    let cancelled = false;
    api<OtpStatusResponse>("/auth/otp/status")
      .then((status) => {
        if (cancelled) return;
        if (!status.active) {
          setRestartRequired(true);
          setSecondsLeft(0);
          if (status.reason === "missing_cookie") {
            setError(
              "Your verification session cookie was not found in this browser. Make sure cookies are enabled and start sign-in again in this same browser.",
            );
          } else if (status.reason === "expired") {
            setError("Verification code expired. Please sign in again.");
          } else {
            setError("Verification session is no longer active. Please sign in again.");
          }
          return;
        }
        if (status.code_length === 6 || status.code_length === 8) {
          setCodeLength(status.code_length);
        }
        if (typeof status.remaining_seconds === "number") {
          const rem = Math.max(1, status.remaining_seconds);
          expiresAtRef.current = Date.now() + rem * 1000;
          setSecondsLeft(rem);
        }
      })
      .catch(() => {
        // Non-blocking preflight: submit path still validates server-side
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (restartRequired) return;
    const syncRemaining = () => {
      const rem = Math.max(0, Math.ceil((expiresAtRef.current - Date.now()) / 1000));
      setSecondsLeft(rem);
      if (rem <= 0) {
        setRestartRequired(true);
        setError("Verification code expired. Please sign in again.");
      }
    };
    syncRemaining();
    const timer = setInterval(syncRemaining, 1000);
    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        syncRemaining();
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [restartRequired]);

  const cleanDigits = useMemo(() => extractOtpDigits(code, codeLength), [code, codeLength]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (restartRequired || cleanDigits.length < codeLength) return;
    setSubmitting(true);
    setError("");
    try {
      const res = await api<{ user: unknown; redirect_to?: string }>("/auth/otp/verify", {
        method: "POST",
        body: JSON.stringify({ code: cleanDigits }),
      });
      clearAuthCache();
      const rawTarget = typeof res.redirect_to === "string" ? res.redirect_to : "";
      const target =
        rawTarget.startsWith("/") && !rawTarget.startsWith("//") && !rawTarget.includes("://")
          ? rawTarget
          : "/hub";
      window.location.assign(target);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Verification failed.";
      setError(msg);
      const status = (err as { status?: number })?.status;
      const lowerMsg = msg.toLowerCase();
      if (
        (status === 401 &&
          (lowerMsg.includes("restart") || lowerMsg.includes("expired") || lowerMsg.includes("invalidated"))) ||
        (status === 403 && (lowerMsg.includes("security token") || lowerMsg.includes("restart")))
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
                pattern="[0-9]*"
                autoComplete="one-time-code"
                placeholder={"0".repeat(codeLength)}
                value={cleanDigits}
                disabled={restartRequired || submitting}
                onChange={(e) => setCode(extractOtpDigits(e.target.value, codeLength))}
                onPaste={(e) => {
                  const pasted = e.clipboardData?.getData("text") || "";
                  if (pasted) {
                    e.preventDefault();
                    setCode(extractOtpDigits(pasted, codeLength));
                  }
                }}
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
