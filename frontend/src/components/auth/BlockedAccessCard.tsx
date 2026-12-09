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
        : "Unable to sign in";

  const body = isDenied
    ? "This account is not authorized to access this portal."
    : errorCode === "session_revoked"
      ? "Your session has ended. Please sign in again."
      : errorCode === "google_oauth_cancelled"
        ? "You can try signing in again below."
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
