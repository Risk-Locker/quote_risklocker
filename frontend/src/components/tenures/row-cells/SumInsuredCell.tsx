"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import type { Route } from "next";
import { Check, PencilSimple, Star, X } from "@phosphor-icons/react";
import type {
  InsurerSumInsuredItem,
  PendingRecommendedSiEdit,
  QuoteInsurerOption,
  TenureRow,
} from "../types";
import { HighlightText } from "../HighlightText";

interface SumInsuredCellsProps {
  tenure: TenureRow;
  isCompact: boolean;
  cellPadding: string;
  detectedWidth: string;
  recommendedWidth: string;
  search: string;
  quoteInsurerOptions?: QuoteInsurerOption[];
  onOpenWorkspace?: (url: string, tenure: TenureRow, openInNewTab?: boolean) => void;
  onRequestSaveRecommendedSi?: (edit: PendingRecommendedSiEdit) => void;
}

const COMMERCIAL_VEHICLE_TYPES_LOWER = new Set([
  "lorry",
  "evcommercial",
  "truck",
  "commercial",
]);

function isCommercialTenure(tenure: TenureRow): boolean {
  if (tenure.manual_recommended_sum_insured?.is_commercial !== undefined) {
    return Boolean(tenure.manual_recommended_sum_insured.is_commercial);
  }
  const vt = (tenure.vehicle_type || "").trim().toLowerCase();
  return COMMERCIAL_VEHICLE_TYPES_LOWER.has(vt);
}

