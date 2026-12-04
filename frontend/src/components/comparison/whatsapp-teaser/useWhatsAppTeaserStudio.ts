"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { normalizeWhatsAppHref } from "@/components/subagents/types";
import type { DraftHistoryItem } from "./TeaserPreviewPane";
import type {
  ConfirmedTeaserRecord,
  TeaserOptions,
  TeaserQuoteMode,
  TeaserRenderResult,
  TeaserStudioState,
  WhatsAppTeaserTemplate,
} from "./types";

const DEFAULT_OPTIONS: TeaserOptions = {
  format: "executive_points",
  tone: "professional",
  audience: "client",
  language: "en",
  emoji_level: "clean",
  roadtax_mode: "auto",
  discount_mode: "show_savings",
  include_perils: false,
  include_specs: true,
  include_yoy: true,
  include_recommendation: true,
  cta_mode: "ask_preference",
  custom_instruction: "",
};

type UseWhatsAppTeaserStudioArgs = {
  open: boolean;
  tenureId: string;
  initialSessionId?: string | null;
  defaultCtaMode?: TeaserOptions["cta_mode"];
  onConfirmedChange?: (confirmed: ConfirmedTeaserRecord | null) => void;
  onNotify?: (type: "success" | "error", title: string, message: string) => void;
};

