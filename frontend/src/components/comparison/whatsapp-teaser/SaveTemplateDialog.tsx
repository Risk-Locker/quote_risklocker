"use client";

import React, { useEffect, useState } from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import {
  FloppyDisk,
  Sparkle,
  SpinnerGap,
  WarningCircle,
  X,
} from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import type {
  AllowedTeaserToken,
  CompilePreviewResponse,
  TeaserOptions,
  TeaserQuoteMode,
  TeaserTemplateQuoteScope,
  TeaserTemplateScope,
  WhatsAppTeaserTemplate,
} from "./types";

type SaveTemplateDialogProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  tenureId: string;
  sampleText: string;
  quoteMode: TeaserQuoteMode;
  selectedEntryIds: string[];
  options: TeaserOptions;
  allowedTokens: AllowedTeaserToken[];
  editingTemplate?: WhatsAppTeaserTemplate | null;
  onSaved: (tpl: WhatsAppTeaserTemplate) => void;
};

export function SaveTemplateDialog({
  open,
  onOpenChange,
  tenureId,
  sampleText,
  quoteMode,
  selectedEntryIds,
  options,
  allowedTokens,
  editingTemplate,
  onSaved,
}: SaveTemplateDialogProps) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [tplQuoteMode, setTplQuoteMode] = useState<TeaserTemplateQuoteScope>(quoteMode);
  const [scope, setScope] = useState<TeaserTemplateScope>("team");
  const [renderMode, setRenderMode] = useState<"hybrid" | "deterministic" | "ai_styled">("hybrid");
  const [isDefaultSingle, setIsDefaultSingle] = useState(false);
  const [isDefaultMulti, setIsDefaultMulti] = useState(false);
  const [templateBody, setTemplateBody] = useState("");
  const [entryBlockBody, setEntryBlockBody] = useState("");
  const [testPreview, setTestPreview] = useState("");
  const [usedAiCompile, setUsedAiCompile] = useState(false);

  const [compiling, setCompiling] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeField, setActiveField] = useState<"root" | "entry">("root");

  useEffect(() => {
    if (!open) return;
    setError(null);

    if (editingTemplate) {
      setName(editingTemplate.name);
      setDescription(editingTemplate.description || "");
      setTplQuoteMode(editingTemplate.quote_mode);
      setScope(editingTemplate.scope);
      setRenderMode(editingTemplate.render_mode);
      setIsDefaultSingle(editingTemplate.is_default_single);
      setIsDefaultMulti(editingTemplate.is_default_multi);
      setTemplateBody(editingTemplate.template_body);
      setEntryBlockBody(editingTemplate.entry_block_body || "");
      setTestPreview(editingTemplate.example_output || "");
      setUsedAiCompile(false);
      return;
    }

    setName("");
    setDescription("");
    setTplQuoteMode(quoteMode);
    setScope("team");
    setRenderMode("hybrid");
    setIsDefaultSingle(false);
    setIsDefaultMulti(false);
    setTemplateBody("");
    setEntryBlockBody("");
    setTestPreview("");

    let cancelled = false;
    setCompiling(true);
    api<CompilePreviewResponse>("/comparison/whatsapp-teaser-templates/compile-preview", {
      method: "POST",
      body: JSON.stringify({
        tenure_id: tenureId,
        sample_text: sampleText,
        selected_entry_ids: selectedEntryIds,
        options,
      }),
    })
      .then((res) => {
        if (cancelled) return;
        setTemplateBody(res.template_body);
        setEntryBlockBody(res.entry_block_body || "");
        setTestPreview(res.test_rendered_preview || sampleText);
        setUsedAiCompile(res.used_ai);
        if (!description && res.style_summary) {
          setDescription(res.style_summary);
        }
      })
      .catch((err) => {
        if (cancelled) return;
        setError(apiErrorMessage(err));
        setTemplateBody(sampleText);
        setTestPreview(sampleText);
      })
      .finally(() => {
        if (!cancelled) setCompiling(false);
      });

    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, editingTemplate, tenureId, sampleText, quoteMode, selectedEntryIds, options]);

  const handleInsertToken = (token: string) => {
    const snippet = `{{${token}}}`;
    if (activeField === "entry") {
      setEntryBlockBody((prev) => (prev ? `${prev}${prev.endsWith(" ") || prev.endsWith("\n") ? "" : " "}${snippet}` : snippet));
    } else {
      setTemplateBody((prev) => (prev ? `${prev}${prev.endsWith(" ") || prev.endsWith("\n") ? "" : " "}${snippet}` : snippet));
    }
  };

  const handleSave = async () => {
    const trimmedName = name.trim();
    if (!trimmedName) {
      setError("Please enter a template name.");
      return;
    }
    if (!templateBody.trim()) {
      setError("Template body cannot be empty.");
      return;
    }

    setError(null);
    setSaving(true);
    try {
      const body = {
        name: trimmedName,
        description: description.trim() || null,
        quote_mode: tplQuoteMode,
        scope,
        render_mode: renderMode,
        is_default_single: tplQuoteMode === "multi" ? false : isDefaultSingle,
        is_default_multi: tplQuoteMode === "single" ? false : isDefaultMulti,
        template_body: templateBody.trim(),
        entry_block_body: entryBlockBody.trim(),
        style_config: options,
        example_output: sampleText.trim() || editingTemplate?.example_output || null,
      };

      const saved = editingTemplate
        ? await api<WhatsAppTeaserTemplate>(`/comparison/whatsapp-teaser-templates/${editingTemplate.id}`, {
            method: "PUT",
            body: JSON.stringify(body),
          })
        : await api<WhatsAppTeaserTemplate>("/comparison/whatsapp-teaser-templates", {
            method: "POST",
            body: JSON.stringify(body),
          });

      onSaved(saved);
      onOpenChange(false);
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-[70] bg-black/50 animate-fade-in" />
        <DialogPrimitive.Content className="fixed left-1/2 top-1/2 z-[75] w-[calc(100vw-2rem)] max-w-4xl max-h-[90vh] -translate-x-1/2 -translate-y-1/2 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] shadow-lift flex flex-col overflow-hidden">
          {/* Header */}
          <div className="flex items-center justify-between px-5 py-3.5 border-b border-[var(--rl-border)] bg-[var(--rl-bg)]">
            <div className="flex items-center gap-2.5">
              <FloppyDisk size={18} weight="bold" className="text-[var(--rl-red)]" />
              <DialogPrimitive.Title className="text-[16px] font-bold text-[var(--rl-text-strong)]">
                {editingTemplate ? "Edit Cross-Ledger Teaser Template" : "Save Style as Cross-Ledger Template"}
              </DialogPrimitive.Title>
              {usedAiCompile && (
                <Badge variant="success" className="text-[11px] min-h-[22px]">
                  <Sparkle size={12} weight="fill" className="mr-1" /> Auto-Parameterized
                </Badge>
              )}
            </div>
            <DialogPrimitive.Close asChild>
              <button
                type="button"
                className="rounded p-1 text-[var(--rl-text-muted)] hover:bg-black/5"
                aria-label="Close"
              >
                <X size={16} weight="bold" />
              </button>
            </DialogPrimitive.Close>
          </div>

          {/* Body */}
          <div className="flex-1 overflow-y-auto p-5 grid gap-4">
            <DialogPrimitive.Description className="text-[12px] text-[var(--rl-text-muted)]">
              Variables like <code className="bg-black/5 px-1 rounded">{"{{plate}}"}</code>,{" "}
              <code className="bg-black/5 px-1 rounded">{"{{customer_name}}"}</code>, and{" "}
              <code className="bg-black/5 px-1 rounded">{"{{final_payable}}"}</code> automatically adapt across all vehicle ledgers with exact Decimal math.
            </DialogPrimitive.Description>

            {error && (
              <div role="alert" className="flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-[12px] font-medium text-red-700">
                <WarningCircle size={16} weight="fill" className="shrink-0" />
                <span>{error}</span>
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
              <div>
                <label className="block text-[12px] font-semibold text-[var(--rl-text-strong)] mb-1">
                  Template Name *
                </label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  maxLength={80}
                  placeholder="e.g. Warm BM Single Renewal"
                  className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-[13px] focus:outline-none focus:border-[var(--rl-black)]"
                />
              </div>

              <div>
                <label className="block text-[12px] font-semibold text-[var(--rl-text-strong)] mb-1">
                  Short Description
                </label>
                <input
                  type="text"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  maxLength={240}
                  placeholder="When to use this style..."
                  className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-[13px] focus:outline-none focus:border-[var(--rl-black)]"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-3.5">
              <div>
                <label className="block text-[12px] font-semibold text-[var(--rl-text-strong)] mb-1">
                  Applies To
                </label>
                <select
                  value={tplQuoteMode}
                  onChange={(e) => setTplQuoteMode(e.target.value as TeaserTemplateQuoteScope)}
                  className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-[13px]"
                >
                  <option value="single">Single Quotation Only</option>
                  <option value="multi">Multiple Quotations Only</option>
                  <option value="both">Both Single & Multiple</option>
                </select>
              </div>

              <div>
                <label className="block text-[12px] font-semibold text-[var(--rl-text-strong)] mb-1">
                  Visibility Scope
                </label>
                <select
                  value={scope}
                  onChange={(e) => setScope(e.target.value as TeaserTemplateScope)}
                  className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-[13px]"
                >
                  <option value="team">Team Shared (All Staff)</option>
                  <option value="personal">Personal (Only Me)</option>
                </select>
              </div>

              <div>
                <label className="block text-[12px] font-semibold text-[var(--rl-text-strong)] mb-1">
                  Future Rendering Mode
                </label>
                <select
                  value={renderMode}
                  onChange={(e) => setRenderMode(e.target.value as "hybrid" | "deterministic" | "ai_styled")}
                  className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-[13px]"
                >
                  <option value="hybrid">Instant Blueprint + AI Rewrite Ready</option>
                  <option value="deterministic">Instant Blueprint Only (0ms)</option>
                  <option value="ai_styled">Always AI Style-Matched</option>
                </select>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-5 rounded-lg bg-[var(--rl-bg)] border border-[var(--rl-border)] px-3.5 py-2.5 text-[12px]">
              {tplQuoteMode !== "multi" && (
                <label className="inline-flex items-center gap-2 cursor-pointer font-medium text-[var(--rl-text-strong)]">
                  <input
                    type="checkbox"
                    checked={isDefaultSingle}
                    onChange={(e) => setIsDefaultSingle(e.target.checked)}
                    className="rounded border-neutral-300"
                  />
                  Set as Default for Single-Quote comparisons
                </label>
              )}
              {tplQuoteMode !== "single" && (
                <label className="inline-flex items-center gap-2 cursor-pointer font-medium text-[var(--rl-text-strong)]">
                  <input
                    type="checkbox"
                    checked={isDefaultMulti}
                    onChange={(e) => setIsDefaultMulti(e.target.checked)}
                    className="rounded border-neutral-300"
                  />
                  Set as Default for Multi-Quote comparisons
                </label>
              )}
            </div>

            {compiling ? (
              <div className="flex items-center justify-center gap-2 py-10 text-[13px] text-[var(--rl-text-muted)]">
                <SpinnerGap size={18} className="animate-spin text-[var(--rl-red)]" />
                <span>Converting liked message into reusable cross-ledger tokens...</span>
              </div>
            ) : (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <div className="grid gap-3 content-start">
                  <div>
                    <div className="flex items-center justify-between mb-1">
                      <label className="text-[12px] font-semibold text-[var(--rl-text-strong)]">
                        Main Template Blueprint
                      </label>
                      <span className="text-[11px] text-[var(--rl-text-muted)]">
                        Click tokens below to insert
                      </span>
                    </div>
                    <textarea
                      rows={8}
                      value={templateBody}
                      onFocus={() => setActiveField("root")}
                      onChange={(e) => setTemplateBody(e.target.value)}
                      className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-2.5 font-mono text-[12px] leading-relaxed focus:outline-none focus:border-[var(--rl-black)]"
                    />
                  </div>

                  {tplQuoteMode !== "single" && (
                    <div>
                      <label className="block text-[12px] font-semibold text-[var(--rl-text-strong)] mb-1">
                        Repeating Insurer Block (used at <code className="bg-black/5 px-1 rounded">{"{{entries_block}}"}</code>)
                      </label>
                      <textarea
                        rows={5}
                        value={entryBlockBody}
                        onFocus={() => setActiveField("entry")}
                        onChange={(e) => setEntryBlockBody(e.target.value)}
                        placeholder="Optional: repeating block for each insurer in multi-quote mode"
                        className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-2.5 font-mono text-[12px] leading-relaxed focus:outline-none focus:border-[var(--rl-black)]"
                      />
                    </div>
                  )}

                  <div className="rounded-lg border border-[var(--rl-border)] bg-[var(--rl-bg)] p-2.5">
                    <div className="text-[11px] font-semibold text-[var(--rl-text-muted)] mb-1.5">
                      Available Cross-Ledger Tokens ({activeField === "entry" ? "inserting into Insurer Block" : "inserting into Main Template"}):
                    </div>
                    <div className="flex flex-wrap gap-1 max-h-28 overflow-y-auto">
                      {allowedTokens.map((tok) => (
                        <button
                          key={tok.token}
                          type="button"
                          onClick={() => handleInsertToken(tok.token)}
                          title={`${tok.label} (${tok.scope})`}
                          className="rounded border border-[var(--rl-border)] bg-white px-1.5 py-0.5 font-mono text-[11px] text-[var(--rl-text-strong)] hover:bg-neutral-100"
                        >
                          {`{{${tok.token}}}`}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>

                <div className="grid gap-2 content-start">
                  <label className="text-[12px] font-semibold text-[var(--rl-text-strong)]">
                    Live Verification on Current Vehicle
                  </label>
                  <div className="rounded-lg border border-emerald-200 bg-emerald-50/40 p-3 text-[12px] whitespace-pre-wrap leading-relaxed text-[#111b21] min-h-[260px] max-h-[360px] overflow-y-auto">
                    {testPreview || "Preview will appear here."}
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Footer */}
          <div className="flex items-center justify-end gap-2 px-5 py-3 border-t border-[var(--rl-border)] bg-[var(--rl-bg)]">
            <Button variant="secondary" size="sm" onClick={() => onOpenChange(false)} disabled={saving}>
              Cancel
            </Button>
            <Button
              variant="primary"
              size="sm"
              loading={saving}
              disabled={compiling}
              icon={<FloppyDisk size={15} weight="bold" />}
              onClick={handleSave}
            >
              {editingTemplate ? "Update Template" : "Save Template"}
            </Button>
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
