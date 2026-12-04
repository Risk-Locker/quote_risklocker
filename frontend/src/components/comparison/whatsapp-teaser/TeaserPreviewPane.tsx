"use client";

import React from "react";
import {
  ArrowsClockwise,
  CaretLeft,
  CaretRight,
  Eye,
  PencilSimple,
  ShieldCheck,
  Sparkle,
  SpinnerGap,
  Warning,
} from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { WhatsAppBubblePreview } from "./WhatsAppBubblePreview";
import type { TeaserOptions } from "./types";

export type DraftHistoryItem = {
  text: string;
  sourceMode: "deterministic" | "ai" | "manual_edit" | "saved_template";
  mathVerified: boolean;
  mathWarnings: string[];
  aiFallbackReason: string | null;
};

const QUICK_REWRITE_CHIPS: Array<{ label: string; instruction: string; patch?: Partial<TeaserOptions> }> = [
  { label: "Shorter", instruction: "Make this noticeably shorter and punchier while keeping exact RM figures." },
  { label: "More friendly", instruction: "Rewrite in a warmer, more personable tone.", patch: { tone: "friendly" } },
  { label: "More formal", instruction: "Rewrite in a crisp, formal corporate tone.", patch: { tone: "professional", emoji_level: "none" } },
  { label: "To BM", instruction: "Translate and adapt naturally into Bahasa Melayu.", patch: { language: "bm" } },
  { label: "To 中文", instruction: "Translate and adapt naturally into Simplified Chinese (中文) keeping RM and insurer names.", patch: { language: "zh" } },
  { label: "No emojis", instruction: "Remove all emojis and keep clean text formatting.", patch: { emoji_level: "none" } },
  { label: "Highlight savings", instruction: "Emphasize discount savings and best value clearly." },
  { label: "PDF attached", instruction: "Mention that the official Risk-Locker quotation PDF is attached for review.", patch: { cta_mode: "pdf_attached" } },
];

type TeaserPreviewPaneProps = {
  previewMode: "bubble" | "edit";
  setPreviewMode: (mode: "bubble" | "edit") => void;
  currentDraft: DraftHistoryItem;
  historyCount: number;
  historyIdx: number;
  setHistoryIdx: React.Dispatch<React.SetStateAction<number>>;
  rendering: boolean;
  recipientLabel: string;
  instruction: string;
  setInstruction: (val: string) => void;
  onManualEditChange: (nextText: string) => void;
  onAiRewrite: (customInst?: string, patch?: Partial<TeaserOptions>) => void;
  onRegenerate: () => void;
};

