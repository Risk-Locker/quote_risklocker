"use client";

import { useState } from "react";
import { ArrowsClockwise, Play, Stop, Trash } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { INTAKE_BATCH_STATUS_LABELS, type IntakeBatchRecord } from "./types";

interface IntakeBatchProgressProps {
  batches: IntakeBatchRecord[];
  activeBatch: IntakeBatchRecord | null;
  busyAction: boolean;
  onSelectBatch: (batchId: string) => void;
  onStartBatch: () => void;
  onCancelBatch: () => void;
  onDeleteBatch: () => void;
  onRefresh: () => void;
}

export function IntakeBatchProgress({
  batches,
  activeBatch,
  busyAction,
  onSelectBatch,
  onStartBatch,
  onCancelBatch,
  onDeleteBatch,
  onRefresh,
}: IntakeBatchProgressProps) {
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);

  if (!activeBatch && batches.length === 0) return null;

  const badgeVariant =
    activeBatch?.status === "completed"
      ? "success"
      : activeBatch?.status === "needs_review"
        ? "warning"
        : activeBatch?.status === "cancelled"
          ? "danger"
          : "default";

  const pct =
    activeBatch && activeBatch.total_files > 0
      ? Math.min(
          100,
          Math.round(
            ((activeBatch.processed_count + activeBatch.duplicate_count) / activeBatch.total_files) * 100,
          ),
        )
      : 0;

  return (
    <div className="space-y-3">
      {batches.length > 0 && (
        <div className="flex items-center gap-1.5 overflow-x-auto pb-1 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
          <span className="text-[11px] font-bold uppercase tracking-wider text-[#64748b] mr-1 shrink-0">
            Recent Uploads
          </span>
          {batches.slice(0, 10).map((b) => {
            const active = activeBatch?.id === b.id;
            return (
              <button
                key={b.id}
                type="button"
                onClick={() => {
                  setConfirmDeleteOpen(false);
                  onSelectBatch(b.id);
                }}
                className={`inline-flex items-center gap-1.5 rounded-[4px] border px-2.5 py-1 text-[11.5px] font-semibold transition-colors cursor-pointer shrink-0 ${
                  active
                    ? "border-[#111318] bg-[#111318] text-white"
                    : "border-[#d8dae0] bg-white text-[#111318] hover:border-[#111318]"
                }`}
              >
                <span>{b.label}</span>
                <span
                  className={`rounded px-1.5 font-mono text-[10px] font-bold ${
                    active ? "bg-white/20 text-white" : "bg-[#f4f5f7] text-[#475569]"
                  }`}
                >
                  {b.total_files}
                </span>
              </button>
            );
          })}
        </div>
      )}

      {activeBatch && (
        <div className="rounded-[var(--rl-radius)] border border-[#d8dae0] bg-white p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-[15px] font-bold text-[#111318]">{activeBatch.label}</h2>
              <Badge variant={badgeVariant}>{INTAKE_BATCH_STATUS_LABELS[activeBatch.status]}</Badge>
              {activeBatch.archive_fast_mode && (
                <span className="rounded-[4px] border border-[#d8dae0] bg-[#f4f5f7] px-2 py-0.5 text-[10.5px] font-semibold text-[#475569]">
                  Fast Mode (Past Policies)
                </span>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                icon={<ArrowsClockwise size={13} weight="bold" />}
                onClick={onRefresh}
              >
                Refresh
              </Button>
              {(activeBatch.status === "staging" || activeBatch.status === "needs_review") && (
                <Button
                  type="button"
                  variant="primary"
                  size="sm"
                  disabled={busyAction}
                  icon={<Play size={13} weight="fill" />}
                  onClick={onStartBatch}
                >
                  {activeBatch.status === "staging" ? "Start Reading" : "Resume Queue"}
                </Button>
              )}
              {activeBatch.status === "processing" && (
                <Button
                  type="button"
                  variant="danger"
                  size="sm"
                  disabled={busyAction}
                  icon={<Stop size={13} weight="fill" />}
                  onClick={onCancelBatch}
                >
                  Stop Reading
                </Button>
              )}
              {!confirmDeleteOpen ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={busyAction}
                  icon={<Trash size={13} weight="bold" />}
                  onClick={() => setConfirmDeleteOpen(true)}
                >
                  Remove Upload
                </Button>
              ) : (
                <div className="inline-flex items-center gap-1.5 rounded-[4px] border border-[#ed1c24]/40 bg-[var(--rl-red-light)] px-2 py-1">
                  <span className="text-[11px] font-semibold text-[#ed1c24]">Remove this upload?</span>
                  <Button
                    type="button"
                    variant="danger"
                    size="sm"
                    disabled={busyAction}
                    onClick={() => {
                      setConfirmDeleteOpen(false);
                      onDeleteBatch();
                    }}
                  >
                    Confirm Remove
                  </Button>
                  <Button type="button" variant="secondary" size="sm" onClick={() => setConfirmDeleteOpen(false)}>
                    Cancel
                  </Button>
                </div>
              )}
            </div>
          </div>

          <div className="h-2 rounded-full bg-[#e2e4ea] overflow-hidden">
            <div className="h-full bg-[#111318] transition-all duration-300" style={{ width: `${pct}%` }} />
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2 text-center">
            {[
              { label: "Total Files", value: activeBatch.total_files, cls: "text-[#111318]" },
              {
                label: "Waiting to Confirm",
                value: activeBatch.needs_review_count,
                cls: activeBatch.needs_review_count > 0 ? "text-amber-700" : "text-[#64748b]",
              },
              { label: "Added to Ledger", value: activeBatch.active_routed_count, cls: "text-emerald-700" },
              { label: "Added to Archive", value: activeBatch.archive_routed_count, cls: "text-[#111318]" },
              { label: "Duplicates Skipped", value: activeBatch.duplicate_count, cls: "text-[#64748b]" },
              {
                label: "Not Non-Motor",
                value: activeBatch.rejected_count,
                cls: activeBatch.rejected_count > 0 ? "text-[#ed1c24]" : "text-[#64748b]",
              },
            ].map((stat) => (
              <div key={stat.label} className="rounded-[var(--rl-radius-sm)] border border-[#e2e4ea] bg-[#f8f9fb] px-2.5 py-2">
                <div className={`font-mono text-[18px] font-bold tabular-nums ${stat.cls}`}>{stat.value}</div>
                <div className="text-[10.5px] font-semibold text-[#64748b]">{stat.label}</div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
