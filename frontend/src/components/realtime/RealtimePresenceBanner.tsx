"use client";

import { useState } from "react";
import {
  ArrowsClockwise,
  ArrowsLeftRight,
  Crown,
  Eye,
  HandPalm,
  LockSimple,
  UsersThree,
  X,
} from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type {
  LockRequestItem,
  RealtimeEditor,
  RealtimeUpdateEvent,
} from "@/hooks/useRealtimeSync";

interface RealtimePresenceBannerProps {
  connected?: boolean;
  syncMode?: "live" | "polling" | "connecting";
  otherEditors: RealtimeEditor[];
  primaryEditor?: RealtimeEditor | null;
  isPrimaryEditor?: boolean;
  canEdit?: boolean;
  lockOwnerName?: string | null;
  pendingLockRequests?: LockRequestItem[];
  currentUserId?: string | null;
  isSuperAdmin?: boolean;
  pendingUpdate: RealtimeUpdateEvent | null;
  onRefreshNow?: () => void;
  onDismissPending?: () => void;
  onTransferControl?: (targetUserId: string) => Promise<void> | void;
  onRequestControl?: () => Promise<void> | void;
  onDismissLockRequest?: (requesterId: string) => Promise<void> | void;
  onForceTakeover?: () => Promise<void> | void;
  observerOnly?: boolean;
  className?: string;
}

function formatEnteredTime(iso?: string): string {
  if (!iso) return "";
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
  } catch {
    return "";
  }
}

function formatFocusLabel(field?: string | null): string | null {
  if (!field) return null;
  const parts = field.split(":");
  if (parts[0] === "entry") {
    return parts[2] ? `Quote → ${parts[2].replace(/_/g, " ")}` : "Quote Card";
  }
  if (parts[0] === "covernote") {
    return parts[2] ? `Policy → ${parts[2].replace(/_/g, " ")}` : "Policy Card";
  }
  if (parts[0] === "timeline") {
    return "Policy Timeline";
  }
  return field.replace(/_/g, " ");
}