export function useWhatsAppTeaserStudio({
  open,
  tenureId,
  initialSessionId = null,
  defaultCtaMode,
  onConfirmedChange,
  onNotify,
}: UseWhatsAppTeaserStudioArgs) {
  const [studio, setStudio] = useState<TeaserStudioState | null>(null);
  const [loading, setLoading] = useState(false);
  const [rendering, setRendering] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [selectedEntryIds, setSelectedEntryIds] = useState<string[]>([]);
  const [activeTemplateId, setActiveTemplateId] = useState<string | null>(null);
  const [activeBuiltinId, setActiveBuiltinId] = useState<TeaserOptions["format"]>("executive_points");
  const [options, setOptions] = useState<TeaserOptions>(DEFAULT_OPTIONS);

  const [isViewingConfirmed, setIsViewingConfirmed] = useState(false);
  const [previewMode, setPreviewMode] = useState<"bubble" | "edit">("bubble");
  const [history, setHistory] = useState<DraftHistoryItem[]>([]);
  const [historyIdx, setHistoryIdx] = useState(0);
  const [instruction, setInstruction] = useState("");
  const [copied, setCopied] = useState(false);
  const [waMenuOpen, setWaMenuOpen] = useState(false);

  const [saveDialogOpen, setSaveDialogOpen] = useState(false);
  const [editingTemplate, setEditingTemplate] = useState<WhatsAppTeaserTemplate | null>(null);
  const [deletingTemplateId, setDeletingTemplateId] = useState<string | null>(null);

  const currentDraft: DraftHistoryItem = history[historyIdx] || {
    text: "",
    sourceMode: "deterministic",
    mathVerified: true,
    mathWarnings: [],
    aiFallbackReason: null,
  };

  const quoteMode: TeaserQuoteMode = selectedEntryIds.length === 1 ? "single" : "multi";

  const pushHistory = useCallback((item: DraftHistoryItem) => {
    setHistory((prev) => {
      const next = [...prev.slice(0, 14), item];
      setHistoryIdx(next.length - 1);
      return next;
    });
  }, []);

  const loadStudio = useCallback(async () => {
    if (!tenureId) return;
    setLoading(true);
    setError(null);
    try {
      const q = initialSessionId ? `?session_id=${encodeURIComponent(initialSessionId)}` : "";
      const res = await api<TeaserStudioState>(`/comparison/${tenureId}/whatsapp-teaser/state${q}`);
      setStudio(res);

      const init = res.initial_render;
      const initOpts = {
        ...DEFAULT_OPTIONS,
        ...(init.options || {}),
        ...(defaultCtaMode && !res.confirmed ? { cta_mode: defaultCtaMode } : {}),
      };
      setSelectedEntryIds(init.selected_entry_ids || res.entries.map((e) => e.id));
      setActiveTemplateId(init.template_id);
      setActiveBuiltinId((init.builtin_style_id as TeaserOptions["format"]) || initOpts.format || "executive_points");
      setOptions(initOpts);
      setIsViewingConfirmed(Boolean(res.confirmed && !initialSessionId));
      setInstruction("");
      setPreviewMode("bubble");
      setHistory([
        {
          text: init.teaser_text,
          sourceMode: init.source_mode,
          mathVerified: init.math_verified,
          mathWarnings: init.math_warnings || [],
          aiFallbackReason: init.ai_fallback_reason || null,
        },
      ]);
      setHistoryIdx(0);
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [tenureId, initialSessionId, defaultCtaMode]);

  useEffect(() => {
    if (open) {
      loadStudio();
    }
  }, [open, loadStudio]);

  const runRender = useCallback(
    async (params: {
      entryIds?: string[];
      templateId?: string | null;
      builtinStyleId?: string | null;
      opts?: TeaserOptions;
      useAi?: boolean;
      customPrompt?: string;
      regenerate?: boolean;
    }) => {
      if (!tenureId) return;
      const effIds = params.entryIds ?? selectedEntryIds;
      if (effIds.length === 0) return;

      setRendering(true);
      setError(null);
      try {
        const res = await api<TeaserRenderResult>(`/comparison/${tenureId}/whatsapp-teaser/render`, {
          method: "POST",
          body: JSON.stringify({
            selected_entry_ids: effIds,
            template_id: params.templateId !== undefined ? params.templateId : activeTemplateId,
            builtin_style_id: params.builtinStyleId !== undefined ? params.builtinStyleId : activeBuiltinId,
            options: params.opts ?? options,
            use_ai: Boolean(params.useAi),
            instruction: params.customPrompt ?? "",
            current_draft: params.useAi || params.regenerate ? currentDraft.text : null,
            previous_variants: params.regenerate ? history.map((h) => h.text) : [],
            regenerate: Boolean(params.regenerate),
          }),
        });
        setIsViewingConfirmed(false);
        pushHistory({
          text: res.teaser_text,
          sourceMode: res.source_mode,
          mathVerified: res.math_verified,
          mathWarnings: res.math_warnings || [],
          aiFallbackReason: res.ai_fallback_reason || null,
        });
      } catch (err) {
        setError(apiErrorMessage(err));
      } finally {
        setRendering(false);
      }
    },
    [tenureId, selectedEntryIds, activeTemplateId, activeBuiltinId, options, currentDraft.text, history, pushHistory]
  );

  const handleToggleEntry = (entryId: string) => {
    const exists = selectedEntryIds.includes(entryId);
    if (exists && selectedEntryIds.length === 1) return;
    const next = exists ? selectedEntryIds.filter((id) => id !== entryId) : [...selectedEntryIds, entryId];
    setSelectedEntryIds(next);
    runRender({ entryIds: next, useAi: false });
  };

  const handleSelectAllVisible = () => {
    if (!studio) return;
    const allIds = studio.entries.map((e) => e.id);
    setSelectedEntryIds(allIds);
    runRender({ entryIds: allIds, useAi: false });
  };

  const handleSelectRecommended = () => {
    if (!studio) return;
    const recIds = studio.entries.filter((e) => e.is_recommended).map((e) => e.id);
    if (recIds.length === 0) return;
    setSelectedEntryIds(recIds);
    runRender({ entryIds: recIds, useAi: false });
  };

  const handleSelectBuiltin = (styleId: TeaserOptions["format"]) => {
    const def = studio?.builtin_styles.find((s) => s.id === styleId)?.default_options || {};
    const nextOpts: TeaserOptions = { ...options, ...def, format: styleId };
    setActiveTemplateId(null);
    setActiveBuiltinId(styleId);
    setOptions(nextOpts);
    runRender({ templateId: null, builtinStyleId: styleId, opts: nextOpts, useAi: false });
  };

  const handleSelectSavedTemplate = (tpl: WhatsAppTeaserTemplate) => {
    const nextOpts: TeaserOptions = { ...options, ...(tpl.style_config || {}) };
    setActiveTemplateId(tpl.id);
    setOptions(nextOpts);
    runRender({ templateId: tpl.id, builtinStyleId: null, opts: nextOpts, useAi: tpl.render_mode === "ai_styled" });
  };

  const handleOptionChange = <K extends keyof TeaserOptions>(key: K, value: TeaserOptions[K]) => {
    const nextOpts = { ...options, [key]: value };
    setOptions(nextOpts);
    runRender({ opts: nextOpts, useAi: false });
  };

  const handleAiRewrite = (customInst?: string, patch?: Partial<TeaserOptions>) => {
    const nextOpts = patch ? { ...options, ...patch } : options;
    if (patch) setOptions(nextOpts);
    const effectiveInst = (customInst !== undefined ? customInst : instruction).trim();
    runRender({ opts: nextOpts, useAi: true, customPrompt: effectiveInst, regenerate: false });
  };

  const handleRegenerate = () => {
    runRender({ useAi: true, customPrompt: instruction.trim(), regenerate: true });
  };

  const handleGenerateNewFromLocked = () => {
    setIsViewingConfirmed(false);
    runRender({ useAi: false });
  };

  const handleUnlockConfirmed = async () => {
    if (!tenureId) return;
    setConfirming(true);
    setError(null);
    try {
      await api(`/comparison/${tenureId}/whatsapp-teaser/confirm`, { method: "DELETE" });
      setStudio((prev) => (prev ? { ...prev, confirmed: null } : prev));
      setIsViewingConfirmed(false);
      onConfirmedChange?.(null);
      runRender({ useAi: false });
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setConfirming(false);
    }
  };

  const handleConfirmAndFix = async () => {
    if (!tenureId || !currentDraft.text.trim()) return;
    setConfirming(true);
    setError(null);
    try {
      const confirmed = await api<ConfirmedTeaserRecord>(`/comparison/${tenureId}/whatsapp-teaser/confirm`, {
        method: "POST",
        body: JSON.stringify({
          teaser_text: currentDraft.text,
          selected_entry_ids: selectedEntryIds,
          template_id: activeTemplateId,
          builtin_style_id: activeTemplateId ? null : activeBuiltinId,
          options,
          source_mode: currentDraft.sourceMode,
        }),
      });
      await navigator.clipboard.writeText(confirmed.teaser_text).catch(() => {});
      setCopied(true);
      setTimeout(() => setCopied(false), 2500);
      setStudio((prev) => (prev ? { ...prev, confirmed } : prev));
      setIsViewingConfirmed(true);
      onConfirmedChange?.(confirmed);
      onNotify?.("success", "Teaser Confirmed & Copied", "Locked for this comparison and copied to clipboard.");
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setConfirming(false);
    }
  };

  const handleCopyOnly = async () => {
    if (!currentDraft.text.trim()) return;
    try {
      await navigator.clipboard.writeText(currentDraft.text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2500);
      if (tenureId) {
        api(`/comparison/${tenureId}/touch-activity`, { method: "POST" }).catch(() => {});
      }
    } catch (err) {
      setError(apiErrorMessage(err));
    }
  };

  const handleDeleteTemplate = async (tplId: string) => {
    setDeletingTemplateId(tplId);
    setError(null);
    try {
      await api(`/comparison/whatsapp-teaser-templates/${tplId}`, { method: "DELETE" });
      setStudio((prev) =>
        prev ? { ...prev, templates: prev.templates.filter((t) => t.id !== tplId) } : prev
      );
      if (activeTemplateId === tplId) {
        setActiveTemplateId(null);
        runRender({ templateId: null, builtinStyleId: activeBuiltinId, useAi: false });
      }
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setDeletingTemplateId(null);
    }
  };

  const whatsappTargets = useMemo(() => {
    if (!studio) return [];
    const list: Array<{ label: string; href: string }> = [];
    const subHref = normalizeWhatsAppHref(studio.whatsapp_contacts.subagent_whatsapp);
    if (subHref) {
      list.push({
        label: `Subagent: ${studio.whatsapp_contacts.subagent_name || "Assigned Subagent"}`,
        href: `${subHref}?text=${encodeURIComponent(currentDraft.text)}`,
      });
    }
    const cliHref = normalizeWhatsAppHref(studio.whatsapp_contacts.client_phone);
    if (cliHref) {
      list.push({
        label: `Client: ${studio.whatsapp_contacts.client_name || "Customer"}`,
        href: `${cliHref}?text=${encodeURIComponent(currentDraft.text)}`,
      });
    }
    return list;
  }, [studio, currentDraft.text]);

  const handleManualEditChange = (nextText: string) => {
    setIsViewingConfirmed(false);
    setHistory((prev) => {
      const cur = prev[historyIdx];
      if (cur && cur.sourceMode === "manual_edit") {
        const clone = [...prev];
        clone[historyIdx] = { ...cur, text: nextText };
        return clone;
      }
      const next = [
        ...prev.slice(0, 14),
        {
          text: nextText,
          sourceMode: "manual_edit" as const,
          mathVerified: true,
          mathWarnings: [],
          aiFallbackReason: null,
        },
      ];
      setHistoryIdx(next.length - 1);
      return next;
    });
  };

  return {
    studio,
    setStudio,
    loading,
    rendering,
    confirming,
    error,
    selectedEntryIds,
    activeTemplateId,
    setActiveTemplateId,
    activeBuiltinId,
    options,
    isViewingConfirmed,
    previewMode,
    setPreviewMode,
    history,
    historyIdx,
    setHistoryIdx,
    currentDraft,
    quoteMode,
    instruction,
    setInstruction,
    copied,
    waMenuOpen,
    setWaMenuOpen,
    saveDialogOpen,
    setSaveDialogOpen,
    editingTemplate,
    setEditingTemplate,
    deletingTemplateId,
    whatsappTargets,
    handleToggleEntry,
    handleSelectAllVisible,
    handleSelectRecommended,
    handleSelectBuiltin,
    handleSelectSavedTemplate,
    handleOptionChange,
    handleAiRewrite,
    handleRegenerate,
    handleGenerateNewFromLocked,
    handleUnlockConfirmed,
    handleConfirmAndFix,
    handleCopyOnly,
    handleDeleteTemplate,
    handleManualEditChange,
  };
}
