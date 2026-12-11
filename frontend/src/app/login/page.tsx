"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Envelope, GoogleLogo, Lock, WarningCircle } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { useAuth, clearAuthCache, getDefaultLandingRoute, type User } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { BlockedAccessCard } from "@/components/auth/BlockedAccessCard";

type AuthModeInfo = {
  auth_mode: "transition" | "google_otp_only";
  require_live_geolocation: boolean;
  google_oauth_configured: boolean;
};

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const rawRedirect = searchParams?.get("redirect") || "";
  const hasExplicitRedirect = Boolean(rawRedirect && rawRedirect.startsWith("/") && !rawRedirect.startsWith("//"));
  const redirectTarget = hasExplicitRedirect ? rawRedirect : "/hub";
  const urlError = searchParams?.get("error") || "";

  const { user, loading: authLoading } = useAuth();
  const [modeInfo, setModeInfo] = useState<AuthModeInfo>({
    auth_mode: "transition",
    require_live_geolocation: true,
    google_oauth_configured: true,
  });
  const [busy, setBusy] = useState(false);

  // Transition-mode password state
  const [showLegacy, setShowLegacy] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (user) {
      const target = hasExplicitRedirect ? redirectTarget : getDefaultLandingRoute(user);
      router.replace(target as never);
    }
  }, [user, router, redirectTarget, hasExplicitRedirect]);

  useEffect(() => {
    api<AuthModeInfo>("/auth/mode")
      .then((res) => setModeInfo(res))
      .catch(() => {
        // Fallback defaults above
      });
  }, []);

  function captureLiveLocation(): Promise<{
    lat: number;
    lng: number;
    accuracy_m: number;
    captured_at: string;
  }> {
    return new Promise((resolve, reject) => {
      if (typeof navigator === "undefined" || !("geolocation" in navigator)) {
        reject(new Error("Your browser does not support location services."));
        return;
      }
      const onSuccess = (pos: GeolocationPosition) => {
        resolve({
          lat: Number(pos.coords.latitude.toFixed(6)),
          lng: Number(pos.coords.longitude.toFixed(6)),
          accuracy_m: Number((pos.coords.accuracy || 0).toFixed(1)),
          captured_at: new Date().toISOString(),
        });
      };
      const onError = (err: GeolocationPositionError) => {
        if (err.code === err.PERMISSION_DENIED) {
          reject(
            new Error(
              "Location permission is required to continue. Allow Location for this site in your browser settings and try again.",
            ),
          );
        } else if (err.code === err.TIMEOUT) {
          reject(new Error("Location request timed out. Please try again."));
        } else {
          reject(new Error("Unable to confirm location. Please try again."));
        }
      };

      navigator.geolocation.getCurrentPosition(
        onSuccess,
        (err) => {
          if (err.code === err.PERMISSION_DENIED) {
            onError(err);
            return;
          }
          // Desktop browsers (Safari macOS, Firefox, Edge, Brave, Opera) often fail high-accuracy GPS; fall back to Wi-Fi/IP geolocation
          navigator.geolocation.getCurrentPosition(onSuccess, onError, {
            enableHighAccuracy: false,
            timeout: 10000,
            maximumAge: 60000,
          });
        },
        { enableHighAccuracy: true, timeout: 8000, maximumAge: 30000 },
      );
    });
  }

  async function startGoogleOAuth() {
    setError("");
    setBusy(true);
    try {
      let coords: { lat: number; lng: number; accuracy_m: number; captured_at: string } | null = null;
      if (modeInfo.require_live_geolocation) {
        coords = await captureLiveLocation();
      }
      const tz = typeof Intl !== "undefined" ? Intl.DateTimeFormat().resolvedOptions().timeZone : "";
      const screenSize =
        typeof window !== "undefined" && window.screen
          ? `${window.screen.width}x${window.screen.height}`
          : "";
      const res = await api<{ authorize_url: string }>("/auth/google/init", {
        method: "POST",
        body: JSON.stringify({
          redirect_to: redirectTarget,
          gps_lat: coords?.lat ?? null,
          gps_lng: coords?.lng ?? null,
          gps_accuracy_m: coords?.accuracy_m ?? null,
          gps_captured_at: coords?.captured_at ?? null,
          browser_timezone: tz || null,
          browser_screen: screenSize || null,
        }),
      });
      window.location.href = res.authorize_url;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not initialize sign-in.");
      setBusy(false);
    }
  }

  async function submitLegacy(event: React.FormEvent) {
    event.preventDefault();
    setLoading(true);
    setError("");
    try {
      const tz = typeof Intl !== "undefined" ? Intl.DateTimeFormat().resolvedOptions().timeZone : "";
      const screenSize =
        typeof window !== "undefined" && window.screen
          ? `${window.screen.width}x${window.screen.height}`
          : "";
      const loginRes = await api<{ user?: User; redirect_to?: string }>("/auth/login", {
        method: "POST",
        headers: {
          ...(tz ? { "X-Client-Tz": tz } : {}),
          ...(screenSize ? { "X-Client-Screen": screenSize } : {}),
        },
        body: JSON.stringify({ email, password }),
      });
      clearAuthCache();
      const rawTarget = hasExplicitRedirect
        ? redirectTarget
        : (loginRes?.redirect_to || getDefaultLandingRoute(loginRes?.user));
      const target =
        typeof rawTarget === "string" &&
        rawTarget.startsWith("/") &&
        !rawTarget.startsWith("//") &&
        !rawTarget.includes("://")
          ? rawTarget
          : "/hub";
      window.location.assign(target);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not sign in.");
    } finally {
      setLoading(false);
    }
  }

  if (authLoading || user) {
    return (
      <main className="grid min-h-screen place-items-center bg-[var(--rl-bg)] px-5">
        <p className="text-sm text-[var(--rl-text-muted)]">Checking session…</p>
      </main>
    );
  }

  return (
    <main className="flex min-h-screen flex-col items-center justify-between bg-[var(--rl-bg)] px-5 py-10">
      <div aria-hidden="true" />
      <div className="w-full max-w-[400px]">
        <div className="mb-6 text-center">
          <img
            src="/assets/brand/logo-black.png"
            alt="RiskLocker"
            className="mx-auto h-9 w-auto"
          />
          <h1 className="mt-5 text-[22px] font-bold tracking-tight text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
            Sign in
          </h1>
          <p className="mt-1 text-[13px] text-[var(--rl-text-muted)]">
            RiskLocker Staff Portal
          </p>
        </div>

        <div className="grid gap-4 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-6 shadow-card">
          {urlError ? <BlockedAccessCard errorCode={urlError} /> : null}

          <div className="grid gap-2">
            <Button
              type="button"
              size="md"
              loading={busy}
              disabled={!modeInfo.google_oauth_configured}
              onClick={startGoogleOAuth}
              className="w-full"
              icon={<GoogleLogo size={17} weight="bold" />}
            >
              {busy ? "Continuing…" : "Continue with Google"}
            </Button>
            {!modeInfo.google_oauth_configured ? (
              <p className="text-[12px] font-medium text-[var(--rl-red)]">
                Sign-in is not configured on this environment.
              </p>
            ) : null}
          </div>

          {error ? (
            <div className="flex items-start gap-2 rounded-[var(--rl-radius-sm)] bg-[var(--rl-red-light)] px-3 py-2.5 text-[12.5px] font-medium text-[var(--rl-red)]">
              <WarningCircle aria-hidden="true" size={16} weight="fill" className="mt-0.5 shrink-0" />
              <span>{error}</span>
            </div>
          ) : null}

          {modeInfo.auth_mode === "transition" ? (
            <div className="border-t border-[var(--rl-border)] pt-3">
              <button
                type="button"
                onClick={() => setShowLegacy((v) => !v)}
                className="flex w-full items-center justify-between text-[12px] font-medium text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
              >
                <span>Sign in with password</span>
                <span>{showLegacy ? "Hide" : "Open"}</span>
              </button>

              {showLegacy ? (
                <form onSubmit={submitLegacy} className="mt-3 grid gap-3.5">
                  <label className="grid gap-1">
                    <span className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Email</span>
                    <div className="relative">
                      <Envelope
                        aria-hidden="true"
                        size={15}
                        className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]"
                      />
                      <Input
                        type="email"
                        autoComplete="email"
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        required
                        className="pl-9"
                      />
                    </div>
                  </label>
                  <label className="grid gap-1">
                    <span className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Password</span>
                    <div className="relative">
                      <Lock
                        aria-hidden="true"
                        size={15}
                        className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]"
                      />
                      <Input
                        type="password"
                        autoComplete="current-password"
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        required
                        className="pl-9"
                      />
                    </div>
                  </label>
                  <Button type="submit" variant="secondary" loading={loading} size="md" className="w-full">
                    Sign in
                  </Button>
                </form>
              ) : null}
            </div>
          ) : null}
        </div>

        <p className="mt-4 text-center text-[12.5px] text-[var(--rl-text-muted)]">
          Looking for customer services?{" "}
          <Link href="/" className="font-medium text-[var(--rl-text-strong)] underline underline-offset-2">
            RiskLocker websites
          </Link>
        </p>
      </div>

      <footer className="mt-8 text-center text-[11px] leading-relaxed text-[var(--rl-text-muted)]">
        <p>&copy; 2026 RiskLocker Sdn Bhd · 202301041962 (1535879-U)</p>
      </footer>
    </main>
  );
}

export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <main className="grid min-h-screen place-items-center bg-[var(--rl-bg)] px-5">
          <p className="text-sm text-[var(--rl-text-muted)]">Loading…</p>
        </main>
      }
    >
      <LoginForm />
    </Suspense>
  );
}