export function RealtimePresenceBanner({
  otherEditors,
  primaryEditor,
  isPrimaryEditor = true,
  canEdit,
  lockOwnerName,
  pendingLockRequests = [],
  currentUserId,
  isSuperAdmin = false,
  pendingUpdate,
  onRefreshNow,
  onDismissPending,
  onTransferControl,
  onRequestControl,
  onDismissLockRequest,
  onForceTakeover,
  observerOnly = false,
  className = "",
}: RealtimePresenceBannerProps) {
  const [handoverOpen, setHandoverOpen] = useState(false);
  const [busyAction, setBusyAction] = useState<string | null>(null);

  const effectiveCanEdit = observerOnly ? false : (canEdit ?? isPrimaryEditor);

  // Calm solo UI: render nothing when nobody else is here and no update/request is pending
  if (!observerOnly && otherEditors.length === 0 && !pendingUpdate && pendingLockRequests.length === 0 && effectiveCanEdit) {
    return null;
  }

  const otherNames = otherEditors
    .slice(0, 3)
    .map((ed) => ed.user_name || ed.user_email)
    .join(", ");
  const extraCount = otherEditors.length > 3 ? ` +${otherEditors.length - 3}` : "";

  const primaryName =
    lockOwnerName || (primaryEditor ? primaryEditor.user_name || primaryEditor.user_email : "Teammate");
  const primaryEntered = formatEnteredTime(primaryEditor?.entered_at || primaryEditor?.updated_at);
  const focusLabel = formatFocusLabel(primaryEditor?.field);
  const alreadyRequested = Boolean(
    currentUserId && pendingLockRequests.some((r) => r.requester_id === currentUserId)
  );

  return (
    <div className={`flex flex-col gap-2 ${className}`}>
      <div className="flex flex-wrap items-center gap-2">
        {observerOnly ? (
          <div
            role="status"
            className="inline-flex flex-wrap items-center gap-2 rounded-[var(--rl-radius-sm)] border border-emerald-300 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-950"
          >
            <Eye size={14} weight="bold" className="text-emerald-700 shrink-0" />
            <span>
              Observing Live · View-Only
              {primaryEditor ? ` · Watching ${primaryName}` : ""}
            </span>
            {focusLabel && (
              <span className="rounded bg-white border border-emerald-200 px-1.5 py-0.5 text-[10px] font-bold text-emerald-900">
                Active on: {focusLabel}
              </span>
            )}
          </div>
        ) : !effectiveCanEdit ? (
          <div
            role="status"
            className="inline-flex flex-wrap items-center gap-2 rounded-[var(--rl-radius-sm)] border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-950"
          >
            <Eye size={14} weight="bold" className="text-amber-700 shrink-0" />
            <span>
              View-Only Mode · <strong>{primaryName}</strong> has edit control
              {primaryEntered ? ` (since ${primaryEntered})` : ""}
            </span>
            {focusLabel && (
              <span className="rounded bg-amber-100 border border-amber-300 px-1.5 py-0.5 text-[10px] font-bold text-amber-900">
                Active on: {focusLabel}
              </span>
            )}
            {onRequestControl && (
              <Button
                type="button"
                size="sm"
                variant="secondary"
                disabled={busyAction === "request" || alreadyRequested}
                onClick={async () => {
                  setBusyAction("request");
                  try {
                    await onRequestControl();
                  } finally {
                    setBusyAction(null);
                  }
                }}
                className="h-6 px-2 text-[11px] bg-white border-amber-300 text-amber-950 hover:bg-amber-100"
              >
                <HandPalm size={11} weight="bold" />
                <span>{alreadyRequested ? "Control Requested" : "Request Control"}</span>
              </Button>
            )}
            {isSuperAdmin && onForceTakeover && (
              <Button
                type="button"
                size="sm"
                variant="primary"
                disabled={busyAction === "takeover"}
                onClick={async () => {
                  setBusyAction("takeover");
                  try {
                    await onForceTakeover();
                  } finally {
                    setBusyAction(null);
                  }
                }}
                className="h-6 px-2 text-[11px] bg-[#1b1717] text-white hover:bg-black"
              >
                <LockSimple size={11} weight="bold" />
                <span>Take Over</span>
              </Button>
            )}
          </div>
        ) : otherEditors.length > 0 ? (
          <div className="relative flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-[var(--rl-radius-sm)] border border-emerald-300 bg-emerald-50 px-2.5 py-1 text-xs font-bold text-emerald-900">
              <Crown size={13} weight="fill" className="text-emerald-700" />
              <span>You Have Edit Control</span>
            </span>

            <Badge variant="default" className="gap-1.5 border border-[var(--rl-border)]">
              <UsersThree size={13} weight="bold" className="text-sky-600" />
              <span>
                {otherNames}
                {extraCount} {otherEditors.length === 1 ? "is" : "are"} viewing (read-only)
              </span>
            </Badge>

            {onTransferControl && (
              <div className="relative">
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={() => setHandoverOpen((v) => !v)}
                  className="h-7 px-2.5 text-[11px] font-semibold"
                >
                  <ArrowsLeftRight size={12} weight="bold" />
                  <span>Hand Over Control</span>
                </Button>
                {handoverOpen && (
                  <div className="absolute left-0 top-full mt-1 z-50 w-60 rounded-[var(--rl-radius)] border border-[#e5e5ea] bg-white shadow-xl p-2 space-y-1">
                    <div className="flex items-center justify-between px-1 pb-1 border-b border-[#e5e5ea]">
                      <span className="text-[11px] font-bold text-[#1b1717]">
                        Pass Control To
                      </span>
                      <button
                        type="button"
                        onClick={() => setHandoverOpen(false)}
                        className="p-0.5 text-[#6e6e73] hover:text-[#1b1717] cursor-pointer"
                      >
                        <X size={11} weight="bold" />
                      </button>
                    </div>
                    {otherEditors.map((ed) => (
                      <button
                        key={ed.user_id}
                        type="button"
                        disabled={busyAction === ed.user_id}
                        onClick={async () => {
                          setBusyAction(ed.user_id);
                          try {
                            await onTransferControl(ed.user_id);
                            setHandoverOpen(false);
                          } finally {
                            setBusyAction(null);
                          }
                        }}
                        className="w-full text-left flex items-center justify-between rounded-[var(--rl-radius-sm)] px-2 py-1.5 text-xs hover:bg-neutral-100 cursor-pointer"
                      >
                        <span className="font-semibold text-neutral-900 truncate">
                          {ed.user_name || ed.user_email}
                        </span>
                        <span className="text-[10px] font-bold text-emerald-700 shrink-0">
                          Assign →
                        </span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        ) : null}

        {pendingUpdate && (
          <div className="inline-flex items-center gap-2 rounded-[var(--rl-radius-sm)] border border-amber-300 bg-amber-50 px-2.5 py-1 text-xs font-semibold text-amber-900">
            <span>
              Updated by {pendingUpdate.actor_name || pendingUpdate.actor_email || "teammate"}
              {pendingUpdate.summary ? ` — ${pendingUpdate.summary}` : ""}
            </span>
            {onRefreshNow && (
              <Button size="sm" variant="primary" onClick={onRefreshNow} className="h-6 px-2 text-[11px]">
                <ArrowsClockwise size={12} weight="bold" />
                <span>Refresh now</span>
              </Button>
            )}
            {onDismissPending && (
              <button
                type="button"
                onClick={onDismissPending}
                className="rounded p-0.5 text-amber-700 hover:bg-amber-200/70 cursor-pointer"
                aria-label="Dismiss update banner"
              >
                <X size={12} weight="bold" />
              </button>
            )}
          </div>
        )}
      </div>

      {/* Incoming Control Requests for Current Lock Owner */}
      {effectiveCanEdit && pendingLockRequests.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          {pendingLockRequests.map((req) => (
            <div
              key={req.requester_id}
              className="inline-flex items-center gap-2 rounded-[var(--rl-radius-sm)] border border-sky-300 bg-sky-50 px-3 py-1.5 text-xs font-semibold text-sky-950"
            >
              <HandPalm size={13} weight="fill" className="text-sky-700 shrink-0" />
              <span>
                <strong>{req.requester_name || req.requester_email}</strong> is requesting edit control
              </span>
              {onTransferControl && (
                <Button
                  type="button"
                  size="sm"
                  variant="primary"
                  disabled={busyAction === req.requester_id}
                  onClick={async () => {
                    setBusyAction(req.requester_id);
                    try {
                      await onTransferControl(req.requester_id);
                    } finally {
                      setBusyAction(null);
                    }
                  }}
                  className="h-6 px-2 text-[11px] bg-sky-700 hover:bg-sky-800 text-white"
                >
                  Hand Over
                </Button>
              )}
              {onDismissLockRequest && (
                <button
                  type="button"
                  onClick={() => void onDismissLockRequest(req.requester_id)}
                  className="rounded p-0.5 text-sky-700 hover:bg-sky-200/70 cursor-pointer"
                  aria-label="Dismiss control request"
                >
                  <X size={12} weight="bold" />
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
