"use client";

import { useState } from "react";
import { ArrowRight, Check, Copy, FilePdf, Warning } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { TokenDiffText } from "../columns/TokenDiffText";
import type { NonMotorPdfInspectOptions, NonMotorPdfOccurrence, NonMotorSlotKey } from "../types";

export interface IssueDiffCardProps {
  title: string;
  category: string;
  severity: "critical" | "warning" | "info";
  foundValue: string | null;
  expectedValue: string | null;
  foundLabel: string;
  expectedLabel: string;
  deltaText?: string | null;
  targetSlot: NonMotorSlotKey;
  occurrences?: NonMotorPdfOccurrence[];
  onInspectPage: (slot: NonMotorSlotKey, page?: number, opts?: NonMotorPdfInspectOptions) => void;
}

export function IssueDiffCard({
  title,
  category,
  severity,
  foundValue,
  expectedValue,
  foundLabel,
  expectedLabel,
  deltaText,
  targetSlot,
  occurrences = [],
  onInspectPage,
}: IssueDiffCardProps) {
  const [copied, setCopied] = useState(false);
  const isCritical = severity === "critical";

  async function copySingle() {
    const pages = occurrences.length ? ` [Pages: ${occurrences.map((o) => `p.${o.page}`).join(", ")}]` : "";
    const text = `${title}${pages}\n- Wrong (${foundLabel}): ${foundValue || "Missing"}\n- Should Be (${expectedLabel}): ${expectedValue || "Missing"}`;
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {}
  }

  return (
    <div
      className={`rounded-[var(--rl-radius)] border bg-white p-3.5 transition-colors space-y-2.5 ${
        isCritical ? "border-[var(--rl-red)]/55" : "border-[var(--rl-border)]"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5 min-w-0">
          {isCritical && <Warning size={14} weight="fill" className="text-[var(--rl-red)] shrink-0" />}
          <span className="text-[13px] font-bold text-[var(--rl-text-strong)]">{title}</span>
          <Badge variant={isCritical ? "danger" : "warning"}>{category}</Badge>
          {deltaText && <span className="rounded-[4px] bg-white border border-[var(--rl-border)] px-1.5 py-0.5 font-mono text-[10.5px] font-bold text-[var(--rl-red)]">{deltaText}</span>}
        </div>
        <button
          type="button"
          onClick={() => void copySingle()}
          title="Copy this issue"
          className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-border)] bg-white px-2 py-0.5 text-[10.5px] font-semibold text-[var(--rl-text)] hover:border-[var(--rl-black)] cursor-pointer"
        >
          {copied ? <Check size={11} weight="bold" className="text-[var(--rl-success)]" /> : <Copy size={11} weight="bold" />}
          <span>{copied ? "Copied" : "Copy"}</span>
        </button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-stretch gap-2 text-[12px]">
        <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[#f8f9fa] px-3 py-2">
          <div className="text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">{expectedLabel} (Should Be)</div>
          <div className="mt-1 font-medium text-[var(--rl-text-strong)] break-words">
            {expectedValue || <span className="text-[var(--rl-text-muted)] italic">Not present in baseline</span>}
          </div>
        </div>
        <div className="hidden md:grid place-items-center text-[var(--rl-text-muted)]">
          <ArrowRight size={14} weight="bold" />
        </div>
        <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-red)]/35 bg-white px-3 py-2">
          <div className="text-[10px] font-bold uppercase tracking-wider text-[var(--rl-red)]">{foundLabel} (Found in PDF)</div>
          <div className="mt-1 font-medium text-[var(--rl-text-strong)] break-words">
            {foundValue ? (
              <TokenDiffText text={foundValue} baselineText={expectedValue} active={Boolean(expectedValue)} />
            ) : (
              <span className="text-[var(--rl-red)] font-semibold italic">Missing in target PDF</span>
            )}
          </div>
        </div>
      </div>

      {occurrences.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-[var(--rl-border)]/60 text-[11px]">
          <span className="inline-flex items-center gap-1 font-semibold text-[var(--rl-text-strong)]">
            <FilePdf size={13} weight="fill" className="text-[var(--rl-red)]" />
            Found in {occurrences.length} {occurrences.length === 1 ? "place" : "places"}:
          </span>
          {occurrences.map((occ) => (
            <button
              key={occ.page}
              type="button"
              title={occ.snippet}
              onClick={() =>
                onInspectPage(targetSlot, occ.page, {
                  query: foundValue || occ.snippet,
                  fallbackQuery: occ.snippet || title,
                  label: title,
                  tone: "diff",
                })
              }
              className="rounded-[4px] border border-[var(--rl-border)] bg-white px-2 py-0.5 font-mono text-[10.5px] font-bold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] hover:bg-[var(--rl-bg)] transition-colors cursor-pointer"
            >
              p.{occ.page}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
