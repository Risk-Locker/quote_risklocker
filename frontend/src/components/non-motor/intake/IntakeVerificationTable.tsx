"use client";

import Link from "next/link";
import type { Route } from "next";
import { useEffect, useMemo, useState } from "react";
import {
  Archive,
  ArrowRight,
  Check,
  FilePdf,
  PencilSimple,
  Plus,
  Trash,
  WarningCircle,
} from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  INTAKE_ROLE_LABELS,
  INTAKE_SLOT_LABELS,
  INTAKE_STATUS_LABELS,
  type IntakeItemRecord,
} from "./types";

type ItemFilter = "needs_verification" | "all" | "auto_routed" | "duplicate_skipped" | "rejected_non_scope";

interface IntakeVerificationTableProps {
  items: IntakeItemRecord[];
  resolvingItemId: string | null;
  confirmingAll: boolean;
  onResolveItem: (
    itemId: string,
    action: "confirm_link" | "create_new" | "file_in_archive" | "switch_slot" | "skip",
    targetSlot?: string,
  ) => Promise<void>;
  onConfirmAll: (itemIds?: string[], triggerExtract?: boolean) => Promise<void>;
  onPreviewPdf: (item: IntakeItemRecord) => void;
  onEditItem: (item: IntakeItemRecord) => void;
  onDeleteItem: (itemId: string) => Promise<void>;
}

const FILTERS: Array<{ key: ItemFilter; label: string }> = [
  { key: "needs_verification", label: "Waiting to Confirm" },
  { key: "all", label: "All Files" },
  { key: "auto_routed", label: "Confirmed in Ledger" },
  { key: "duplicate_skipped", label: "Duplicates Skipped" },
  { key: "rejected_non_scope", label: "Not Non-Motor" },
];

