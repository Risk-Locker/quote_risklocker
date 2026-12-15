"use client";

import React, { useEffect, useState } from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import {
  CaretDown,
  CaretUp,
  FloppyDisk,
  SpinnerGap,
  WarningCircle,
  X,
} from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { Button } from "@/components/ui/button";
import type {
  AllowedTeaserToken,
  CompilePreviewResponse,
  TeaserOptions,
  TeaserTemplateQuoteScope,
  TeaserTemplateScope,
  WhatsAppTeaserTemplate,
} from "./types";

type SaveTemplateDialogProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  tenureId: string;
  sampleText: string;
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
  selectedEntryIds,
  options,
  allowedTokens,
  editingTemplate,
  onSaved,
}: SaveTemplateDialogProps) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [tplQuoteMode, setTplQuoteMode] = useState<TeaserTemplateQuoteScope>("both");
  const [scope, setScope] = useState<TeaserTemplateScope>("team");
  const [renderMode, setRenderMode] = useState<"hybrid" | "deterministic" | "ai_styled">("hybrid");
  const [isDefault, setIsDefault] = useState(false);
  const [templateBody, setTemplateBody] = useState("");
  const [entryBlockBody, setEntryBlockBody] = useState("");
  const [testPreview, setTestPreview] = useState("");

  const [compiling, setCompiling] = useState(false);
  const [saving, setSaving] = useState(false);
  const [previewing, setPreviewing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [activeField, setActiveField] = useState<"root" | "entry">("root");
  const [editingStyleConfig, setEditingStyleConfig] = useState<Partial<TeaserOptions> | null>(null);
  const [editingExampleOutput, setEditingExampleOutput] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
    setShowAdvanced(false);

    if (editingTemplate) {
      setName(editingTemplate.name);
      setDescription(editingTemplate.description || "");
      setTplQuoteMode(editingTemplate.quote_mode || "both");
      setScope(editingTemplate.scope);
      setRenderMode(editingTemplate.render_mode);
      setIsDefault(Boolean(editingTemplate.is_default_single || editingTemplate.is_default_multi));
      setTemplateBody(editingTemplate.template_body);
      setEntryBlockBody(editingTemplate.entry_block_body || "");
      setEditingStyleConfig(editingTemplate.style_config || {});
      setEditingExampleOutput(editingTemplate.example_output ?? null);
      setTestPreview(editingTemplate.example_output || "");
      return;
    }

    setName("");
    setDescription("");
    setTplQuoteMode("both");
    setScope("team");
    setRenderMode("hybrid");
    setIsDefault(false);
    setTemplateBody("");
    setEntryBlockBody("");
    setEditingStyleConfig(null);
    setEditingExampleOutput(null);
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
        if (res.style_summary) {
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
  }, [open, editingTemplate, tenureId]);

  // Live blueprint preview as user edits template body, repeating block, or inserts tokens
  useEffect(() => {
    if (!open || compiling || !tenureId || !templateBody.trim()) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      setPreviewing(true);
      api<{ preview_text: string }>(
        "/comparison/whatsapp-teaser-templates/preview-blueprint",
        {
          method: "POST",
          signal: controller.signal,
          body: JSON.stringify({
            tenure_id: tenureId,
            template_body: templateBody,
            entry_block_body: tplQuoteMode === "single" ? "" : entryBlockBody,
            selected_entry_ids: selectedEntryIds,
            options: editingTemplate ? editingStyleConfig ?? options : options,
          }),
        }
      )
        .then((res) => {
          if (res?.preview_text !== undefined) {
            setTestPreview(res.preview_text);
          }
        })
        .catch((err: unknown) => {
          if (err instanceof Error && err.name !== "AbortError") {
            // Keep last valid preview if live preview call fails
          }
        })
        .finally(() => {
          if (!controller.signal.aborted) {
            setPreviewing(false);
          }
        });
    }, 300);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, compiling, tenureId, templateBody, entryBlockBody, tplQuoteMode]);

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
        is_default_single: tplQuoteMode === "multi" ? false : isDefault,
        is_default_multi: tplQuoteMode === "single" ? false : isDefault,
        template_body: templateBody.trim(),
        entry_block_body: entryBlockBody.trim(),
        style_config: editingTemplate ? editingStyleConfig ?? options : options,
        example_output: editingTemplate
          ? testPreview.trim() || editingExampleOutput
          : sampleText.trim() || null,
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
        <DialogPrimitive.Content
          className={`fixed left-1/2 top-1/2 z-[75] w-[calc(100vw-2rem)] ${
            showAdvanced ? "max-w-4xl" : "max-w-xl"
          } max-h-[90vh] -translate-x-1/2 -translate-y-1/2 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] shadow-lift flex flex-col overflow-hidden transition-[max-width] duration-150`}
        >
          {/* Header */}
          <div className="flex items-center justify-between px-5 py-3.5 border-b border-[var(--rl-border)] bg-[var(--rl-bg)]">
            <div className="flex items-center gap-2">
              <FloppyDisk size={18} weight="bold" className="text-[var(--rl-red)]" />
              <DialogPrimitive.Title className="text-[16px] font-bold text-[var(--rl-text-strong)]">
                {editingTemplate ? "Edit Saved Template" : "Save Style as Template"}
              </DialogPrimitive.Title>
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
              Automatically adapts across all vehicle ledgers for both single quotations and multi-quote comparisons.
            </DialogPrimitive.Description>

            {error && (
              <div role="alert" className="flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-[12px] font-medium text-red-700">
                <WarningCircle size={16} weight="fill" className="shrink-0" />
                <span>{error}</span>
              </div>
            )}

            <div>
              <label className="block text-[12px] font-semibold text-[var(--rl-text-strong)] mb-1">
                Template Name *
              </label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                maxLength={80}
                placeholder="e.g. Warm BM Renewal or Clean Executive Style"
                className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-2 text-[13px] focus:outline-none focus:border-[var(--rl-black)]"
              />
            </div>

            <div className="flex flex-wrap items-center gap-5 rounded-lg bg-[var(--rl-bg)] border border-[var(--rl-border)] px-3.5 py-2.5 text-[12px]">
              <label className="inline-flex items-center gap-2 cursor-pointer font-medium text-[var(--rl-text-strong)]">
                <input
                  type="checkbox"
                  checked={scope === "team"}
                  onChange={(e) => setScope(e.target.checked ? "team" : "personal")}
                  className="rounded border-neutral-300"
                />
                Share with team
              </label>
              <label className="inline-flex items-center gap-2 cursor-pointer font-medium text-[var(--rl-text-strong)]">
                <input
                  type="checkbox"
                  checked={isDefault}
                  onChange={(e) => setIsDefault(e.target.checked)}
                  className="rounded border-neutral-300"
                />
                Set as default template
              </label>
            </div>

            {compiling ? (
              <div className="flex items-center justify-center gap-2 py-8 text-[13px] text-[var(--rl-text-muted)]">
                <SpinnerGap size={18} className="animate-spin text-[var(--rl-red)]" />
                <span>Preparing universal cross-ledger template...</span>
              </div>
            ) : (
              <>
                <div className="grid gap-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <label className="text-[12px] font-semibold text-[var(--rl-text-strong)]">
                      Live Preview on Current Vehicle
                    </label>
                    {previewing && (
                      <span className="inline-flex items-center gap-1 text-[11px] text-[var(--rl-text-muted)]">
                        <SpinnerGap size={12} className="animate-spin" />
                        Updating...
                      </span>
                    )}
                  </div>
                  <div className="rounded-lg border border-emerald-200 bg-emerald-50/40 p-3 text-[12px] whitespace-pre-wrap leading-relaxed text-[#111b21] max-h-56 overflow-y-auto">
                    {testPreview || sampleText || "Preview will appear here."}
                  </div>
                </div>

                {/* Collapsible Advanced Section */}
                <div className="rounded-lg border border-[var(--rl-border)] bg-white overflow-hidden">
                  <button
                    type="button"
                    onClick={() => setShowAdvanced((v) => !v)}
                    className="w-full flex items-center justify-between px-3 py-2 text-[12px] font-semibold text-[var(--rl-text-strong)] hover:bg-neutral-50"
                  >
                    <span>Advanced: Edit Blueprint & Tokens</span>
                    {showAdvanced ? <CaretUp size={14} weight="bold" /> : <CaretDown size={14} weight="bold" />}
                  </button>

                  {showAdvanced && (
                    <div className="p-3 border-t border-[var(--rl-border)] grid gap-3">
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-[12px]">
                        <div>
                          <label className="block text-[11px] font-semibold text-[var(--rl-text-muted)] mb-1">Applies To</label>
                          <select
                            value={tplQuoteMode}
                            onChange={(e) => setTplQuoteMode(e.target.value as TeaserTemplateQuoteScope)}
                            className="w-full rounded border border-[var(--rl-border)] bg-white px-2 py-1.5"
                          >
                            <option value="both">Both Single & Multi (Recommended)</option>
                            <option value="single">Single Quotation Only</option>
                            <option value="multi">Multiple Quotations Only</option>
                          </select>
                        </div>
                        <div>
                          <label className="block text-[11px] font-semibold text-[var(--rl-text-muted)] mb-1">Rendering Mode</label>
                          <select
                            value={renderMode}
                            onChange={(e) => setRenderMode(e.target.value as "hybrid" | "deterministic" | "ai_styled")}
                            className="w-full rounded border border-[var(--rl-border)] bg-white px-2 py-1.5"
                          >
                            <option value="hybrid">Instant Blueprint + AI Ready</option>
                            <option value="deterministic">Instant Blueprint Only</option>
                            <option value="ai_styled">Always AI Style-Matched</option>
                          </select>
                        </div>
                        <div>
                          <label className="block text-[11px] font-semibold text-[var(--rl-text-muted)] mb-1">Notes</label>
                          <input
                            type="text"
                            value={description}
                            onChange={(e) => setDescription(e.target.value)}
                            maxLength={240}
                            placeholder="Optional short note..."
                            className="w-full rounded border border-[var(--rl-border)] bg-white px-2 py-1.5"
                          />
                        </div>
                      </div>

                      <div>
                        <label className="block text-[11px] font-semibold text-[var(--rl-text-muted)] mb-1">
                          Main Blueprint
                        </label>
                        <textarea
                          rows={6}
                          value={templateBody}
                          onFocus={() => setActiveField("root")}
                          onChange={(e) => setTemplateBody(e.target.value)}
                          className="w-full rounded border border-[var(--rl-border)] bg-white p-2 font-mono text-[12px] focus:outline-none focus:border-[var(--rl-black)]"
                        />
                      </div>

                      {tplQuoteMode !== "single" && (
                        <div>
                          <label className="block text-[11px] font-semibold text-[var(--rl-text-muted)] mb-1">
                            Repeating Insurer Block (used at <code className="bg-black/5 px-1 rounded">{"{{entries_block}}"}</code>)
                          </label>
                          <textarea
                            rows={4}
                            value={entryBlockBody}
                            onFocus={() => setActiveField("entry")}
                            onChange={(e) => setEntryBlockBody(e.target.value)}
                            className="w-full rounded border border-[var(--rl-border)] bg-white p-2 font-mono text-[12px] focus:outline-none focus:border-[var(--rl-black)]"
                          />
                        </div>
                      )}

                      <div className="rounded border border-[var(--rl-border)] bg-[var(--rl-bg)] p-2">
                        <div className="text-[11px] font-semibold text-[var(--rl-text-muted)] mb-1">
                          Click a token to insert ({activeField === "entry" ? "Insurer Block" : "Main Blueprint"}):
                        </div>
                        <div className="flex flex-wrap gap-1 max-h-24 overflow-y-auto">
                          {allowedTokens.map((tok) => (
                            <button
                              key={tok.token}
                              type="button"
                              onClick={() => handleInsertToken(tok.token)}
                              title={`${tok.label} (${tok.scope})`}
                              className="rounded border border-[var(--rl-border)] bg-white px-1.5 py-0.5 font-mono text-[11px] hover:bg-neutral-100"
                            >
                              {`{{${tok.token}}}`}
                            </button>
                          ))}
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              </>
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
