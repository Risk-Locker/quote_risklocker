"use client";

import Link from "next/link";
import { ShieldWarning } from "@phosphor-icons/react";

export function BlockedAccessCard({
  errorCode,
  reason,
}: {
  errorCode: string;
  reason?: string;
}) {
  const isPermanentBlock =
    errorCode === "unauthorized_google_account" ||
    errorCode === "banned" ||
    errorCode === "google_sub_mismatch" ||
    errorCode === "access_banned";

  const title = isPermanentBlock
    ? "Unauthorized Access Blocked & Logged"
    : errorCode === "session_revoked"
      ? "Session Ended by Security Policy"
      : errorCode === "geofence_blocked"
        ? "Location Outside Permitted Office Geofence"
        : "Authentication Could Not Complete";

  return (
    <div
      role="alert"
      className="mb-4 rounded-[var(--rl-radius-sm)] border border-red-300 bg-[var(--rl-red-light)] p-3.5 text-[var(--rl-red)] grid gap-2"
    >
      <div className="flex items-center gap-2 text-[13px] font-bold">
        <ShieldWarning size={17} weight="fill" className="shrink-0" />
        <span>{title}</span>
      </div>
      <p className="text-[12.5px] leading-relaxed">
        {reason ||
          "Access to quote.risklocker.com is restricted strictly to registered RiskLocker staff. This incident has been recorded."}
      </p>
      {isPermanentBlock ? (
        <div className="flex flex-wrap items-center gap-3 pt-1 text-[12px] font-semibold underline-offset-2">
          <a href="https://risklocker.com" className="underline">
            Visit risklocker.com
          </a>
          <a href="https://track.risklocker.com" className="underline">
            Track Roadtax at track.risklocker.com
          </a>
          <Link href="/" className="underline">
            Return to Gate
          </Link>
        </div>
      ) : null}
    </div>
  );
}