export function IntakeVerificationTable({
  items,
  resolvingItemId,
  confirmingAll,
  onResolveItem,
  onConfirmAll,
  onPreviewPdf,
  onEditItem,
  onDeleteItem,
}: IntakeVerificationTableProps) {
  const [filter, setFilter] = useState<ItemFilter>(() =>
    items.some((i) => i.item_status === "needs_verification") ? "needs_verification" : "all",
  );
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());

  const pendingItems = useMemo(
    () => items.filter((i) => i.item_status === "needs_verification"),
    [items],
  );
  const [extractOnConfirm, setExtractOnConfirm] = useState<boolean>(() => pendingItems.length <= 5);

  useEffect(() => {
    setExtractOnConfirm(pendingItems.length <= 5);
  }, [pendingItems.length]);

  useEffect(() => {
    const valid = new Set(pendingItems.map((i) => i.id));
    setSelectedIds((prev) => {
      const next = new Set(Array.from(prev).filter((id) => valid.has(id)));
      return next.size === prev.size ? prev : next;
    });
  }, [pendingItems]);

  const counts = useMemo(
    () => ({
      needs_verification: pendingItems.length,
      all: items.length,
      auto_routed: items.filter((i) => i.item_status === "auto_routed").length,
      duplicate_skipped: items.filter((i) => i.item_status === "duplicate_skipped").length,
      rejected_non_scope: items.filter((i) => i.item_status === "rejected_non_scope").length,
    }),
    [items, pendingItems.length],
  );

  const visible = useMemo(() => {
    if (filter === "all") return items;
    return items.filter((i) => i.item_status === filter);
  }, [items, filter]);

  const visiblePendingIds = useMemo(
    () => visible.filter((i) => i.item_status === "needs_verification").map((i) => i.id),
    [visible],
  );
  const allVisiblePendingSelected =
    visiblePendingIds.length > 0 && visiblePendingIds.every((id) => selectedIds.has(id));

  function toggleOne(id: string) {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function toggleAllVisible() {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (allVisiblePendingSelected) {
        for (const id of visiblePendingIds) next.delete(id);
      } else {
        for (const id of visiblePendingIds) next.add(id);
      }
      return next;
    });
  }

  return (
    <div className="rounded-[var(--rl-radius)] border border-[#d8dae0] bg-white overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#d8dae0] bg-[#f8f9fb] px-3">
        <div className="flex items-center gap-1 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
          {FILTERS.map((f) => {
            const active = filter === f.key;
            return (
              <button
                key={f.key}
                type="button"
                onClick={() => setFilter(f.key)}
                className={`inline-flex items-center gap-1.5 border-b-2 px-3 py-2.5 text-[12px] whitespace-nowrap cursor-pointer ${
                  active
                    ? "border-[#111318] font-bold text-[#111318]"
                    : "border-transparent font-medium text-[#64748b] hover:text-[#111318]"
                }`}
              >
                <span>{f.label}</span>
                <span className="rounded-[4px] border border-[#d8dae0] bg-white px-1.5 font-mono text-[10px] tabular-nums text-[#475569]">
                  {counts[f.key]}
                </span>
              </button>
            );
          })}
        </div>

        {pendingItems.length > 0 && (
          <div className="flex flex-wrap items-center gap-2.5 py-1.5">
            <label className="inline-flex items-center gap-1.5 text-[11.5px] font-medium text-[#475569] cursor-pointer whitespace-nowrap">
              <input
                type="checkbox"
                checked={extractOnConfirm}
                onChange={(e) => setExtractOnConfirm(e.target.checked)}
                className="h-3.5 w-3.5 accent-[#111318] cursor-pointer"
              />
              Start AI reading after confirming
            </label>
            {selectedIds.size > 0 && (
              <Button
                type="button"
                size="sm"
                variant="secondary"
                loading={confirmingAll}
                icon={<Check size={12} weight="bold" />}
                onClick={() => void onConfirmAll(Array.from(selectedIds), extractOnConfirm)}
              >
                Confirm Selected ({selectedIds.size})
              </Button>
            )}
            <Button
              type="button"
              size="sm"
              variant="primary"
              loading={confirmingAll}
              icon={<Check size={12} weight="bold" />}
              onClick={() => void onConfirmAll(undefined, extractOnConfirm)}
            >
              {extractOnConfirm
                ? `Confirm All & Read (${pendingItems.length})`
                : `Confirm All Ready → Ledger (${pendingItems.length})`}
            </Button>
          </div>
        )}
      </div>

      {visible.length === 0 ? (
        <div className="p-8 text-center text-[13px] text-[#64748b]">
          {filter === "needs_verification"
            ? "Everything in this upload is confirmed — nothing left waiting!"
            : "No files in this view yet."}
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-[12px]">
            <thead>
              <tr className="border-b border-[#d8dae0] bg-[#f2f3f6] text-[10.5px] font-bold uppercase tracking-wider text-[#475569]">
                <th className="py-2.5 px-3 w-8 border-r border-[#e2e4ea]">
                  {visiblePendingIds.length > 0 && (
                    <input
                      type="checkbox"
                      aria-label="Select all waiting files"
                      checked={allVisiblePendingSelected}
                      onChange={toggleAllVisible}
                      className="h-3.5 w-3.5 accent-[#111318] cursor-pointer"
                    />
                  )}
                </th>
                <th className="py-2.5 px-3 border-r border-[#e2e4ea]">File</th>
                <th className="py-2.5 px-3 border-r border-[#e2e4ea]">Proposed Ledger Entry</th>
                <th className="py-2.5 px-3 border-r border-[#e2e4ea]">Tenure &amp; Destination</th>
                <th className="py-2.5 px-3 border-r border-[#e2e4ea]">Status &amp; Notes</th>
                <th className="py-2.5 px-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#e2e4ea]">
              {visible.map((item) => {
                const busy = resolvingItemId === item.id;
                const canConfirm = item.item_status === "needs_verification";
                const canEdit = canConfirm || item.item_status === "queued" || item.item_status === "failed";
                const isPast = item.detected_doc_role === "past_policy";
                const hasTenure = Boolean(item.detected_period_from && item.detected_period_to);
                const statusVar =
                  item.item_status === "auto_routed"
                    ? "success"
                    : item.item_status === "needs_verification"
                      ? item.match_confidence === "high"
                        ? "success"
                        : "warning"
                      : item.item_status === "rejected_non_scope" || item.item_status === "failed"
                        ? "danger"
                        : "default";

                return (
                  <tr key={item.id} className="align-top hover:bg-[#f8f9fb]">
                    <td className="py-3 px-3 border-r border-[#e5e7eb]">
                      {canConfirm && (
                        <input
                          type="checkbox"
                          aria-label={`Select ${item.original_filename}`}
                          checked={selectedIds.has(item.id)}
                          onChange={() => toggleOne(item.id)}
                          className="mt-0.5 h-3.5 w-3.5 accent-[#111318] cursor-pointer"
                        />
                      )}
                    </td>

                    <td className="py-3 px-3 border-r border-[#e5e7eb] min-w-[200px] space-y-1.5">
                      <div className="font-semibold text-[#111318] break-words">{item.original_filename}</div>
                      <div className="flex flex-wrap items-center gap-1.5 text-[10.5px] text-[#64748b] font-mono">
                        <span>
                          {item.page_count > 0 ? `${item.page_count}p` : "—"} ·{" "}
                          {Math.max(1, Math.round(item.file_size_bytes / 1024))} KB
                        </span>
                        {item.has_pdf && (
                          <button
                            type="button"
                            onClick={() => onPreviewPdf(item)}
                            className="inline-flex items-center gap-1 rounded-[4px] border border-[#d8dae0] bg-white px-1.5 py-0.5 font-sans text-[10.5px] font-semibold text-[#111318] hover:border-[#111318] cursor-pointer"
                          >
                            <FilePdf size={11} weight="bold" className="text-[#ed1c24]" />
                            View PDF
                          </button>
                        )}
                      </div>
                    </td>

                    <td className="py-3 px-3 border-r border-[#e5e7eb] space-y-0.5 min-w-[190px]">
                      <div className="font-semibold text-[#111318]">{item.detected_insured_name || "—"}</div>
                      <div className="font-mono text-[11px] text-[#475569]">
                        {[item.detected_policy_no, item.detected_insurer_name].filter(Boolean).join(" · ") || "—"}
                      </div>
                      {item.detected_class_slug && (
                        <span className="inline-block rounded-[4px] border border-[#e2e4ea] bg-[#f4f5f7] px-1.5 py-0.2 text-[10px] font-semibold uppercase tracking-wide text-[#475569]">
                          {item.detected_class_slug.replace(/_/g, " ")}
                        </span>
                      )}
                    </td>

                    <td className="py-3 px-3 border-r border-[#e5e7eb] space-y-1 min-w-[185px]">
                      {hasTenure ? (
                        <div className="flex flex-wrap items-center gap-1.5 font-mono text-[11px] text-[#111318]">
                          <span>{item.detected_period_from} → {item.detected_period_to}</span>
                          {item.tenure_label && (
                            <span className="rounded-[4px] bg-[#eef2ff] px-1.5 py-0.2 font-sans text-[10px] font-semibold text-[#3730a3]">
                              {item.tenure_label}
                            </span>
                          )}
                        </div>
                      ) : item.item_status === "needs_verification" ? (
                        <div className="inline-flex items-center gap-1 text-[11px] font-semibold text-amber-700">
                          <WarningCircle size={12} weight="fill" />
                          <span>Tenure dates missing — click Edit</span>
                        </div>
                      ) : (
                        <span className="text-[11px] text-[#94a3b8]">—</span>
                      )}
                      <div className="flex flex-wrap items-center gap-1 text-[10.5px]">
                        <span className="font-semibold text-[#475569]">
                          {INTAKE_ROLE_LABELS[item.detected_doc_role] || "Unknown"}
                        </span>
                        {!isPast && item.target_slot && (
                          <span className="rounded-[4px] border border-[#d8dae0] bg-white px-1.5 py-0.2 font-mono text-[10px] text-[#111318]">
                            {INTAKE_SLOT_LABELS[item.target_slot] || item.target_slot}
                          </span>
                        )}
                      </div>
                    </td>

                    <td className="py-3 px-3 border-r border-[#e5e7eb] max-w-[260px] space-y-1">
                      <Badge variant={statusVar} className="whitespace-nowrap">
                        {item.item_status === "needs_verification" && item.match_confidence !== "high"
                          ? "Needs Your Check"
                          : INTAKE_STATUS_LABELS[item.item_status]}
                      </Badge>
                      <div className="text-[#475569] leading-snug">{item.match_reason || "—"}</div>
                      {item.error_message && (
                        <div className="text-[11px] font-semibold text-[#ed1c24]">{item.error_message}</div>
                      )}
                    </td>

                    <td className="py-3 px-3 text-right">
                      <div className="inline-flex flex-wrap justify-end items-center gap-1.5">
                        {canEdit && (
                          <Button
                            type="button"
                            size="sm"
                            variant="secondary"
                            disabled={busy}
                            icon={<PencilSimple size={12} weight="bold" />}
                            onClick={() => onEditItem(item)}
                          >
                            Edit
                          </Button>
                        )}
                        {canConfirm && (
                          <>
                            <Button
                              type="button"
                              size="sm"
                              variant="primary"
                              disabled={busy}
                              icon={isPast ? <Archive size={12} weight="bold" /> : <Check size={12} weight="bold" />}
                              onClick={() =>
                                void onResolveItem(item.id, isPast ? "file_in_archive" : "confirm_link")
                              }
                            >
                              {isPast ? "Confirm → Archive" : item.matched_session_id ? "Confirm Link" : "Confirm → Ledger"}
                            </Button>
                            {!isPast && item.matched_session_id && (
                              <Button
                                type="button"
                                size="sm"
                                variant="secondary"
                                disabled={busy}
                                icon={<Plus size={12} weight="bold" />}
                                onClick={() => void onResolveItem(item.id, "create_new")}
                              >
                                Create New
                              </Button>
                            )}
                            {!isPast && (
                              <Button
                                type="button"
                                size="sm"
                                variant="secondary"
                                disabled={busy}
                                icon={<Archive size={12} weight="bold" />}
                                onClick={() => void onResolveItem(item.id, "file_in_archive")}
                              >
                                Archive
                              </Button>
                            )}
                          </>
                        )}
                        {item.item_status === "auto_routed" && item.matched_session_id && (
                          <Link href={`/non-motor/sessions/${item.matched_session_id}` as Route}>
                            <Button
                              type="button"
                              size="sm"
                              variant="secondary"
                              icon={<ArrowRight size={12} weight="bold" />}
                            >
                              Open in Ledger
                            </Button>
                          </Link>
                        )}
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          disabled={busy}
                          aria-label={`Remove ${item.original_filename}`}
                          title="Remove this file"
                          icon={<Trash size={12} weight="bold" />}
                          onClick={() => void onDeleteItem(item.id)}
                        >
                          Remove
                        </Button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