function parseSiEditInput(raw: string): {
  valid: boolean;
  normalized: string | null;
  display: string | null;
} {
  const cleaned = raw.replace(/^(?:RM|MYR)\s*/i, "").replace(/,/g, "").trim();
  if (!cleaned) {
    return { valid: true, normalized: null, display: null };
  }
  if (!/^\d+(?:\.\d{1,2})?$/.test(cleaned)) {
    return { valid: false, normalized: null, display: null };
  }
  const num = Number(cleaned);
  if (!Number.isFinite(num) || num < 0) {
    return { valid: false, normalized: null, display: null };
  }
  const normalized = num.toFixed(2);
  const display = Number.isInteger(num)
    ? num.toLocaleString("en-MY", { maximumFractionDigits: 0 })
    : num.toLocaleString("en-MY", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return { valid: true, normalized, display };
}

function formatEditableSeed(raw: string | null | undefined): string {
  if (!raw) return "";
  const num = Number(String(raw).replace(/,/g, "").trim());
  if (!Number.isFinite(num)) return String(raw);
  return Number.isInteger(num) ? String(num) : num.toFixed(2);
}

function getValuationMeta(valuationType?: string | null): {
  shortTag: string | null;
  fullLabel: string;
  tagClass: string;
} {
  if (valuationType === "agreed_value") {
    return {
      shortTag: "AV",
      fullLabel: "Agreed Value",
      tagClass: "border-neutral-300 bg-neutral-100 text-[#1b1717]",
    };
  }
  if (valuationType === "not_applicable") {
    return {
      shortTag: null,
      fullLabel: "Not Applicable",
      tagClass: "",
    };
  }
  return {
    shortTag: "MV",
    fullLabel: "Market Value",
    tagClass: "border-neutral-200 bg-white text-neutral-500",
  };
}

function resolveItems(tenure: TenureRow): InsurerSumInsuredItem[] {
  if (Array.isArray(tenure.insurer_sum_insured)) {
    return tenure.insurer_sum_insured;
  }
  const items: InsurerSumInsuredItem[] = (tenure.sourced_quotes || []).map((q) => ({
    key: `q:${q.session_id}`,
    session_id: q.session_id,
    company: q.company,
    short_name: q.short_name || q.company,
    sum_insured: q.sum_insured,
    sum_insured_display: q.sum_insured_display ?? q.sum_insured ?? null,
    valuation_type: q.valuation_type ?? "market_value",
    is_tpo: Boolean(q.is_tpo),
    is_winner: Boolean(q.is_winner),
    is_policy: false,
    source: "quotation",
  }));
  const cn =
    tenure.covernote_policy && !tenure.covernote_policy.is_previous_year_policy
      ? tenure.covernote_policy
      : null;
  if (cn) {
    items.push({
      key: `p:${cn.session_id || tenure.id}`,
      session_id: cn.session_id,
      company: cn.company,
      short_name: cn.short_name || cn.company,
      sum_insured: cn.sum_insured != null ? String(cn.sum_insured) : null,
      sum_insured_display:
        cn.sum_insured_display ?? (cn.sum_insured != null ? String(cn.sum_insured) : null),
      valuation_type: cn.valuation_type ?? "market_value",
      is_tpo: Boolean(cn.is_tpo),
      is_winner: true,
      is_policy: true,
      source: "covernote",
    });
  }
  return items;
}

function SumInsuredAmountBadge({
  item,
  isCompact,
  isPolicy,
}: {
  item: InsurerSumInsuredItem;
  isCompact: boolean;
  isPolicy: boolean;
}) {
  if (item.is_tpo) {
    return (
      <span
        className="font-mono text-[10px] font-semibold text-neutral-500 shrink-0"
        title={`${item.company}: Third Party Only — Sum Insured Not Applicable`}
      >
        TPO · N/A
      </span>
    );
  }

  const displayAmt = item.sum_insured_display;
  if (!displayAmt) {
    return (
      <span
        className="font-mono text-[10.5px] text-neutral-400 shrink-0"
        title={`${item.company}: Sum Insured not detected`}
      >
        —
      </span>
    );
  }

  const valMeta = getValuationMeta(item.valuation_type);
  const showTag = Boolean(
    valMeta.shortTag && (!isCompact || item.valuation_type === "agreed_value")
  );

  return (
    <span
      className="inline-flex items-center gap-1 shrink-0"
      title={`${item.company}: RM ${displayAmt} (${valMeta.fullLabel})`}
    >
      <span
        className={`font-mono font-bold ${
          isCompact ? "text-[10px]" : "text-[10.5px]"
        } ${isPolicy ? "text-emerald-900" : "text-[#1b1717]"}`}
      >
        RM {displayAmt}
      </span>
      {showTag && valMeta.shortTag && (
        <span
          className={`rounded-[var(--rl-radius-sm)] border px-1 py-0 text-[8.5px] font-bold leading-tight ${valMeta.tagClass}`}
        >
          {valMeta.shortTag}
        </span>
      )}
    </span>
  );
}

interface UnifiedInsurerRow {
  key: string;
  companyId: string | null;
  shortLabel: string;
  companyName: string;
  quoteItem: InsurerSumInsuredItem | null;
}

export function SumInsuredCells({
  tenure,
  isCompact,
  cellPadding,
  detectedWidth,
  recommendedWidth,
  search,
  quoteInsurerOptions = [],
  onOpenWorkspace,
  onRequestSaveRecommendedSi,
}: SumInsuredCellsProps) {
  const isCommercial = isCommercialTenure(tenure);
  const items = resolveItems(tenure);
  const quoteItems = items.filter((item) => !item.is_policy);
  const policyItems = items.filter((item) => item.is_policy);
  const prevCn = tenure.previous_covernote_policy;
  const prevSiDisplay =
    prevCn?.sum_insured_display ?? (prevCn?.sum_insured ? String(prevCn.sum_insured) : null);

  const manualRec = tenure.manual_recommended_sum_insured;
  const canEdit = Boolean(onRequestSaveRecommendedSi) && !tenure.is_discarded;

  // Inline editor state: editingKey is "__single__" (commercial) or a companyId (non-commercial)
  const [editingKey, setEditingKey] = useState<string | null>(null);
  const [draftInput, setDraftInput] = useState("");
  const [invalidInput, setInvalidInput] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (editingKey) {
      inputRef.current?.focus();
      inputRef.current?.select();
    }
  }, [editingKey]);

  // Unified ordered insurer rows for non-commercial 1:1 row alignment across Detected | Recommended
  const unifiedRows: UnifiedInsurerRow[] = useMemo(() => {
    if (isCommercial) return [];
    const seenCompanyIds = new Set<string>();
    const rows: UnifiedInsurerRow[] = [];

    const resolveCompanyId = (
      explicitId?: string | null,
      company?: string | null,
      shortName?: string | null
    ): string | null => {
      if (explicitId) return explicitId;
      const targets = [company, shortName]
        .map((v) => (v || "").trim().toLowerCase())
        .filter(Boolean);
      for (const opt of quoteInsurerOptions) {
        const names = [opt.name, opt.short_name, opt.compact_name].map((n) =>
          n.trim().toLowerCase()
        );
        if (targets.some((t) => names.includes(t))) {
          return opt.id;
        }
      }
      return null;
    };

    for (const qItem of quoteItems) {
      const cid = resolveCompanyId(qItem.company_id, qItem.company, qItem.short_name);
      if (cid) seenCompanyIds.add(cid);
      rows.push({
        key: qItem.key,
        companyId: cid,
        shortLabel: qItem.short_name || qItem.company,
        companyName: qItem.company,
        quoteItem: qItem,
      });
    }

    for (const task of tenure.quote_tasks?.tasks || []) {
      if (task.status === "skipped") continue;
      if (task.company_id && !seenCompanyIds.has(task.company_id)) {
        seenCompanyIds.add(task.company_id);
        rows.push({
          key: `task:${task.company_id}`,
          companyId: task.company_id,
          shortLabel: task.compact_name || task.short_name || task.company_name,
          companyName: task.company_name,
          quoteItem: null,
        });
      }
    }

    for (const cid of Object.keys(manualRec?.by_insurer || {})) {
      if (!seenCompanyIds.has(cid)) {
        seenCompanyIds.add(cid);
        const ins = quoteInsurerOptions.find((o) => o.id === cid);
        rows.push({
          key: `rec:${cid}`,
          companyId: cid,
          shortLabel: ins?.compact_name || ins?.short_name || ins?.name || "Insurer",
          companyName: ins?.name || "Insurer",
          quoteItem: null,
        });
      }
    }

    return rows;
  }, [isCommercial, quoteItems, tenure.quote_tasks, manualRec, quoteInsurerOptions]);

  const startSingleEdit = () => {
    if (!canEdit) return;
    setInvalidInput(false);
    setDraftInput(formatEditableSeed(manualRec?.single_amount));
    setEditingKey("__single__");
  };

  const startInsurerEdit = (companyId: string) => {
    if (!canEdit) return;
    setInvalidInput(false);
    setDraftInput(formatEditableSeed(manualRec?.by_insurer?.[companyId]));
    setEditingKey(companyId);
  };

  const cancelEdit = () => {
    setEditingKey(null);
    setDraftInput("");
    setInvalidInput(false);
  };

  const submitSingleEdit = () => {
    if (!onRequestSaveRecommendedSi) return;
    const parsed = parseSiEditInput(draftInput);
    if (!parsed.valid) {
      setInvalidInput(true);
      return;
    }
    const oldNorm = manualRec?.single_amount
      ? Number(manualRec.single_amount).toFixed(2)
      : null;
    if (parsed.normalized === oldNorm) {
      cancelEdit();
      return;
    }
    const oldDisplay = manualRec?.single_display ?? null;
    cancelEdit();
    onRequestSaveRecommendedSi({
      tenure,
      isCommercial: true,
      companyId: null,
      insurerLabel: "Commercial (Single Value)",
      oldDisplay,
      newAmountNormalized: parsed.normalized,
      newDisplay: parsed.display,
    });
  };

  const submitInsurerEdit = (companyId: string, insurerLabel: string) => {
    if (!onRequestSaveRecommendedSi) return;
    const parsed = parseSiEditInput(draftInput);
    if (!parsed.valid) {
      setInvalidInput(true);
      return;
    }
    const oldRaw = manualRec?.by_insurer?.[companyId];
    const oldNorm = oldRaw ? Number(oldRaw).toFixed(2) : null;
    if (parsed.normalized === oldNorm) {
      cancelEdit();
      return;
    }
    const oldDisplay = manualRec?.by_insurer_display?.[companyId] ?? null;
    cancelEdit();
    onRequestSaveRecommendedSi({
      tenure,
      isCommercial: false,
      companyId,
      insurerLabel,
      oldDisplay,
      newAmountNormalized: parsed.normalized,
      newDisplay: parsed.display,
    });
  };

  const renderPolicyRows = () =>
    policyItems.map((item) => {
      const shortLabel = item.short_name || item.company;
      const targetUrl = item.session_id ? `/sessions/${item.session_id}/review` : null;
      return (
        <div
          key={item.key}
          className={`leading-tight ${
            (isCommercial ? quoteItems.length : unifiedRows.length) > 0
              ? "pt-0.5 border-t border-neutral-100"
              : ""
          }`}
        >
          <div className="flex items-center justify-between gap-1.5 min-w-0 h-[22px]">
            {targetUrl ? (
              <Link
                href={targetUrl as Route}
                target="_blank"
                rel="noopener noreferrer"
                onClick={(e) => {
                  if (onOpenWorkspace) {
                    e.preventDefault();
                    onOpenWorkspace(targetUrl, tenure, true);
                  }
                }}
                className="inline-flex items-center gap-1 text-[11px] font-bold text-emerald-800 hover:underline truncate"
                title={`Open ${item.company} policy workspace in new tab`}
              >
                <span className="truncate">
                  <HighlightText text={shortLabel} query={search} />
                </span>
                <span className="rounded bg-emerald-50 border border-emerald-200 px-1 py-0 text-[9px] font-bold text-emerald-800 shrink-0">
                  Policy
                </span>
              </Link>
            ) : (
              <span className="inline-flex items-center gap-1 text-[11px] font-bold text-emerald-800 truncate">
                <span className="truncate">
                  <HighlightText text={shortLabel} query={search} />
                </span>
                <span className="rounded bg-emerald-50 border border-emerald-200 px-1 py-0 text-[9px] font-bold text-emerald-800 shrink-0">
                  Policy
                </span>
              </span>
            )}
            <SumInsuredAmountBadge item={item} isCompact={isCompact} isPolicy={true} />
          </div>
        </div>
      );
    });

  // Render Detected sub-column cell
  const detectedCell = (
    <td
      className={`border-r border-[#eef0f4] align-top ${cellPadding} ${detectedWidth}`}
    >
      {isCommercial ? (
        quoteItems.length === 0 && policyItems.length === 0 ? (
          prevCn && prevSiDisplay ? (
            <div className="space-y-0.5 min-w-0">
              <div className="text-[10px] text-neutral-400 italic leading-tight">
                No quotes yet
              </div>
              <div
                className="flex items-center justify-between gap-1.5 min-w-0 text-[10px] text-neutral-500 leading-tight"
                title={`Last year's policy (${prevCn.company}): RM ${prevSiDisplay}`}
              >
                <span className="truncate">Prev · {prevCn.short_name || prevCn.company}</span>
                <span className="font-mono font-semibold shrink-0">RM {prevSiDisplay}</span>
              </div>
            </div>
          ) : (
            <span className="text-[11px] font-mono text-neutral-400">—</span>
          )
        ) : (
          <div className="space-y-1 min-w-0">
            {quoteItems.map((item) => {
              const shortLabel = item.short_name || item.company;
              const targetUrl = item.session_id
                ? `/sessions/${item.session_id}/review`
                : `/comparison?tenure_id=${tenure.id}`;
              const valMeta = getValuationMeta(item.valuation_type);
              const linkTitle = item.sum_insured_display
                ? `${item.company} — RM ${item.sum_insured_display} (${valMeta.fullLabel})`
                : `${item.company} — ${
                    item.is_tpo ? "Third Party Only (N/A)" : "Sum Insured not set"
                  }`;
              return (
                <div
                  key={item.key}
                  className="flex items-center justify-between gap-1.5 min-w-0 h-[22px] leading-none"
                >
                  <Link
                    href={targetUrl as Route}
                    target="_blank"
                    rel="noopener noreferrer"
                    onClick={(e) => {
                      if (item.session_id && onOpenWorkspace) {
                        e.preventDefault();
                        onOpenWorkspace(targetUrl, tenure, true);
                      }
                    }}
                    className={`inline-flex items-center gap-1 text-[11px] hover:underline truncate ${
                      item.is_winner ? "font-bold text-amber-900" : "font-semibold text-[#1b1717]"
                    }`}
                    title={linkTitle}
                  >
                    {item.is_winner && (
                      <Star size={10} weight="fill" className="text-amber-500 shrink-0" />
                    )}
                    <span className="truncate">
                      <HighlightText text={shortLabel} query={search} />
                    </span>
                  </Link>
                  <SumInsuredAmountBadge item={item} isCompact={isCompact} isPolicy={false} />
                </div>
              );
            })}
            {renderPolicyRows()}
          </div>
        )
      ) : unifiedRows.length === 0 && policyItems.length === 0 ? (
        prevCn && prevSiDisplay ? (
          <div className="space-y-0.5 min-w-0">
            <div className="text-[10px] text-neutral-400 italic leading-tight">
              No quotes yet
            </div>
            <div
              className="flex items-center justify-between gap-1.5 min-w-0 text-[10px] text-neutral-500 leading-tight"
              title={`Last year's policy (${prevCn.company}): RM ${prevSiDisplay}`}
            >
              <span className="truncate">Prev · {prevCn.short_name || prevCn.company}</span>
              <span className="font-mono font-semibold shrink-0">RM {prevSiDisplay}</span>
            </div>
          </div>
        ) : (
          <span className="text-[11px] font-mono text-neutral-400">—</span>
        )
      ) : (
        <div className="space-y-1 min-w-0">
          {unifiedRows.map((row) => {
            const qItem = row.quoteItem;
            const targetUrl = qItem?.session_id
              ? `/sessions/${qItem.session_id}/review`
              : `/comparison?tenure_id=${tenure.id}`;
            const valMeta = getValuationMeta(qItem?.valuation_type);
            const linkTitle = qItem
              ? qItem.sum_insured_display
                ? `${qItem.company} — RM ${qItem.sum_insured_display} (${valMeta.fullLabel})`
                : `${qItem.company} — ${
                    qItem.is_tpo ? "Third Party Only (N/A)" : "Sum Insured not set"
                  }`
              : `${row.companyName} — Pending quote upload`;

            return (
              <div
                key={row.key}
                className="flex items-center justify-between gap-1.5 min-w-0 h-[22px] leading-none"
              >
                <Link
                  href={targetUrl as Route}
                  target="_blank"
                  rel="noopener noreferrer"
                  onClick={(e) => {
                    if (qItem?.session_id && onOpenWorkspace) {
                      e.preventDefault();
                      onOpenWorkspace(targetUrl, tenure, true);
                    }
                  }}
                  className={`inline-flex items-center gap-1 text-[11px] hover:underline truncate ${
                    qItem?.is_winner
                      ? "font-bold text-amber-900"
                      : qItem
                        ? "font-semibold text-[#1b1717]"
                        : "font-medium text-neutral-500"
                  }`}
                  title={linkTitle}
                >
                  {qItem?.is_winner && (
                    <Star size={10} weight="fill" className="text-amber-500 shrink-0" />
                  )}
                  <span className="truncate">
                    <HighlightText text={row.shortLabel} query={search} />
                  </span>
                </Link>
                {qItem ? (
                  <SumInsuredAmountBadge item={qItem} isCompact={isCompact} isPolicy={false} />
                ) : (
                  <span
                    className="font-mono text-[10.5px] text-neutral-400 shrink-0"
                    title="Quote pending upload"
                  >
                    —
                  </span>
                )}
              </div>
            );
          })}
          {renderPolicyRows()}
        </div>
      )}
    </td>
  );

  // Render Recommended sub-column cell
  const recommendedCell = isCommercial ? (
    <td
      className={`border-r border-[#e1e3ea] align-middle text-center ${cellPadding} ${recommendedWidth}`}
    >
      {editingKey === "__single__" ? (
        <div className="inline-flex items-center gap-1 max-w-full">
          <div
            className={`flex items-center gap-0.5 rounded-[var(--rl-radius-sm)] border bg-white px-1.5 py-0.5 w-[96px] ${
              invalidInput ? "border-rose-500 ring-1 ring-rose-400" : "border-[#1b1717]"
            }`}
          >
            <span className="text-[9px] font-bold text-neutral-400 shrink-0">RM</span>
            <input
              ref={inputRef}
              type="text"
              inputMode="decimal"
              value={draftInput}
              onChange={(e) => {
                setDraftInput(e.target.value);
                setInvalidInput(false);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  submitSingleEdit();
                } else if (e.key === "Escape") {
                  e.preventDefault();
                  cancelEdit();
                }
              }}
              placeholder="0"
              className="w-full min-w-0 bg-transparent text-right font-mono text-[10.5px] font-bold text-[#1b1717] focus:outline-none"
            />
          </div>
          <button
            type="button"
            onClick={submitSingleEdit}
            className="rounded bg-[#1b1717] text-white p-0.5 hover:bg-black cursor-pointer shrink-0"
            title="Review & Confirm"
          >
            <Check size={10} weight="bold" />
          </button>
          <button
            type="button"
            onClick={cancelEdit}
            className="rounded border border-neutral-300 bg-white text-neutral-600 p-0.5 hover:text-neutral-900 cursor-pointer shrink-0"
            title="Cancel"
          >
            <X size={10} weight="bold" />
          </button>
        </div>
      ) : (
        <button
          type="button"
          disabled={!canEdit}
          onClick={startSingleEdit}
          title={
            canEdit
              ? "Click to edit commercial Recommended Sum Insured"
              : "Commercial Recommended Sum Insured"
          }
          className={`group inline-flex items-center justify-center gap-1 rounded-[var(--rl-radius-sm)] px-1.5 py-1 transition-colors ${
            canEdit
              ? "hover:bg-neutral-100 cursor-pointer"
              : "cursor-default"
          }`}
        >
          {manualRec?.single_display ? (
            <span
              className={`font-mono font-bold text-[#1b1717] ${
                isCompact ? "text-[10px]" : "text-[11px]"
              }`}
            >
              RM {manualRec.single_display}
            </span>
          ) : (
            <span className="font-mono text-[10.5px] text-neutral-400 group-hover:text-neutral-700">
              —
            </span>
          )}
          {canEdit && (
            <PencilSimple
              size={10}
              weight="bold"
              className="text-neutral-400 opacity-0 group-hover:opacity-100 transition-opacity shrink-0"
            />
          )}
        </button>
      )}
    </td>
  ) : (
    <td
      className={`border-r border-[#e1e3ea] align-top ${cellPadding} ${recommendedWidth}`}
    >
      {unifiedRows.length === 0 ? (
        <div className="h-[22px] flex items-center justify-end">
          <span className="text-[11px] font-mono text-neutral-400">—</span>
        </div>
      ) : (
        <div className="space-y-1 min-w-0">
          {unifiedRows.map((row) => {
            const cid = row.companyId;
            const recDisplay = cid ? manualRec?.by_insurer_display?.[cid] : null;
            const rowEditable = Boolean(canEdit && cid);

            if (cid && editingKey === cid) {
              return (
                <div
                  key={row.key}
                  className="h-[22px] flex items-center justify-end gap-0.5 leading-none"
                >
                  <div
                    className={`flex items-center gap-0.5 rounded-[var(--rl-radius-sm)] border bg-white px-1 py-0.2 w-[82px] ${
                      invalidInput ? "border-rose-500 ring-1 ring-rose-400" : "border-[#1b1717]"
                    }`}
                  >
                    <span className="text-[8.5px] font-bold text-neutral-400 shrink-0">RM</span>
                    <input
                      ref={inputRef}
                      type="text"
                      inputMode="decimal"
                      value={draftInput}
                      onChange={(e) => {
                        setDraftInput(e.target.value);
                        setInvalidInput(false);
                      }}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") {
                          e.preventDefault();
                          submitInsurerEdit(cid, row.shortLabel);
                        } else if (e.key === "Escape") {
                          e.preventDefault();
                          cancelEdit();
                        }
                      }}
                      placeholder="0"
                      className="w-full min-w-0 bg-transparent text-right font-mono text-[10px] font-bold text-[#1b1717] focus:outline-none"
                    />
                  </div>
                  <button
                    type="button"
                    onClick={() => submitInsurerEdit(cid, row.shortLabel)}
                    className="rounded bg-[#1b1717] text-white p-0.5 hover:bg-black cursor-pointer shrink-0"
                    title="Review & Confirm"
                  >
                    <Check size={9} weight="bold" />
                  </button>
                  <button
                    type="button"
                    onClick={cancelEdit}
                    className="rounded border border-neutral-300 bg-white text-neutral-600 p-0.5 hover:text-neutral-900 cursor-pointer shrink-0"
                    title="Cancel"
                  >
                    <X size={9} weight="bold" />
                  </button>
                </div>
              );
            }

            return (
              <div
                key={row.key}
                className="h-[22px] flex items-center justify-end leading-none"
              >
                <button
                  type="button"
                  disabled={!rowEditable}
                  onClick={() => {
                    if (cid) startInsurerEdit(cid);
                  }}
                  title={
                    rowEditable
                      ? `Edit Recommended Sum Insured for ${row.shortLabel}`
                      : `${row.shortLabel}`
                  }
                  className={`group inline-flex items-center justify-end gap-1 rounded-[var(--rl-radius-sm)] px-1 py-0.5 transition-colors ${
                    rowEditable ? "hover:bg-neutral-100 cursor-pointer" : "cursor-default"
                  }`}
                >
                  {rowEditable && (
                    <PencilSimple
                      size={9}
                      weight="bold"
                      className="text-neutral-400 opacity-0 group-hover:opacity-100 transition-opacity shrink-0"
                    />
                  )}
                  {recDisplay ? (
                    <span
                      className={`font-mono font-bold text-[#1b1717] ${
                        isCompact ? "text-[10px]" : "text-[10.5px]"
                      }`}
                    >
                      RM {recDisplay}
                    </span>
                  ) : (
                    <span className="font-mono text-[10.5px] text-neutral-400 group-hover:text-neutral-700">
                      —
                    </span>
                  )}
                </button>
              </div>
            );
          })}
          {policyItems.map((pItem) => (
            <div
              key={`sp:${pItem.key}`}
              className="h-[22px] pt-0.5 border-t border-transparent"
              aria-hidden="true"
            />
          ))}
        </div>
      )}
    </td>
  );

  return (
    <>
      {detectedCell}
      {recommendedCell}
    </>
  );
}
