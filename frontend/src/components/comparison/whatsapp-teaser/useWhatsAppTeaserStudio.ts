"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { normalizeWhatsAppHref } from "@/components/subagents/types";
import type {
  ConfirmedTeaserRecord,
  RoadtaxPresetKey,
  TeaserOptions,
  TeaserQuoteMode,
  TeaserRenderResult,
  TeaserStudioState,
  WhatsAppTeaserTemplate,
} from "./types";

export type TeaserDraftItem = {
  text: string;
  sourceMode: "deterministic" | "ai" | "manual_edit" | "saved_template";
  mathVerified: boolean;
  mathWarnings: string[];
  aiFallbackReason: string | null;
};

const EMPTY_DRAFT: TeaserDraftItem = {
  text: "",
  sourceMode: "deterministic",
  mathVerified: true,
  mathWarnings: [],
  aiFallbackReason: null,
};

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
  const [activeRoadtaxPreset, setActiveRoadtaxPreset] = useState<RoadtaxPresetKey | null>(null);
  const [options, setOptions] = useState<TeaserOptions>(DEFAULT_OPTIONS);

  const [isViewingConfirmed, setIsViewingConfirmed] = useState(false);
  const [previewMode, setPreviewMode] = useState<"bubble" | "edit">("bubble");
  const [currentDraft, setCurrentDraft] = useState<TeaserDraftItem>(EMPTY_DRAFT);
  const [undoStack, setUndoStack] = useState<TeaserDraftItem[]>([]);
  const [instruction, setInstruction] = useState("");
  const [copied, setCopied] = useState(false);
  const [waMenuOpen, setWaMenuOpen] = useState(false);

  const [saveDialogOpen, setSaveDialogOpen] = useState(false);
  const [editingTemplate, setEditingTemplate] = useState<WhatsAppTeaserTemplate | null>(null);
  const [deletingTemplateId, setDeletingTemplateId] = useState<string | null>(null);

  const requestSeqRef = useRef(0);
  const currentDraftRef = useRef<TeaserDraftItem>(EMPTY_DRAFT);
  const undoStackRef = useRef<TeaserDraftItem[]>([]);

  useEffect(() => {
    currentDraftRef.current = currentDraft;
  }, [currentDraft]);

  useEffect(() => {
    undoStackRef.current = undoStack;
  }, [undoStack]);

  const quoteMode: TeaserQuoteMode = selectedEntryIds.length === 1 ? "single" : "multi";
  const canUndo = undoStack.length > 0;

  const applyDraft = useCallback((nextItem: TeaserDraftItem, recordUndo: boolean) => {
    const prevItem = currentDraftRef.current;
    if (recordUndo && prevItem.text.trim() && prevItem.text !== nextItem.text) {
      setUndoStack((stack) => [...stack.slice(-2), prevItem]);
    }
    currentDraftRef.current = nextItem;
    setCurrentDraft(nextItem);
  }, []);

  const loadStudio = useCallback(async () => {
    if (!tenureId) return;
    requestSeqRef.current += 1;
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
      setActiveRoadtaxPreset(null);
      setOptions(initOpts);
      setIsViewingConfirmed(Boolean(res.confirmed && !initialSessionId));
      setInstruction("");
      setPreviewMode("bubble");
      setUndoStack([]);
      const initDraft: TeaserDraftItem = {
        text: init.teaser_text,
        sourceMode: init.source_mode,
        mathVerified: init.math_verified,
        mathWarnings: init.math_warnings || [],
        aiFallbackReason: init.ai_fallback_reason || null,
      };
      currentDraftRef.current = initDraft;
      setCurrentDraft(initDraft);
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

      const reqSeq = ++requestSeqRef.current;
      setRendering(true);
      setError(null);
      try {
        const prevTexts = params.regenerate
          ? [...undoStackRef.current.map((h) => h.text), currentDraftRef.current.text].filter(Boolean)
          : [];
        const res = await api<TeaserRenderResult>(`/comparison/${tenureId}/whatsapp-teaser/render`, {
          method: "POST",
          body: JSON.stringify({
            selected_entry_ids: effIds,
            template_id: params.templateId !== undefined ? params.templateId : activeTemplateId,
            builtin_style_id: params.builtinStyleId !== undefined ? params.builtinStyleId : activeBuiltinId,
            options: params.opts ?? options,
            use_ai: Boolean(params.useAi),
            instruction: params.customPrompt ?? "",
            current_draft: params.useAi || params.regenerate ? currentDraftRef.current.text : null,
            previous_variants: prevTexts,
            regenerate: Boolean(params.regenerate),
          }),
        });
        if (reqSeq !== requestSeqRef.current) return;

        setIsViewingConfirmed(false);
        applyDraft(
          {
            text: res.teaser_text,
            sourceMode: res.source_mode,
            mathVerified: res.math_verified,
            mathWarnings: res.math_warnings || [],
            aiFallbackReason: res.ai_fallback_reason || null,
          },
          true
        );
      } catch (err) {
        if (reqSeq !== requestSeqRef.current) return;
        setError(apiErrorMessage(err));
      } finally {
        if (reqSeq === requestSeqRef.current) {
          setRendering(false);
        }
      }
    },
    [tenureId, selectedEntryIds, activeTemplateId, activeBuiltinId, options, applyDraft]
  );

  const handleUndo = useCallback(() => {
    const stack = undoStackRef.current;
    if (stack.length === 0) return;
    const prev = stack[stack.length - 1];
    setUndoStack(stack.slice(0, -1));
    currentDraftRef.current = prev;
    setCurrentDraft(prev);
    setIsViewingConfirmed(false);
  }, []);

  const handleToggleEntry = (entryId: string) => {
    const exists = selectedEntryIds.includes(entryId);
    if (exists && selectedEntryIds.length === 1 && !activeRoadtaxPreset) return;
    setActiveRoadtaxPreset(null);
    const next = exists && selectedEntryIds.length > 1 ? selectedEntryIds.filter((id) => id !== entryId) : exists ? selectedEntryIds : [...selectedEntryIds, entryId];
    setSelectedEntryIds(next);
    runRender({ entryIds: next, useAi: false });
  };

  const handleSelectAllVisible = () => {
    if (!studio) return;
    setActiveRoadtaxPreset(null);
    const allIds = studio.entries.map((e) => e.id);
    setSelectedEntryIds(allIds);
    runRender({ entryIds: allIds, useAi: false });
  };

  const handleSelectRecommended = () => {
    if (!studio) return;
    const recIds = studio.entries.filter((e) => e.is_recommended).map((e) => e.id);
    if (recIds.length === 0) return;
    setActiveRoadtaxPreset(null);
    setSelectedEntryIds(recIds);
    runRender({ entryIds: recIds, useAi: false });
  };

  const handleSelectRoadtaxPreset = (key: RoadtaxPresetKey) => {
    const presetText = studio?.roadtax_presets?.[key];
    if (!presetText) return;
    setActiveRoadtaxPreset(key);
    setIsViewingConfirmed(false);
    applyDraft(
      {
        text: presetText,
        sourceMode: "deterministic",
        mathVerified: true,
        mathWarnings: [],
        aiFallbackReason: null,
      },
      true
    );
  };

  const handleSelectBuiltin = (styleId: TeaserOptions["format"]) => {
    setActiveRoadtaxPreset(null);
    const def = studio?.builtin_styles.find((s) => s.id === styleId)?.default_options || {};
    const nextOpts: TeaserOptions = { ...options, ...def, format: styleId };
    setActiveTemplateId(null);
    setActiveBuiltinId(styleId);
    setOptions(nextOpts);
    runRender({ templateId: null, builtinStyleId: styleId, opts: nextOpts, useAi: false });
  };

  const handleSelectSavedTemplate = (tpl: WhatsAppTeaserTemplate) => {
    setActiveRoadtaxPreset(null);
    const nextOpts: TeaserOptions = { ...options, ...(tpl.style_config || {}) };
    setActiveTemplateId(tpl.id);
    setOptions(nextOpts);
    runRender({ templateId: tpl.id, builtinStyleId: null, opts: nextOpts, useAi: tpl.render_mode === "ai_styled" });
  };

  const handleOptionChange = <K extends keyof TeaserOptions>(key: K, value: TeaserOptions[K]) => {
    setActiveRoadtaxPreset(null);
    const nextOpts = { ...options, [key]: value };
    setOptions(nextOpts);
    runRender({ opts: nextOpts, useAi: false });
  };

  const handleAiRewrite = (customInst?: string, patch?: Partial<TeaserOptions>) => {
    const effectiveInst = (customInst !== undefined ? customInst : instruction).trim();
    if (!effectiveInst && !patch) return;
    setActiveRoadtaxPreset(null);

    const nextOpts = patch ? { ...options, ...patch } : options;
    if (patch) {
      setOptions(nextOpts);
      if (patch.format && !activeTemplateId) {
        setActiveBuiltinId(patch.format);
      }
    }
    runRender({
      opts: nextOpts,
      builtinStyleId: patch?.format && !activeTemplateId ? patch.format : undefined,
      useAi: true,
      customPrompt: effectiveInst,
      regenerate: false,
    });
  };

  const handleRegenerate = () => {
    setActiveRoadtaxPreset(null);
    runRender({ useAi: true, customPrompt: instruction.trim(), regenerate: true });
  };

  const handleGenerateNewFromLocked = () => {
    setIsViewingConfirmed(false);
    runRender({ useAi: true, regenerate: true });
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
    const draft = currentDraftRef.current;
    if (!tenureId || !draft.text.trim()) return;
    setConfirming(true);
    setError(null);
    try {
      const confirmed = await api<ConfirmedTeaserRecord>(`/comparison/${tenureId}/whatsapp-teaser/confirm`, {
        method: "POST",
        body: JSON.stringify({
          teaser_text: draft.text,
          selected_entry_ids: selectedEntryIds,
          template_id: activeTemplateId,
          builtin_style_id: activeTemplateId ? null : activeBuiltinId,
          options,
          source_mode: draft.sourceMode,
        }),
      });
      await navigator.clipboard.writeText(confirmed.teaser_text).catch(() => {});
      setCopied(true);
      setTimeout(() => setCopied(false), 2500);
      setStudio((prev) => (prev ? { ...prev, confirmed } : prev));
      // Remove all old draft versions so only this 1 confirmed teaser remains
      setUndoStack([]);
      const lockedDraft: TeaserDraftItem = {
        text: confirmed.teaser_text,
        sourceMode: confirmed.source_mode,
        mathVerified: draft.mathVerified,
        mathWarnings: draft.mathWarnings,
        aiFallbackReason: null,
      };
      currentDraftRef.current = lockedDraft;
      setCurrentDraft(lockedDraft);
      setIsViewingConfirmed(true);
      onConfirmedChange?.(confirmed);
      onNotify?.("success", "Teaser Confirmed & Copied", "Locked for this comparison and old drafts cleared.");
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

  const handleTemplateSaved = (savedTpl: WhatsAppTeaserTemplate) => {
    setStudio((prev) => {
      if (!prev) return prev;
      const exists = prev.templates.some((t) => t.id === savedTpl.id);
      const cleared = prev.templates.map((t) => ({
        ...t,
        is_default_single: savedTpl.is_default_single && t.scope === savedTpl.scope && t.id !== savedTpl.id ? false : t.is_default_single,
        is_default_multi: savedTpl.is_default_multi && t.scope === savedTpl.scope && t.id !== savedTpl.id ? false : t.is_default_multi,
      }));
      const updatedList = exists
        ? cleared.map((t) => (t.id === savedTpl.id ? savedTpl : t))
        : [savedTpl, ...cleared];
      return { ...prev, templates: updatedList };
    });
    setActiveTemplateId(savedTpl.id);
    const nextOpts: TeaserOptions = { ...options, ...(savedTpl.style_config || {}) };
    setOptions(nextOpts);
    runRender({
      templateId: savedTpl.id,
      builtinStyleId: null,
      opts: nextOpts,
      useAi: savedTpl.render_mode === "ai_styled",
    });
    onNotify?.("success", "Template Saved", `"${savedTpl.name}" works for both single & multi quotes across all ledgers.`);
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
    const cur = currentDraftRef.current;
    const recordUndo = cur.sourceMode !== "manual_edit";
    applyDraft(
      {
        text: nextText,
        sourceMode: "manual_edit",
        mathVerified: true,
        mathWarnings: [],
        aiFallbackReason: null,
      },
      recordUndo
    );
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
    activeBuiltinId,
    activeRoadtaxPreset,
    options,
    isViewingConfirmed,
    previewMode,
    setPreviewMode,
    currentDraft,
    canUndo,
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
    handleUndo,
    handleToggleEntry,
    handleSelectAllVisible,
    handleSelectRecommended,
    handleSelectRoadtaxPreset,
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
    handleTemplateSaved,
    handleManualEditChange,
  };
}
