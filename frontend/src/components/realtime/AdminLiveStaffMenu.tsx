"use client";

import React, { useEffect, useRef, useState } from "react";
import { Broadcast, Clock, Eye, X } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { useAdminFollow } from "./AdminFollowProvider";

function formatShortElapsed(iso?: string | null): string | null {
  if (!iso) return null;
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return null;
  const sec = Math.max(0, Math.floor((Date.now() - ts) / 1000));
  if (sec < 60) return `${sec}s`;
  const m = Math.floor(sec / 60);
  if (m < 60) return `${m}m`;
  return `${Math.floor(m / 60)}h ${m % 60}m`;
}

export function AdminLiveStaffMenu() {
  const {
    isObserverRole,
    liveStaff,
    followedUserId,
    isFollowing,
    followUser,
    stopFollowing,
  } = useAdminFollow();
  const [open, setOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (ev: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(ev.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  if (!isObserverRole) return null;

  const followedItem = liveStaff.find((s) => s.user_id === followedUserId) || null;

  return (
    <div ref={menuRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className={`inline-flex items-center gap-1.5 rounded-[var(--rl-radius-sm)] border px-2.5 py-1 text-[11px] font-semibold transition-colors cursor-pointer ${
          isFollowing
            ? "border-emerald-300 bg-emerald-50 text-emerald-900"
            : "border-[var(--rl-border)] bg-[var(--rl-surface)] text-[var(--rl-text-strong)] hover:bg-black/5"
        }`}
        title="Follow live staff sessions (view-only spectator mode)"
      >
        <span
          className={`size-2 rounded-full shrink-0 ${
            liveStaff.length > 0 ? "bg-emerald-500 animate-pulse" : "bg-neutral-300"
          }`}
        />
        <Broadcast size={13} weight="bold" />
        <span className="hidden md:inline">
          {isFollowing && followedItem
            ? `Following: ${followedItem.user_name}`
            : `Live Staff (${liveStaff.length})`}
        </span>
        <span className="md:hidden">{liveStaff.length}</span>
      </button>

      {open && (
        <div className="absolute right-0 top-full mt-1.5 z-50 w-80 max-w-[calc(100vw-2rem)] rounded-[var(--rl-radius-md)] border border-[var(--rl-border-strong)] bg-[var(--rl-surface)] shadow-xl p-2.5 space-y-2">
          <div className="flex items-center justify-between pb-1.5 border-b border-[var(--rl-border)]">
            <div className="flex items-center gap-1.5">
              <Eye size={14} weight="bold" className="text-[var(--rl-text-strong)]" />
              <span className="text-xs font-bold text-[var(--rl-text-strong)]">
                Live Staff Activity · View Only
              </span>
            </div>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="p-0.5 text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer"
              aria-label="Close live staff menu"
            >
              <X size={13} weight="bold" />
            </button>
          </div>

          {liveStaff.length === 0 ? (
            <div className="py-4 px-2 text-center text-xs text-[var(--rl-text-muted)]">
              No other staff members active right now.
            </div>
          ) : (
            <div className="max-h-72 overflow-y-auto space-y-1.5">
              {liveStaff.map((staff) => {
                const isThisFollowed = followedUserId === staff.user_id;
                const stepAge = formatShortElapsed(staff.step_started_at);
                const flowAge = formatShortElapsed(staff.flow_started_at);
                return (
                  <div
                    key={staff.user_id}
                    className={`rounded-[var(--rl-radius-sm)] border p-2 flex items-center justify-between gap-2 ${
                      isThisFollowed
                        ? "border-emerald-300 bg-emerald-50/70"
                        : "border-[var(--rl-border)] bg-[var(--rl-surface-muted)]/60"
                    }`}
                  >
                    <div className="min-w-0 flex-1 space-y-0.5">
                      <div className="flex items-center gap-1.5">
                        <span className="text-xs font-bold text-[var(--rl-text-strong)] truncate">
                          {staff.user_name}
                        </span>
                        <span className="rounded-[var(--rl-radius-sm)] bg-white border border-[var(--rl-border)] px-1 py-0 text-[9px] font-semibold uppercase text-[var(--rl-text-muted)]">
                          {staff.user_role}
                        </span>
                        <span
                          className={`rounded-[var(--rl-radius-sm)] px-1.5 py-0 text-[9px] font-bold uppercase tracking-wide ${
                            staff.portal === "non_motor"
                              ? "bg-[var(--rl-red)] text-white"
                              : staff.portal === "platform"
                                ? "bg-black/10 text-[var(--rl-text-strong)]"
                                : "bg-[var(--rl-black)] text-white"
                          }`}
                        >
                          {staff.portal === "non_motor"
                            ? "Non-Motor"
                            : staff.portal === "platform"
                              ? "Platform"
                              : "Motor"}
                        </span>
                      </div>
                      <div className="text-[11px] font-medium text-[var(--rl-text)] truncate">
                        {staff.page_label}
                        {staff.vehicle_no ? ` · ${staff.vehicle_no}` : ""}
                      </div>
                      {(stepAge || flowAge) && (
                        <div className="flex items-center gap-2 text-[10px] font-mono text-[var(--rl-text-muted)]">
                          {stepAge && (
                            <span className="inline-flex items-center gap-0.5">
                              <Clock size={10} /> {stepAge} on screen
                            </span>
                          )}
                          {flowAge && (
                            <span className="text-emerald-700 font-semibold">
                              · {flowAge} flow
                            </span>
                          )}
                        </div>
                      )}
                    </div>
                    {isThisFollowed ? (
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        className="h-7 px-2 text-[11px] shrink-0"
                        onClick={() => {
                          stopFollowing();
                          setOpen(false);
                        }}
                      >
                        Stop
                      </Button>
                    ) : (
                      <Button
                        type="button"
                        size="sm"
                        variant="primary"
                        className="h-7 px-2.5 text-[11px] shrink-0"
                        onClick={() => {
                          followUser(staff.user_id);
                          setOpen(false);
                        }}
                      >
                        Follow
                      </Button>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
