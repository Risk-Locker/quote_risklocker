"use client";

import React, { useEffect, useRef } from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import {
  ChatCircleDots,
  Check,
  CheckCircle,
  Copy,
  FloppyDisk,
  Lock,
  LockOpen,
  SpinnerGap,
  Warning,
  WarningCircle,
  WhatsappLogo,
  X,
} from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { SaveTemplateDialog } from "./SaveTemplateDialog";
import { TeaserControlsPane } from "./TeaserControlsPane";
import { TeaserPreviewPane } from "./TeaserPreviewPane";
import { useWhatsAppTeaserStudio } from "./useWhatsAppTeaserStudio";
import type { ConfirmedTeaserRecord, TeaserOptions, TeaserPricingPrecision } from "./types";

type WhatsAppTeaserModalProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  tenureId: string;
  initialSessionId?: string | null;
  defaultCtaMode?: TeaserOptions["cta_mode"];
  pricingPrecision?: TeaserPricingPrecision;
  onConfirmedChange?: (confirmed: ConfirmedTeaserRecord | null) => void;
  onNotify?: (type: "success" | "error", title: string, message: string) => void;
};

export function WhatsAppTeaserModal({
  open,
  onOpenChange,
  tenureId,
  initialSessionId = null,
  defaultCtaMode,
  pricingPrecision = "exact",
  onConfirmedChange,
  onNotify,
}: WhatsAppTeaserModalProps) {
  const s = useWhatsAppTeaserStudio({
    open,
    tenureId,
    initialSessionId,
    defaultCtaMode,
    pricingPrecision,
    onConfirmedChange,
    onNotify,
  });

  const waMenuRef = useRef<HTMLDivElement | null>(null);
  const { waMenuOpen, setWaMenuOpen } = s;

  useEffect(() => {
    if (!waMenuOpen) return;
    const onPointerDown = (e: MouseEvent) => {
      if (waMenuRef.current && !waMenuRef.current.contains(e.target as Node)) {
        setWaMenuOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setWaMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [waMenuOpen, setWaMenuOpen]);

  return (
    <>
      <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
        <DialogPrimitive.Portal>
          <DialogPrimitive.Overlay className="fixed inset-0 z-[60] bg-black/45 animate-fade-in" />
          <DialogPrimitive.Content className="fixed left-1/2 top-1/2 z-[65] w-[calc(100vw-2rem)] max-w-6xl h-[90vh] max-h-[860px] -translate-x-1/2 -translate-y-1/2 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] shadow-lift flex flex-col overflow-hidden">
            {/* Top Bar */}
            <div className="flex items-center justify-between gap-3 px-5 py-3.5 border-b border-[var(--rl-border)] bg-[var(--rl-bg)] shrink-0">
              <div className="flex items-center gap-2.5 min-w-0">
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-emerald-600 text-white">
                  <ChatCircleDots size={18} weight="fill" />
                </div>
                <div className="min-w-0">
                  <DialogPrimitive.Title className="text-[16px] font-bold text-[var(--rl-text-strong)] truncate">
                    WhatsApp Teaser {s.studio?.tenure.vehicle_no ? `— ${s.studio.tenure.vehicle_no}` : ""}
                  </DialogPrimitive.Title>
                  <DialogPrimitive.Description className="text-[12px] text-[var(--rl-text-muted)] truncate">
                    {s.studio
                      ? `${s.studio.tenure.customer_name} · ${s.studio.tenure.vehicle_model} · ${
                          s.quoteMode === "single"
                            ? "Single Quotation"
                            : `Comparing ${s.selectedEntryIds.length} Quotes`
                        }`
                      : "Loading comparison data..."}
                  </DialogPrimitive.Description>
                </div>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                <Badge variant={s.activeRoadtaxPreset ? "info" : s.quoteMode === "single" ? "info" : "default"}>
                  {s.activeRoadtaxPreset
                    ? "Roadtax Msg"
                    : s.quoteMode === "single"
                      ? "Single Quote"
                      : `${s.selectedEntryIds.length} Quotes`}
                </Badge>
                <DialogPrimitive.Close asChild>
                  <button
                    type="button"
                    className="rounded-lg p-1.5 text-[var(--rl-text-muted)] hover:bg-black/5 transition-colors"
                    aria-label="Close WhatsApp Teaser"
                  >
                    <X size={17} weight="bold" />
                  </button>
                </DialogPrimitive.Close>
              </div>
            </div>

            {/* Confirmed Lock Banner */}
            {s.studio?.confirmed && (
              <div
                className={`flex flex-wrap items-center justify-between gap-2 px-5 py-2 border-b text-[12px] shrink-0 ${
                  s.studio.confirmed.is_stale
                    ? "bg-amber-50 border-amber-200 text-amber-900"
                    : "bg-emerald-50 border-emerald-200 text-emerald-900"
                }`}
              >
                <div className="flex items-center gap-2">
                  {s.studio.confirmed.is_stale ? (
                    <Warning size={16} weight="fill" className="text-amber-600 shrink-0" />
                  ) : (
                    <Lock size={15} weight="fill" className="text-emerald-700 shrink-0" />
                  )}
                  <span>
                    {s.studio.confirmed.is_stale ? (
                      <>
                        <strong>Pricing changed</strong> since confirmation
                        {s.studio.confirmed.confirmed_by_name ? ` by ${s.studio.confirmed.confirmed_by_name}` : ""}. Generate a new one to update.
                      </>
                    ) : s.isViewingConfirmed ? (
                      <>
                        <strong>Confirmed & Fixed</strong> for this comparison — old drafts cleared
                        {s.studio.confirmed.confirmed_by_name ? ` (${s.studio.confirmed.confirmed_by_name})` : ""}.
                      </>
                    ) : (
                      <>
                        Editing new draft (confirmed teaser stays locked until you click <strong>Confirm & Fix</strong>).
                      </>
                    )}
                  </span>
                </div>
                <div className="flex items-center gap-1.5">
                  {s.isViewingConfirmed && (
                    <Button variant="secondary" size="sm" onClick={s.handleGenerateNewFromLocked}>
                      Generate New
                    </Button>
                  )}
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={s.handleUnlockConfirmed}
                    disabled={s.confirming}
                    icon={<LockOpen size={13} weight="bold" />}
                  >
                    Unlock
                  </Button>
                </div>
              </div>
            )}

            {/* Inline Error */}
            {s.error && (
              <div role="alert" className="mx-5 mt-3 flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-[12px] font-medium text-red-700 shrink-0">
                <WarningCircle size={16} weight="fill" className="shrink-0" />
                <span className="flex-1">{s.error}</span>
              </div>
            )}

            {/* Main Split Body */}
            {s.loading || !s.studio ? (
              <div className="flex-1 flex items-center justify-center gap-2 text-[13px] text-[var(--rl-text-muted)]">
                <SpinnerGap size={20} className="animate-spin text-[var(--rl-red)]" />
                <span>Preparing WhatsApp Teaser...</span>
              </div>
            ) : s.studio.entries.length === 0 && !s.studio.roadtax_presets ? (
              <div className="flex-1 flex flex-col items-center justify-center gap-2 p-8 text-center">
                <WarningCircle size={28} className="text-[var(--rl-text-muted)]" />
                <p className="text-[14px] font-semibold text-[var(--rl-text-strong)]">
                  No visible quotations available
                </p>
                <p className="text-[12px] text-[var(--rl-text-muted)] max-w-md">
                  Upload or unhide at least one quotation in the comparison matrix to generate a WhatsApp teaser.
                </p>
              </div>
            ) : (
              <div className="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-12 overflow-hidden">
                <TeaserControlsPane
                  studio={s.studio}
                  quoteMode={s.quoteMode}
                  selectedEntryIds={s.selectedEntryIds}
                  activeTemplateId={s.activeTemplateId}
                  activeBuiltinId={s.activeBuiltinId}
                  activeRoadtaxPreset={s.activeRoadtaxPreset}
                  options={s.options}
                  deletingTemplateId={s.deletingTemplateId}
                  onToggleEntry={s.handleToggleEntry}
                  onSelectAllVisible={s.handleSelectAllVisible}
                  onSelectRecommended={s.handleSelectRecommended}
                  onSelectRoadtaxPreset={s.handleSelectRoadtaxPreset}
                  onSelectBuiltin={s.handleSelectBuiltin}
                  onSelectSavedTemplate={s.handleSelectSavedTemplate}
                  onEditTemplate={(tpl) => {
                    s.setEditingTemplate(tpl);
                    s.setSaveDialogOpen(true);
                  }}
                  onDeleteTemplate={s.handleDeleteTemplate}
                  onOptionChange={s.handleOptionChange}
                />

                <TeaserPreviewPane
                  previewMode={s.previewMode}
                  setPreviewMode={s.setPreviewMode}
                  currentDraft={s.currentDraft}
                  canUndo={s.canUndo}
                  onUndo={s.handleUndo}
                  rendering={s.rendering}
                  activeRoadtaxPreset={s.activeRoadtaxPreset}
                  hasEntries={s.studio.entries.length > 0}
                  onExitRoadtaxPreset={s.handleExitRoadtaxPreset}
                  recipientLabel={
                    s.options.audience === "subagent" && s.studio.whatsapp_contacts.subagent_name
                      ? `${s.studio.whatsapp_contacts.subagent_name} (Subagent)`
                      : s.studio.tenure.customer_name
                  }
                  instruction={s.instruction}
                  setInstruction={s.setInstruction}
                  onManualEditChange={s.handleManualEditChange}
                  onQuickChip={s.handleQuickChip}
                  onAiRewrite={s.handleAiRewrite}
                  onRegenerate={s.handleRegenerate}
                  onCancelRender={s.handleCancelRender}
                />
              </div>
            )}

            {/* Confirm Numeric Warning Bar */}
            {s.confirmWarningOpen && (
              <div className="flex flex-wrap items-center justify-between gap-2 px-5 py-2.5 border-t border-amber-200 bg-amber-50 text-[12px] text-amber-900 shrink-0">
                <div className="flex items-center gap-2">
                  <Warning size={16} weight="fill" className="text-amber-600 shrink-0" />
                  <span>Unverified amounts detected in this message — confirm and lock anyway?</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => s.setConfirmWarningOpen(false)}
                  >
                    Cancel
                  </Button>
                  <Button
                    variant="primary"
                    size="sm"
                    loading={s.confirming}
                    onClick={() => s.handleConfirmAndFix(true)}
                  >
                    Confirm Anyway
                  </Button>
                </div>
              </div>
            )}

            {/* Footer Action Bar */}
            <div className="flex flex-wrap items-center justify-between gap-2 px-5 py-3 border-t border-[var(--rl-border)] bg-[var(--rl-bg)] shrink-0">
              <div className="flex items-center gap-2">
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={s.loading || !s.currentDraft.text.trim() || s.activeRoadtaxPreset !== null}
                  title={
                    s.activeRoadtaxPreset !== null
                      ? "Roadtax presets are sent directly via Copy Text or Open in WhatsApp without overwriting your locked Quotation Teaser."
                      : undefined
                  }
                  icon={<FloppyDisk size={15} weight="bold" />}
                  onClick={() => {
                    s.setEditingTemplate(null);
                    s.setSaveDialogOpen(true);
                  }}
                >
                  Save as Template
                </Button>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={s.loading || !s.currentDraft.text.trim()}
                  icon={s.copied ? <Check size={15} weight="bold" className="text-emerald-600" /> : <Copy size={15} weight="bold" />}
                  onClick={s.handleCopyOnly}
                >
                  {s.copied ? "Copied!" : "Copy Text"}
                </Button>

                {s.whatsappTargets.length === 1 && (
                  <a
                    href={s.whatsappTargets[0].href}
                    target="_blank"
                    rel="noopener noreferrer"
                    onClick={() => {
                      if (tenureId) {
                        api(`/comparison/${tenureId}/touch-activity`, { method: "POST" }).catch(() => {});
                      }
                    }}
                    className="inline-flex min-h-[32px] items-center gap-1.5 rounded-[var(--rl-radius-sm)] border border-emerald-600 bg-emerald-600 px-3 text-[13px] font-semibold text-white hover:bg-emerald-700 transition-colors"
                  >
                    <WhatsappLogo size={15} weight="fill" />
                    Open in WhatsApp
                  </a>
                )}

                {s.whatsappTargets.length > 1 && (
                  <div className="relative" ref={waMenuRef}>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => s.setWaMenuOpen((v) => !v)}
                      icon={<WhatsappLogo size={15} weight="fill" className="text-emerald-600" />}
                    >
                      Open in WhatsApp
                    </Button>
                    {s.waMenuOpen && (
                      <div className="absolute right-0 bottom-10 z-20 w-56 rounded-lg border border-[var(--rl-border)] bg-white p-1 shadow-lg">
                        {s.whatsappTargets.map((t) => (
                          <a
                            key={t.label}
                            href={t.href}
                            target="_blank"
                            rel="noopener noreferrer"
                            onClick={() => {
                              s.setWaMenuOpen(false);
                              if (tenureId) {
                                api(`/comparison/${tenureId}/touch-activity`, { method: "POST" }).catch(() => {});
                              }
                            }}
                            className="block rounded-md px-2.5 py-2 text-[12px] font-medium text-[var(--rl-text-strong)] hover:bg-emerald-50"
                          >
                            {t.label}
                          </a>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                <Button
                  variant="primary"
                  size="sm"
                  loading={s.confirming}
                  disabled={s.loading || !s.currentDraft.text.trim() || s.activeRoadtaxPreset !== null}
                  title={
                    s.activeRoadtaxPreset !== null
                      ? "Roadtax presets are sent directly via Copy Text or Open in WhatsApp without overwriting your locked Quotation Teaser."
                      : undefined
                  }
                  icon={<CheckCircle size={15} weight="bold" />}
                  onClick={() => s.handleConfirmAndFix(false)}
                >
                  Confirm & Fix
                </Button>
              </div>
            </div>
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>

      {s.studio && (
        <SaveTemplateDialog
          open={s.saveDialogOpen}
          onOpenChange={s.setSaveDialogOpen}
          tenureId={tenureId}
          sampleText={s.currentDraft.text}
          selectedEntryIds={s.selectedEntryIds}
          options={s.options}
          allowedTokens={s.studio.allowed_tokens}
          editingTemplate={s.editingTemplate}
          onSaved={s.handleTemplateSaved}
        />
      )}
    </>
  );
}
