"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Envelope, GoogleLogo, Key, Lock, ShieldCheck } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { useAuth, clearAuthCache } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { BlockedAccessCard } from "@/components/auth/BlockedAccessCard";

type AuthModeInfo = {
  auth_mode: "transition" | "google_otp_only";
  require_live_geolocation: boolean;
  geofence_enabled: boolean;
  geofence_label?: string | null;
  google_oauth_configured: boolean;
};

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const rawRedirect = searchParams?.get("redirect") || "/upload/marketing-comparison";
  const redirectTarget =
    rawRedirect.startsWith("/") && !rawRedirect.startsWith("//")
      ? rawRedirect
      : "/upload/marketing-comparison";
  const urlError = searchParams?.get("error") || "";
  const urlReason = searchParams?.get("reason") || "";

  const { user, loading: authLoading } = useAuth();
  const [modeInfo, setModeInfo] = useState<AuthModeInfo>({
    auth_mode: "transition",
    require_live_geolocation: true,
    geofence_enabled: false,
    google_oauth_configured: true,
  });
  const [geoStage, setGeoStage] = useState<"idle" | "locating" | "redirecting">("idle");
  const googleBusy = geoStage !== "idle";

  // Transition-mode legacy password state
  const [showLegacy, setShowLegacy] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (user) router.replace(redirectTarget as never);
  }, [user, router, redirectTarget]);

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
        reject(new Error("Your browser does not support location services required for staff login."));
        return;
      }
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          resolve({
            lat: Number(pos.coords.latitude.toFixed(6)),
            lng: Number(pos.coords.longitude.toFixed(6)),
            accuracy_m: Number((pos.coords.accuracy || 0).toFixed(1)),
            captured_at: new Date().toISOString(),
          });
        },
        (err) => {
          if (err.code === err.PERMISSION_DENIED) {
            reject(
              new Error(
                "Location access was denied. Click the lock/site-settings icon in your browser address bar, allow Location for this site, and click Continue with Google again.",
              ),
            );
          } else if (err.code === err.TIMEOUT) {
            reject(new Error("Location request timed out. Please retry with Wi-Fi or GPS enabled."));
          } else {
            reject(new Error(err.message || "Unable to read live location. Please retry."));
          }
        },
        { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 },
      );
    });
  }

  async function startGoogleOAuth() {
    setError("");
    try {
      let coords: { lat: number; lng: number; accuracy_m: number; captured_at: string } | null = null;
      if (modeInfo.require_live_geolocation) {
        setGeoStage("locating");
        coords = await captureLiveLocation();
      }
      setGeoStage("redirecting");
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
      setError(err instanceof Error ? err.message : "Could not initialize Google sign-in.");
      setGeoStage("idle");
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
      await api("/auth/login", {
        method: "POST",
        headers: {
          ...(tz ? { "X-Client-Tz": tz } : {}),
          ...(screenSize ? { "X-Client-Screen": screenSize } : {}),
        },
        body: JSON.stringify({ email, password }),
      });
      clearAuthCache();
      router.replace(redirectTarget as never);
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
    <main className="flex min-h-screen flex-col items-center justify-between bg-[var(--rl-bg)] px-5 py-8">
      <div aria-hidden="true" />
      <div className="w-full max-w-[440px]">
        <div className="mb-6 text-center">
          <img
            src="/assets/brand/logo-black.png"
            alt="RiskLocker"
            className="mx-auto h-10 w-auto"
          />
          <h1 className="mt-4 text-[24px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
            RiskLocker Staff Login
          </h1>
          <p className="mt-1 text-[13.5px] text-[var(--rl-text-muted)]">
            Google Workspace verification + Outlook OTP security
          </p>
        </div>

        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-6 shadow-card grid gap-4">
          {urlError ? <BlockedAccessCard errorCode={urlError} reason={urlReason} /> : null}

          <div className="grid gap-2">
            <Button
              type="button"
              size="md"
              loading={googleBusy}
              disabled={!modeInfo.google_oauth_configured}
              onClick={startGoogleOAuth}
              className="w-full"
              icon={<GoogleLogo size={17} weight="bold" />}
            >
              {geoStage === "locating"
                ? "Requesting Location Access…"
                : geoStage === "redirecting"
                  ? "Redirecting to Google…"
                  : "Continue with Google"}
            </Button>
            {modeInfo.require_live_geolocation ? (
              <p className="text-[11.5px] leading-snug text-[var(--rl-text-muted)]">
                Your browser will ask to share your current location
                {modeInfo.geofence_label ? ` (${modeInfo.geofence_label})` : ""} before opening Google Sign-In.
              </p>
            ) : null}
            {!modeInfo.google_oauth_configured ? (
              <p className="text-[12px] text-[var(--rl-red)] font-medium">
                Google OAuth credentials are not configured on this environment.
              </p>
            ) : null}
          </div>

          {error ? (
            <div className="flex items-center gap-2 rounded-[var(--rl-radius-sm)] bg-[var(--rl-red-light)] px-3 py-2.5 text-[13px] font-semibold text-[var(--rl-red)]">
              <ShieldCheck aria-hidden="true" size={16} weight="fill" />
              <span>{error}</span>
            </div>
          ) : null}

          {modeInfo.auth_mode === "transition" ? (
            <div className="border-t border-[var(--rl-border)] pt-3">
              <button
                type="button"
                onClick={() => setShowLegacy((v) => !v)}
                className="flex w-full items-center justify-between text-[12px] font-semibold text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
              >
                <span className="flex items-center gap-1.5">
                  <Key size={14} weight="bold" />
                  Legacy Password Fallback (Transition Mode)
                </span>
                <span>{showLegacy ? "Hide" : "Open"}</span>
              </button>

              {showLegacy ? (
                <form onSubmit={submitLegacy} className="mt-3 grid gap-3.5">
                  <label className="grid gap-1">
                    <span className="text-[12.5px] font-semibold text-[var(--rl-text-strong)]">Staff Email</span>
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
                    Sign in with password
                  </Button>
                </form>
              ) : null}
            </div>
          ) : null}
        </div>

        <p className="mt-4 text-center text-[12.5px] text-[var(--rl-text-muted)]">
          Not RiskLocker staff?{" "}
          <Link href="/" className="font-semibold text-[var(--rl-text-strong)] underline underline-offset-2">
            Return to Public Portal Gate
          </Link>
        </p>
      </div>

      <footer className="mt-8 text-center text-[10.5px] leading-relaxed text-[var(--rl-text-muted)] opacity-75">
        <p>Copyright 2026 by Risklocker Sdn Bhd · 202301041962 (1535879-U)</p>
        <p>Authorized Internal Personnel Only · All Access Geo-Verified</p>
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
