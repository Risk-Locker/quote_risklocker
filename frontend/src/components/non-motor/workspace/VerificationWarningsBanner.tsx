"use client";

import Link from "next/link";
import type { Route } from "next";
import { useState } from "react";
import { ArrowSquareOut, CaretDown, CaretUp, Check, Trash, Warning, X } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import type { NonMotorVerificationWarning } from "../types";

type ResolveAction = "dismiss" | "keep_separate_ref" | "resolve";

type VerificationWarningsBannerProps = {
  warnings: NonMotorVerificationWarning[];
  onResolve?: (warningId: string, action: ResolveAction, overridePolicyNo?: string) => void | Promise<void>;
  onDeleteSession?: () => void | Promise<void>;
  onSaveDiscoveredClass?: (className?: string) => void | Promise<boolean>;
};

function WarningBannerCard({
  warning,
  onResolve,
  onDeleteSession,
  onSaveDiscoveredClass,
}: {
  warning: NonMotorVerificationWarning;
  onResolve?: (warningId: string, action: ResolveAction, overridePolicyNo?: string) => void | Promise<void>;
  onDeleteSession?: () => void | Promise<void>;
  onSaveDiscoveredClass?: (className?: string) => void | Promise<boolean>;
}) {
  const [editing, setEditing] = useState(false);
  const [refDraft, setRefDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);

  const isCrit = warning.severity === "critical";
  const isDup = warning.warning_type === "duplicate_policy_no";
  const isUnregClass = warning.warning_type === "unregistered_insurance_class";

  async function trigger(action: ResolveAction, overridePolicyNo?: string) {
    if (!onResolve) return;
    setBusy(true);
    try {
      await onResolve(warning.id, action, overridePolicyNo);
      setEditing(false);
      setRefDraft("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      role="alert"
      className={`rounded-[var(--rl-radius-sm)] border bg-white px-3 py-2 flex flex-wrap items-start justify-between gap-2.5 ${
        isCrit
          ? "border-[var(--rl-red)]/55 text-[var(--rl-text-strong)]"
          : "border-[var(--rl-border)] text-[var(--rl-text-strong)]"
      }`}
    >
      <div className="flex items-start gap-2 min-w-0 flex-1">
        <Warning
          size={15}
          weight="fill"
          className={isCrit ? "text-[var(--rl-red)] shrink-0 mt-0.5" : "text-amber-600 shrink-0 mt-0.5"}
        />
        <div className="min-w-0 space-y-0.5">
          <div className="text-[12px] font-bold leading-snug">{warning.title}</div>
          {warning.detail && (
            <p className="text-[11px] text-[var(--rl-text-muted)] leading-snug break-words">{warning.detail}</p>
          )}
          {editing && (
            <div className="pt-1.5 flex flex-wrap items-center gap-2">
              <Input
                value={refDraft}
                onChange={(e) => setRefDraft(e.target.value)}
                placeholder="Enter separate Policy / Endorsement ref (e.g. JKW000237/26-01-LOC2)"
                className="h-7 w-72 text-[11.5px] bg-white"
              />
              <Button
                size="sm"
                variant="primary"
                loading={busy}
                disabled={!refDraft.trim()}
                icon={<Check size={12} weight="bold" />}
                onClick={() => trigger("keep_separate_ref", refDraft.trim())}
              >
                Save Separate Ref
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
                Cancel
              </Button>
            </div>
          )}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-1.5 shrink-0">
        {isUnregClass && onSaveDiscoveredClass && (
          <Button
            size="sm"
            variant="primary"
            loading={busy}
            onClick={async () => {
              setBusy(true);
              try {
                await onSaveDiscoveredClass(String(warning.payload?.unregistered_class_name || ""));
              } finally {
                setBusy(false);
              }
            }}
          >
            Save as Studio Class
          </Button>
        )}
        {isDup && warning.conflicting_session_id && (
          <Link
            href={`/non-motor/sessions/${warning.conflicting_session_id}` as Route}
            className="inline-flex h-7 items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-black)] bg-[var(--rl-black)] px-2.5 text-[11px] font-semibold text-white hover:opacity-90"
          >
            <ArrowSquareOut size={12} weight="bold" />
            Open Original Deal
          </Link>
        )}
        {isDup && onDeleteSession && (
          <Button
            size="sm"
            variant="danger"
            disabled={busy}
            icon={<Trash size={12} weight="bold" />}
            onClick={() => setConfirmDeleteOpen(true)}
          >
            Delete Duplicate
          </Button>
        )}
        {isDup && onResolve && !editing && (
          <Button
            size="sm"
            variant="secondary"
            disabled={busy}
            onClick={() => {
              setEditing(true);
              setRefDraft(String(warning.payload?.policy_no || "") + "-ALT");
            }}
          >
            Keep Separate Ref
          </Button>
        )}
        {onResolve && (
          <button
            type="button"
            disabled={busy}
            onClick={() => trigger("dismiss")}
            title="Dismiss warning"
            className="inline-flex h-7 items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-[11px] font-semibold text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer disabled:opacity-50"
          >
            <X size={12} weight="bold" />
            Dismiss
          </button>
        )}
      </div>
      <ConfirmDialog
        open={confirmDeleteOpen}
        onOpenChange={setConfirmDeleteOpen}
        title="Delete Duplicate Deal?"
        message="This moves the current duplicate deal to Non-Motor Trash so you can keep only the original deal."
        confirmLabel="Delete Duplicate"
        loading={busy}
        onConfirm={async () => {
          setConfirmDeleteOpen(false);
          await onDeleteSession?.();
        }}
      />
    </div>
  );
}

export function VerificationWarningsBanner({ warnings, onResolve, onDeleteSession, onSaveDiscoveredClass }: VerificationWarningsBannerProps) {
  const [expanded, setExpanded] = useState(false);
  const [dismissingAll, setDismissingAll] = useState(false);

  if (!warnings || warnings.length === 0) return null;

  const criticalCount = warnings.filter((w) => w.severity === "critical").length;
  const hasCritical = criticalCount > 0;
  const leadTitle = warnings[0]?.title || "Policy notice";
  const summaryLabel =
    warnings.length === 1
      ? leadTitle
      : `${warnings.length} Policy Notices · ${leadTitle} + ${warnings.length - 1} more`;

  async function handleDismissAll() {
    if (!onResolve || dismissingAll) return;
    setDismissingAll(true);
    try {
      for (const w of warnings) {
        await onResolve(w.id, "dismiss");
      }
      setExpanded(false);
    } finally {
      setDismissingAll(false);
    }
  }

  return (
    <div className="min-w-0">
      <div
        data-testid="nm-warnings-strip"
        className={`flex items-center justify-between gap-2 rounded-[var(--rl-radius-sm)] border px-2.5 py-1.5 min-h-[34px] ${
          hasCritical
            ? "border-[var(--rl-red)]/45 bg-[var(--rl-red-light)]/50 text-[var(--rl-text-strong)]"
            : "border-amber-300/80 bg-amber-50/70 text-[var(--rl-text-strong)]"
        }`}
      >
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          aria-expanded={expanded}
          className="flex items-center gap-2 min-w-0 flex-1 text-left cursor-pointer"
        >
          <Warning
            size={14}
            weight="fill"
            className={hasCritical ? "text-[var(--rl-red)] shrink-0" : "text-amber-600 shrink-0"}
          />
          <span className="truncate text-[11.5px] font-semibold" title={summaryLabel}>
            {summaryLabel}
          </span>
          {hasCritical && warnings.length > 1 && (
            <span className="hidden sm:inline-flex shrink-0 items-center rounded-[3px] bg-[var(--rl-red)] px-1.5 py-0.5 text-[10px] font-bold text-white leading-none">
              {criticalCount} critical
            </span>
          )}
        </button>
        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            aria-expanded={expanded}
            className="inline-flex h-6 items-center gap-1 rounded-[4px] border border-[var(--rl-border)] bg-white px-2 text-[10.5px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer whitespace-nowrap"
          >
            {expanded ? (
              <>
                <CaretUp size={11} weight="bold" />
                Hide details
              </>
            ) : (
              <>
                <CaretDown size={11} weight="bold" />
                Show details
              </>
            )}
          </button>
          {onResolve && (
            <button
              type="button"
              disabled={dismissingAll}
              onClick={() => void handleDismissAll()}
              data-testid="nm-warnings-dismiss-all"
              className="inline-flex h-6 items-center gap-1 rounded-[4px] border border-[var(--rl-border)] bg-white px-2 text-[10.5px] font-semibold text-[var(--rl-text-muted)] hover:border-[var(--rl-black)] hover:text-[var(--rl-text-strong)] cursor-pointer disabled:opacity-50 whitespace-nowrap"
            >
              <X size={11} weight="bold" />
              {dismissingAll ? "Dismissing…" : warnings.length > 1 ? "Dismiss all" : "Dismiss"}
            </button>
          )}
        </div>
      </div>

      {expanded && (
        <div
          data-testid="nm-warnings-expanded"
          className="mt-1.5 max-h-[28dvh] overflow-y-auto overscroll-contain space-y-1.5 pr-0.5"
        >
          {warnings.map((w) => (
            <WarningBannerCard
              key={w.id}
              warning={w}
              onResolve={onResolve}
              onDeleteSession={onDeleteSession}
              onSaveDiscoveredClass={onSaveDiscoveredClass}
            />
          ))}
        </div>
      )}
    </div>
  );
}