export function TeaserPreviewPane({
  previewMode,
  setPreviewMode,
  currentDraft,
  historyCount,
  historyIdx,
  setHistoryIdx,
  rendering,
  recipientLabel,
  instruction,
  setInstruction,
  onManualEditChange,
  onAiRewrite,
  onRegenerate,
}: TeaserPreviewPaneProps) {
  return (
    <div className="lg:col-span-7 flex flex-col min-h-0 p-4 gap-3 bg-white">
      {/* Preview Header Controls */}
      <div className="flex flex-wrap items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-1.5 bg-[var(--rl-bg)] p-1 rounded-lg border border-[var(--rl-border)]">
          <button
            type="button"
            onClick={() => setPreviewMode("bubble")}
            className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[12px] font-semibold transition-colors ${
              previewMode === "bubble"
                ? "bg-white text-[var(--rl-text-strong)] shadow-2xs"
                : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
            }`}
          >
            <Eye size={14} weight="bold" /> WhatsApp Preview
          </button>
          <button
            type="button"
            onClick={() => setPreviewMode("edit")}
            className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[12px] font-semibold transition-colors ${
              previewMode === "edit"
                ? "bg-white text-[var(--rl-text-strong)] shadow-2xs"
                : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
            }`}
          >
            <PencilSimple size={14} weight="bold" /> Edit Text
          </button>
        </div>

        <div className="flex items-center gap-2">
          {currentDraft.mathVerified ? (
            <Badge variant="success" className="min-h-[24px] text-[11px] gap-1">
              <ShieldCheck size={13} weight="fill" /> Figures Verified
            </Badge>
          ) : (
            <Badge variant="warning" className="min-h-[24px] text-[11px] gap-1">
              <Warning size={13} weight="fill" /> Check Amounts
            </Badge>
          )}

          {historyCount > 1 && (
            <div className="inline-flex items-center gap-1 rounded-lg border border-[var(--rl-border)] bg-[var(--rl-bg)] px-1.5 py-0.5 text-[11px] font-semibold">
              <button
                type="button"
                disabled={historyIdx <= 0}
                onClick={() => setHistoryIdx((i) => Math.max(0, i - 1))}
                className="p-0.5 disabled:opacity-30"
                aria-label="Previous version"
              >
                <CaretLeft size={12} weight="bold" />
              </button>
              <span>
                v{historyIdx + 1} / {historyCount}
              </span>
              <button
                type="button"
                disabled={historyIdx >= historyCount - 1}
                onClick={() => setHistoryIdx((i) => Math.min(historyCount - 1, i + 1))}
                className="p-0.5 disabled:opacity-30"
                aria-label="Next version"
              >
                <CaretRight size={12} weight="bold" />
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Math or AI Fallback Warning */}
      {!currentDraft.mathVerified && currentDraft.mathWarnings.length > 0 && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[11px] text-amber-900 shrink-0">
          <strong>Numeric Check Warning:</strong> {currentDraft.mathWarnings.join(" · ")}
        </div>
      )}
      {currentDraft.aiFallbackReason && (
        <div className="rounded-lg border border-blue-200 bg-blue-50 px-3 py-1.5 text-[11px] text-blue-900 shrink-0">
          {currentDraft.aiFallbackReason}
        </div>
      )}

      {/* Preview / Textarea Area */}
      <div className="flex-1 min-h-[220px] relative">
        {rendering && (
          <div className="absolute inset-0 z-10 flex items-center justify-center rounded-xl bg-white/75 backdrop-blur-[1px]">
            <div className="inline-flex items-center gap-2 rounded-lg border border-[var(--rl-border)] bg-white px-3.5 py-2 text-[12px] font-semibold shadow-sm">
              <SpinnerGap size={16} className="animate-spin text-[var(--rl-red)]" />
              <span>Generating teaser...</span>
            </div>
          </div>
        )}

        {previewMode === "bubble" ? (
          <WhatsAppBubblePreview text={currentDraft.text} recipientLabel={recipientLabel} />
        ) : (
          <textarea
            value={currentDraft.text}
            onChange={(e) => onManualEditChange(e.target.value)}
            className="w-full h-full rounded-xl border border-[var(--rl-border)] bg-[#fcfcfc] p-3.5 text-[13px] leading-relaxed text-[var(--rl-text-strong)] focus:outline-none focus:border-[var(--rl-black)] resize-none"
          />
        )}
      </div>

      {/* AI Rewrite & Regenerate Bar */}
      <div className="rounded-xl border border-[var(--rl-border)] bg-[var(--rl-bg)] p-3 grid gap-2 shrink-0">
        <div className="flex items-center gap-2">
          <input
            type="text"
            value={instruction}
            onChange={(e) => setInstruction(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                onAiRewrite();
              }
            }}
            placeholder="Tell AI how to rewrite (e.g. 'Make it warmer, mention flood cover, under 8 lines')..."
            className="flex-1 rounded-lg border border-[var(--rl-border)] bg-white px-3 py-1.5 text-[12px] focus:outline-none focus:border-[var(--rl-black)]"
          />
          <Button
            variant="secondary"
            size="sm"
            disabled={rendering || !currentDraft.text.trim()}
            onClick={() => onAiRewrite()}
            icon={<Sparkle size={14} weight="fill" className="text-[var(--rl-red)]" />}
          >
            AI Rewrite
          </Button>
          <Button
            variant="secondary"
            size="sm"
            disabled={rendering}
            onClick={onRegenerate}
            icon={<ArrowsClockwise size={14} weight="bold" />}
            title="Generate a fresh variation"
          >
            Regenerate
          </Button>
        </div>

        <div className="flex flex-wrap gap-1.5">
          {QUICK_REWRITE_CHIPS.map((chip) => (
            <button
              key={chip.label}
              type="button"
              disabled={rendering}
              onClick={() => onAiRewrite(chip.instruction, chip.patch)}
              className="rounded-full border border-[var(--rl-border)] bg-white px-2.5 py-0.5 text-[11px] font-medium text-[var(--rl-text-strong)] hover:bg-neutral-100 disabled:opacity-50 transition-colors"
            >
              {chip.label}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
