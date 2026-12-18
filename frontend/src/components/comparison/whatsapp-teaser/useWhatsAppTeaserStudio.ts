"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { normalizeWhatsAppHref } from "@/components/subagents/types";
import type {
  ConfirmedTeaserRecord,
  RoadtaxPresetKey,
  TeaserOptions,
  TeaserPricingPrecision,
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

export type TeaserUndoSnapshot = {
  draft: TeaserDraftItem;
  activeRoadtaxPreset: RoadtaxPresetKey | null;
  selectedEntryIds: string[];
  activeTemplateId: string | null;
  activeBuiltinId: TeaserOptions["format"];
  options: TeaserOptions;
};

export type QuickChipPayload = {
  label: string;
  instruction: string;
  patch?: Partial<TeaserOptions>;
  deterministicOnly?: boolean;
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
  include_no_perils: false,
  include_specs: true,
  include_yoy: true,
  include_recommendation: true,
  cta_mode: "ask_preference",
  pricing_precision: "exact",
  custom_instruction: "",
};

type UseWhatsAppTeaserStudioArgs = {
  open: boolean;
  tenureId: string;
  initialSessionId?: string | null;
  defaultCtaMode?: TeaserOptions["cta_mode"];
  pricingPrecision?: TeaserPricingPrecision;
  onConfirmedChange?: (confirmed: ConfirmedTeaserRecord | null) => void;
  onNotify?: (type: "success" | "error", title: string, message: string) => void;
};

export function useWhatsAppTeaserStudio({
  open,
  tenureId,
  initialSessionId = null,
  defaultCtaMode,
  pricingPrecision = "exact",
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
  const [undoStack, setUndoStack] = useState<TeaserUndoSnapshot[]>([]);
  const [instruction, setInstruction] = useState("");
  const [copied, setCopied] = useState(false);
  const [waMenuOpen, setWaMenuOpen] = useState(false);
  const [confirmWarningOpen, setConfirmWarningOpen] = useState(false);

  const [saveDialogOpen, setSaveDialogOpen] = useState(false);
  const [editingTemplate, setEditingTemplate] = useState<WhatsAppTeaserTemplate | null>(null);
  const [deletingTemplateId, setDeletingTemplateId] = useState<string | null>(null);

  const requestSeqRef = useRef(0);
  const abortControllerRef = useRef<AbortController | null>(null);
  const currentDraftRef = useRef<TeaserDraftItem>(EMPTY_DRAFT);
  const undoStackRef = useRef<TeaserUndoSnapshot[]>([]);
  const selectedEntryIdsRef = useRef<string[]>([]);
  const activeTemplateIdRef = useRef<string | null>(null);
  const activeBuiltinIdRef = useRef<TeaserOptions["format"]>("executive_points");
  const activeRoadtaxPresetRef = useRef<RoadtaxPresetKey | null>(null);
  const optionsRef = useRef<TeaserOptions>(DEFAULT_OPTIONS);

  useEffect(() => {
    currentDraftRef.current = currentDraft;
  }, [currentDraft]);

  useEffect(() => {
    undoStackRef.current = undoStack;
  }, [undoStack]);

  const quoteMode: TeaserQuoteMode = selectedEntryIds.length === 1 ? "single" : "multi";
  const canUndo = undoStack.length > 0;

  const applyDraft = useCallback(
    (
      nextItem: TeaserDraftItem,
      recordUndo: boolean,
      prevSnapshotOverride?: Partial<Omit<TeaserUndoSnapshot, "draft">>
    ) => {
      const prevItem = currentDraftRef.current;
      if (recordUndo && prevItem.text.trim() && prevItem.text !== nextItem.text) {
        const snap: TeaserUndoSnapshot = {
          draft: prevItem,
          activeRoadtaxPreset:
            prevSnapshotOverride?.activeRoadtaxPreset !== undefined
              ? prevSnapshotOverride.activeRoadtaxPreset
              : activeRoadtaxPresetRef.current,
          selectedEntryIds: prevSnapshotOverride?.selectedEntryIds ?? selectedEntryIdsRef.current,
          activeTemplateId:
            prevSnapshotOverride?.activeTemplateId !== undefined
              ? prevSnapshotOverride.activeTemplateId
              : activeTemplateIdRef.current,
          activeBuiltinId: prevSnapshotOverride?.activeBuiltinId ?? activeBuiltinIdRef.current,
          options: prevSnapshotOverride?.options ?? optionsRef.current,
        };
        setUndoStack((stack) => [...stack.slice(-9), snap]);
      }
      currentDraftRef.current = nextItem;
      setCurrentDraft(nextItem);
      setConfirmWarningOpen(false);
    },
    []
  );

  const handleCancelRender = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    requestSeqRef.current += 1;
    setRendering(false);
  }, []);

  const loadStudio = useCallback(async () => {
    if (!tenureId) return;
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    const controller = new AbortController();
    abortControllerRef.current = controller;
    const reqSeq = ++requestSeqRef.current;
    setLoading(true);
    setRendering(false);
    setError(null);
    setConfirmWarningOpen(false);
    try {
      const qs = new URLSearchParams();
      if (initialSessionId) qs.set("session_id", initialSessionId);
      if (pricingPrecision) qs.set("pricing_precision", pricingPrecision);
      const qStr = qs.toString();
      const res = await api<TeaserStudioState>(
        `/comparison/${tenureId}/whatsapp-teaser/state${qStr ? `?${qStr}` : ""}`,
        { signal: controller.signal }
      );
      if (reqSeq !== requestSeqRef.current) return;
      setStudio(res);

      const init = res.initial_render;
      const resolvedPrecision: TeaserPricingPrecision =
        res.confirmed && !initialSessionId && init.options?.pricing_precision
          ? init.options.pricing_precision
          : pricingPrecision;
      const initOpts: TeaserOptions = {
        ...DEFAULT_OPTIONS,
        ...(init.options || {}),
        ...(defaultCtaMode && !res.confirmed ? { cta_mode: defaultCtaMode } : {}),
        pricing_precision: resolvedPrecision,
      };
      const initEntryIds = init.selected_entry_ids || res.entries.map((e) => e.id);
      const initBuiltin =
        (init.builtin_style_id as TeaserOptions["format"]) || initOpts.format || "executive_points";

      selectedEntryIdsRef.current = initEntryIds;
      activeTemplateIdRef.current = init.template_id;
      activeBuiltinIdRef.current = initBuiltin;
      optionsRef.current = initOpts;

      setSelectedEntryIds(initEntryIds);
      setActiveTemplateId(init.template_id);
      setActiveBuiltinId(initBuiltin);
      setOptions(initOpts);
      setIsViewingConfirmed(Boolean(res.confirmed && !initialSessionId));
      setInstruction("");
      setPreviewMode("bubble");
      setUndoStack([]);

      if (res.entries.length === 0 && res.roadtax_presets?.["12m"]) {
        activeRoadtaxPresetRef.current = "12m";
        setActiveRoadtaxPreset("12m");
        const rtDraft: TeaserDraftItem = {
          text: res.roadtax_presets["12m"],
          sourceMode: "deterministic",
          mathVerified: true,
          mathWarnings: [],
          aiFallbackReason: null,
        };
        currentDraftRef.current = rtDraft;
        setCurrentDraft(rtDraft);
      } else {
        activeRoadtaxPresetRef.current = null;
        setActiveRoadtaxPreset(null);
        const initDraft: TeaserDraftItem = {
          text: init.teaser_text,
          sourceMode: init.source_mode,
          mathVerified: init.math_verified,
          mathWarnings: init.math_warnings || [],
          aiFallbackReason: init.ai_fallback_reason || null,
        };
        currentDraftRef.current = initDraft;
        setCurrentDraft(initDraft);
      }
    } catch (err: unknown) {
      if (err instanceof Error && err.name === "AbortError") return;
      setError(apiErrorMessage(err));
    } finally {
      if (reqSeq === requestSeqRef.current) {
        setLoading(false);
      }
    }
  }, [tenureId, initialSessionId, defaultCtaMode, pricingPrecision]);

  useEffect(() => {
    if (open) {
      loadStudio();
    } else if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
      setRendering(false);
    }
    return () => {
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
        abortControllerRef.current = null;
      }
    };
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
      clearInstructionOnSuccess?: boolean;
      prevSnapshotOverride?: Partial<Omit<TeaserUndoSnapshot, "draft">>;
    }) => {
      if (!tenureId) return;
      const effIds = params.entryIds ?? selectedEntryIdsRef.current;
      if (effIds.length === 0) return;

      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
      const controller = new AbortController();
      abortControllerRef.current = controller;

      const effTemplateId =
        params.templateId !== undefined ? params.templateId : activeTemplateIdRef.current;
      const effBuiltinId =
        params.builtinStyleId !== undefined ? params.builtinStyleId : activeBuiltinIdRef.current;
      const effOpts = params.opts ?? optionsRef.current;

      const reqSeq = ++requestSeqRef.current;
      setRendering(true);
      setError(null);
      try {
        const prevTexts = params.regenerate
          ? [...undoStackRef.current.map((h) => h.draft.text), currentDraftRef.current.text].filter(Boolean)
          : [];
        const res = await api<TeaserRenderResult>(`/comparison/${tenureId}/whatsapp-teaser/render`, {
          method: "POST",
          signal: controller.signal,
          body: JSON.stringify({
            selected_entry_ids: effIds,
            template_id: effTemplateId,
            builtin_style_id: effBuiltinId,
            options: effOpts,
            use_ai: Boolean(params.useAi),
            instruction: params.customPrompt ?? "",
            current_draft: params.useAi || params.regenerate ? currentDraftRef.current.text : null,
            previous_variants: prevTexts,
            regenerate: Boolean(params.regenerate),
          }),
        });
        if (reqSeq !== requestSeqRef.current) return;

        setIsViewingConfirmed(false);
        if (params.clearInstructionOnSuccess) {
          setInstruction("");
        }
        applyDraft(
          {
            text: res.teaser_text,
            sourceMode: res.source_mode,
            mathVerified: res.math_verified,
            mathWarnings: res.math_warnings || [],
            aiFallbackReason: res.ai_fallback_reason || null,
          },
          true,
          params.prevSnapshotOverride
        );
      } catch (err: unknown) {
        if ((err instanceof Error && err.name === "AbortError") || reqSeq !== requestSeqRef.current) return;
        setError(apiErrorMessage(err));
      } finally {
        if (reqSeq === requestSeqRef.current) {
          setRendering(false);
        }
      }
    },
    [tenureId, applyDraft]
  );

  const handleUndo = useCallback(() => {
    const stack = undoStackRef.current;
    if (stack.length === 0) return;
    handleCancelRender();
    const prev = stack[stack.length - 1];
    setUndoStack(stack.slice(0, -1));

    activeRoadtaxPresetRef.current = prev.activeRoadtaxPreset;
    selectedEntryIdsRef.current = prev.selectedEntryIds;
    activeTemplateIdRef.current = prev.activeTemplateId;
    activeBuiltinIdRef.current = prev.activeBuiltinId;
    optionsRef.current = prev.options;
    currentDraftRef.current = prev.draft;

    setActiveRoadtaxPreset(prev.activeRoadtaxPreset);
    setSelectedEntryIds(prev.selectedEntryIds);
    setActiveTemplateId(prev.activeTemplateId);
    setActiveBuiltinId(prev.activeBuiltinId);
    setOptions(prev.options);
    setCurrentDraft(prev.draft);
    setIsViewingConfirmed(false);
    setConfirmWarningOpen(false);
  }, [handleCancelRender]);

  const handleToggleEntry = (entryId: string) => {
    const curIds = selectedEntryIdsRef.current;
    const exists = curIds.includes(entryId);
    if (exists && curIds.length === 1 && !activeRoadtaxPresetRef.current) return;
    const prevSnap: Partial<Omit<TeaserUndoSnapshot, "draft">> = {
      activeRoadtaxPreset: activeRoadtaxPresetRef.current,
      selectedEntryIds: curIds,
    };
    activeRoadtaxPresetRef.current = null;
    setActiveRoadtaxPreset(null);
    const next =
      exists && curIds.length > 1
        ? curIds.filter((id) => id !== entryId)
        : exists
        ? curIds
        : [...curIds, entryId];
    selectedEntryIdsRef.current = next;
    setSelectedEntryIds(next);
    runRender({ entryIds: next, useAi: false, prevSnapshotOverride: prevSnap });
  };

  const handleSelectAllVisible = () => {
    if (!studio || studio.entries.length === 0) return;
    const prevSnap: Partial<Omit<TeaserUndoSnapshot, "draft">> = {
      activeRoadtaxPreset: activeRoadtaxPresetRef.current,
      selectedEntryIds: selectedEntryIdsRef.current,
    };
    activeRoadtaxPresetRef.current = null;
    setActiveRoadtaxPreset(null);
    const allIds = studio.entries.map((e) => e.id);
    selectedEntryIdsRef.current = allIds;
    setSelectedEntryIds(allIds);
    runRender({ entryIds: allIds, useAi: false, prevSnapshotOverride: prevSnap });
  };

  const handleSelectRecommended = () => {
    if (!studio) return;
    const recIds = studio.entries.filter((e) => e.is_recommended).map((e) => e.id);
    if (recIds.length === 0) return;
    const prevSnap: Partial<Omit<TeaserUndoSnapshot, "draft">> = {
      activeRoadtaxPreset: activeRoadtaxPresetRef.current,
      selectedEntryIds: selectedEntryIdsRef.current,
    };
    activeRoadtaxPresetRef.current = null;
    setActiveRoadtaxPreset(null);
    selectedEntryIdsRef.current = recIds;
    setSelectedEntryIds(recIds);
    runRender({ entryIds: recIds, useAi: false, prevSnapshotOverride: prevSnap });
  };

  const handleSelectRoadtaxPreset = (key: RoadtaxPresetKey) => {
    const presetText = studio?.roadtax_presets?.[key];
    if (!presetText) return;
    handleCancelRender();
    const prevPreset = activeRoadtaxPresetRef.current;
    activeRoadtaxPresetRef.current = key;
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
      true,
      { activeRoadtaxPreset: prevPreset }
    );
  };

  const handleExitRoadtaxPreset = () => {
    if (!studio || studio.entries.length === 0) return;
    const prevSnap: Partial<Omit<TeaserUndoSnapshot, "draft">> = {
      activeRoadtaxPreset: activeRoadtaxPresetRef.current,
    };
    activeRoadtaxPresetRef.current = null;
    setActiveRoadtaxPreset(null);
    runRender({ useAi: false, prevSnapshotOverride: prevSnap });
  };

  const handleSelectBuiltin = (styleId: TeaserOptions["format"]) => {
    const prevSnap: Partial<Omit<TeaserUndoSnapshot, "draft">> = {
      activeRoadtaxPreset: activeRoadtaxPresetRef.current,
      activeTemplateId: activeTemplateIdRef.current,
      activeBuiltinId: activeBuiltinIdRef.current,
      options: optionsRef.current,
    };
    activeRoadtaxPresetRef.current = null;
    setActiveRoadtaxPreset(null);
    const def = studio?.builtin_styles.find((s) => s.id === styleId)?.default_options || {};
    const nextOpts: TeaserOptions = {
      ...optionsRef.current,
      ...def,
      format: styleId,
      include_no_perils: optionsRef.current.include_no_perils,
      pricing_precision: optionsRef.current.pricing_precision,
    };
    activeTemplateIdRef.current = null;
    activeBuiltinIdRef.current = styleId;
    optionsRef.current = nextOpts;
    setActiveTemplateId(null);
    setActiveBuiltinId(styleId);
    setOptions(nextOpts);
    runRender({
      templateId: null,
      builtinStyleId: styleId,
      opts: nextOpts,
      useAi: false,
      prevSnapshotOverride: prevSnap,
    });
  };

  const handleSelectSavedTemplate = (tpl: WhatsAppTeaserTemplate) => {
    const prevSnap: Partial<Omit<TeaserUndoSnapshot, "draft">> = {
      activeRoadtaxPreset: activeRoadtaxPresetRef.current,
      activeTemplateId: activeTemplateIdRef.current,
      options: optionsRef.current,
    };
    activeRoadtaxPresetRef.current = null;
    setActiveRoadtaxPreset(null);
    const nextOpts: TeaserOptions = {
      ...optionsRef.current,
      ...(tpl.style_config || {}),
      pricing_precision: optionsRef.current.pricing_precision,
    };
    activeTemplateIdRef.current = tpl.id;
    optionsRef.current = nextOpts;
    setActiveTemplateId(tpl.id);
    setOptions(nextOpts);
    runRender({
      templateId: tpl.id,
      builtinStyleId: null,
      opts: nextOpts,
      useAi: tpl.render_mode === "ai_styled",
      prevSnapshotOverride: prevSnap,
    });
  };

  const handleOptionChange = <K extends keyof TeaserOptions>(key: K, value: TeaserOptions[K]) => {
    const prevSnap: Partial<Omit<TeaserUndoSnapshot, "draft">> = {
      activeRoadtaxPreset: activeRoadtaxPresetRef.current,
      options: optionsRef.current,
    };
    activeRoadtaxPresetRef.current = null;
    setActiveRoadtaxPreset(null);
    const nextOpts = { ...optionsRef.current, [key]: value };
    optionsRef.current = nextOpts;
    setOptions(nextOpts);
    runRender({ opts: nextOpts, useAi: false, prevSnapshotOverride: prevSnap });
  };

  const handleQuickChip = (chip: QuickChipPayload) => {
    if (activeRoadtaxPresetRef.current) return;
    const prevSnap: Partial<Omit<TeaserUndoSnapshot, "draft">> = {
      activeRoadtaxPreset: activeRoadtaxPresetRef.current,
      activeTemplateId: activeTemplateIdRef.current,
      activeBuiltinId: activeBuiltinIdRef.current,
      options: optionsRef.current,
    };
    const nextOpts = chip.patch ? { ...optionsRef.current, ...chip.patch } : optionsRef.current;
    if (chip.patch?.format) {
      activeTemplateIdRef.current = null;
      setActiveTemplateId(null);
      activeBuiltinIdRef.current = chip.patch.format;
      setActiveBuiltinId(chip.patch.format);
    }
    optionsRef.current = nextOpts;
    setOptions(nextOpts);

    const canRunDeterministic =
      Boolean(chip.deterministicOnly) ||
      (activeTemplateIdRef.current === null && currentDraftRef.current.sourceMode === "deterministic");

    runRender({
      templateId: activeTemplateIdRef.current,
      builtinStyleId: activeTemplateIdRef.current ? null : activeBuiltinIdRef.current,
      opts: nextOpts,
      useAi: !canRunDeterministic,
      customPrompt: canRunDeterministic ? "" : chip.instruction,
      regenerate: false,
      prevSnapshotOverride: prevSnap,
    });
  };

  const handleAiRewrite = (customInst?: string, patch?: Partial<TeaserOptions>) => {
    if (activeRoadtaxPresetRef.current) return;
    const effectiveInst = (customInst !== undefined ? customInst : instruction).trim();
    if (!effectiveInst && !patch) return;

    const prevSnap: Partial<Omit<TeaserUndoSnapshot, "draft">> = {
      activeRoadtaxPreset: activeRoadtaxPresetRef.current,
      activeTemplateId: activeTemplateIdRef.current,
      activeBuiltinId: activeBuiltinIdRef.current,
      options: optionsRef.current,
    };
    const nextOpts = patch ? { ...optionsRef.current, ...patch } : optionsRef.current;
    if (patch) {
      if (patch.format) {
        activeTemplateIdRef.current = null;
        setActiveTemplateId(null);
        activeBuiltinIdRef.current = patch.format;
        setActiveBuiltinId(patch.format);
      }
      optionsRef.current = nextOpts;
      setOptions(nextOpts);
    }
    runRender({
      templateId: activeTemplateIdRef.current,
      builtinStyleId: activeTemplateIdRef.current ? null : activeBuiltinIdRef.current,
      opts: nextOpts,
      useAi: true,
      customPrompt: effectiveInst,
      regenerate: false,
      clearInstructionOnSuccess: customInst === undefined,
      prevSnapshotOverride: prevSnap,
    });
  };

  const handleRegenerate = () => {
    if (activeRoadtaxPresetRef.current) return;
    runRender({ useAi: true, customPrompt: "", regenerate: true });
  };

  const handleGenerateNewFromLocked = () => {
    activeRoadtaxPresetRef.current = null;
    setActiveRoadtaxPreset(null);
    setIsViewingConfirmed(false);
    if (studio?.confirmed?.is_stale) {
      runRender({ useAi: false });
    } else {
      runRender({ useAi: true, customPrompt: "", regenerate: true });
    }
  };

  const handleUnlockConfirmed = async () => {
    if (!tenureId) return;
    setConfirming(true);
    setError(null);
    setConfirmWarningOpen(false);
    try {
      await api(`/comparison/${tenureId}/whatsapp-teaser/confirm`, { method: "DELETE" });
      setStudio((prev) => (prev ? { ...prev, confirmed: null } : prev));
      setIsViewingConfirmed(false);
      onConfirmedChange?.(null);
      if (selectedEntryIdsRef.current.length > 0) {
        runRender({ useAi: false });
      }
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setConfirming(false);
    }
  };

  const handleConfirmAndFix = async (forceConfirm = false) => {
    const draft = currentDraftRef.current;
    if (!tenureId || !draft.text.trim() || activeRoadtaxPresetRef.current) return;
    if (!forceConfirm && !draft.mathVerified && draft.mathWarnings.length > 0) {
      setConfirmWarningOpen(true);
      return;
    }
    setConfirming(true);
    setError(null);
    setConfirmWarningOpen(false);
    try {
      const confirmed = await api<ConfirmedTeaserRecord>(`/comparison/${tenureId}/whatsapp-teaser/confirm`, {
        method: "POST",
        body: JSON.stringify({
          teaser_text: draft.text,
          selected_entry_ids: selectedEntryIdsRef.current,
          template_id: activeTemplateIdRef.current,
          builtin_style_id: activeTemplateIdRef.current ? null : activeBuiltinIdRef.current,
          options: optionsRef.current,
          source_mode: draft.sourceMode,
        }),
      });
      let copiedOk = false;
      try {
        await navigator.clipboard.writeText(confirmed.teaser_text);
        copiedOk = true;
      } catch {
        copiedOk = false;
      }
      if (copiedOk) {
        setCopied(true);
        setTimeout(() => setCopied(false), 2500);
      }
      setStudio((prev) => (prev ? { ...prev, confirmed } : prev));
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
      onNotify?.(
        "success",
        copiedOk ? "Teaser Confirmed & Copied" : "Teaser Confirmed",
        copiedOk
          ? "Locked for this comparison and old drafts cleared."
          : "Locked for this comparison. Click Copy Text if clipboard copy was blocked."
      );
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
      if (activeTemplateIdRef.current === tplId) {
        activeTemplateIdRef.current = null;
        setActiveTemplateId(null);
        runRender({ templateId: null, builtinStyleId: activeBuiltinIdRef.current, useAi: false });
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
    activeRoadtaxPresetRef.current = null;
    setActiveRoadtaxPreset(null);
    activeTemplateIdRef.current = savedTpl.id;
    const nextOpts: TeaserOptions = {
      ...optionsRef.current,
      ...(savedTpl.style_config || {}),
      pricing_precision: optionsRef.current.pricing_precision,
    };
    optionsRef.current = nextOpts;
    setActiveTemplateId(savedTpl.id);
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
    const encoded = encodeURIComponent(currentDraft.text);
    const subHref = normalizeWhatsAppHref(studio.whatsapp_contacts.subagent_whatsapp);
    if (subHref) {
      list.push({
        label: `Subagent: ${studio.whatsapp_contacts.subagent_name || "Assigned Subagent"}`,
        href: `${subHref}?text=${encoded}`,
      });
    }
    const cliHref = normalizeWhatsAppHref(studio.whatsapp_contacts.client_phone);
    if (cliHref) {
      list.push({
        label: `Client: ${studio.whatsapp_contacts.client_name || "Customer"}`,
        href: `${cliHref}?text=${encoded}`,
      });
    }
    if (list.length === 0 && currentDraft.text.trim()) {
      list.push({
        label: "Open in WhatsApp",
        href: `https://wa.me/?text=${encoded}`,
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
        mathVerified: false,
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
    confirmWarningOpen,
    setConfirmWarningOpen,
    saveDialogOpen,
    setSaveDialogOpen,
    editingTemplate,
    setEditingTemplate,
    deletingTemplateId,
    whatsappTargets,
    handleCancelRender,
    handleUndo,
    handleToggleEntry,
    handleSelectAllVisible,
    handleSelectRecommended,
    handleSelectRoadtaxPreset,
    handleExitRoadtaxPreset,
    handleSelectBuiltin,
    handleSelectSavedTemplate,
    handleOptionChange,
    handleQuickChip,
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
