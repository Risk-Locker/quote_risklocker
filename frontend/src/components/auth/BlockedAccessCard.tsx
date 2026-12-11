"use client";

import { WarningCircle } from "@phosphor-icons/react";

export function BlockedAccessCard({ errorCode }: { errorCode: string }) {
  const isDenied =
    errorCode === "unauthorized_google_account" ||
    errorCode === "banned" ||
    errorCode === "google_sub_mismatch" ||
    errorCode === "access_banned" ||
    errorCode === "geofence_blocked";

  const title = isDenied
    ? "Unable to sign in"
    : errorCode === "session_revoked"
      ? "Session ended"
      : errorCode === "google_oauth_cancelled"
        ? "Sign-in cancelled"
        : errorCode === "oauth_cookie_missing"
          ? "Browser cookie required"
          : errorCode === "oauth_state_expired"
            ? "Sign-in session expired"
            : errorCode === "otp_delivery_failed"
              ? "Verification email delayed"
              : "Unable to sign in";

  const body = isDenied
    ? "This account is not authorized to access this portal."
    : errorCode === "session_revoked"
      ? "Your session has ended. Please sign in again."
      : errorCode === "google_oauth_cancelled"
        ? "You can try signing in again below."
        : errorCode === "oauth_cookie_missing"
          ? "Your browser blocked or cleared the sign-in transaction cookie during the Google redirect. Enable cookies for this site and complete sign-in in this same browser window."
          : errorCode === "oauth_state_expired"
            ? "Your Google sign-in session expired or was already used. Click Continue with Google to start a fresh sign-in."
            : errorCode === "otp_delivery_failed"
              ? "We could not send your verification code email right now. Please wait a moment and try again."
              : errorCode === "otp_email_unconfigured"
                ? "Your account does not have an OTP email configured yet. Contact an administrator."
                : "Sign-in could not be completed. Please try again.";

  return (
    <div
      role="alert"
      className="grid gap-1.5 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-red-light)] p-3.5 text-[var(--rl-red)]"
    >
      <div className="flex items-center gap-2 text-[13px] font-semibold">
        <WarningCircle size={16} weight="fill" className="shrink-0" />
        <span>{title}</span>
      </div>
      <p className="text-[12.5px] leading-relaxed text-[var(--rl-text)]">{body}</p>
      {isDenied ? (
        <div className="flex flex-wrap items-center gap-4 pt-1 text-[12px] font-medium text-[var(--rl-text-strong)] underline underline-offset-2">
          <a href="https://risklocker.com" rel="noopener noreferrer">
            risklocker.com
          </a>
          <a href="https://track.risklocker.com" rel="noopener noreferrer">
            track.risklocker.com
          </a>
        </div>
      ) : null}
    </div>
  );
}
