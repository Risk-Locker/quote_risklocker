"use client";

import Link from "next/link";
import type { Route } from "next";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowCounterClockwise,
  ArrowSquareOut,
  Article,
  Cards,
  CheckCircle,
  CopySimple,
  CurrencyCircleDollar,
  Eye,
  EyeSlash,
  FilePdf,
  FloppyDisk,
  ImageSquare,
  Info,
  MagnifyingGlassMinus,
  MagnifyingGlassPlus,
  PaintBrush,
  Plus,
  ShieldCheck,
  Sparkle,
  Star,
  TextT,
  Trash,
  XCircle,
} from "@phosphor-icons/react";
import { AppShell } from "@/components/app-shell";
import { BuilderNav } from "@/components/builder-nav";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Tooltip } from "@/components/ui/tooltip";
import { useToast } from "@/components/ui/toast";
import { useHtmlPreviewBlobUrl } from "@/hooks/useHtmlPreviewBlobUrl";
import { api, fileUrl } from "@/lib/api";
import {
  BenefitCardStyle,
  BenefitSectionVisibility,
  SectionComponentVisibility,
  SYSTEM_BENEFIT_PRESETS,
  getAllBenefitPresets,
  getBenefitPreset,
  normalizeSectionVisibility,
  resetPresetToDefault,
  savePresetOverride,
} from "@/lib/benefit-presets";

export type GlobalBenefit = {
  id: string;
  concept_key: string;
  label: string;
  category?: "default" | "addon";
  variants?: string[];
  description?: string | null;
  sort_order: number;
  status: string;
  default_asset?: {
    id: string;
    file_name: string;
    url: string;
  } | null;
};

type BenefitSectionKey = "default" | "addedAddons" | "optionalAddons";

export default function BenefitCardTemplatesPage() {
  const { toast } = useToast();

  // Presets state - default to Masonry Flow
  const [allPresets, setAllPresets] = useState<BenefitCardStyle[]>([]);
  const [selectedPresetId, setSelectedPresetId] = useState<string>("masonry-flow");
  const [customStyle, setCustomStyle] = useState<BenefitCardStyle>(() => {
    const initial = SYSTEM_BENEFIT_PRESETS.find((p) => p.is_default) || SYSTEM_BENEFIT_PRESETS[0];
    return {
      ...initial,
      sectionVisibility: normalizeSectionVisibility(initial.sectionVisibility, initial),
    };
  });
  const [pendingDeletePreset, setPendingDeletePreset] = useState<BenefitCardStyle | null>(null);
  const [saveAsOpen, setSaveAsOpen] = useState(false);
  const [saveAsName, setSaveAsName] = useState("");
  const [saveAsSubmitting, setSaveAsSubmitting] = useState(false);

  // Active section tab in the 3-section 5-component control panel
  const [activeSectionTab, setActiveSectionTab] = useState<BenefitSectionKey>("default");

  // Right Column View Mode
  const [viewMode, setViewMode] = useState<"document" | "studio">("document");

  // Live Final Customer A4 PDF Quotation Preview State
  const [docLoadProfile, setDocLoadProfile] = useState<"minimum" | "medium" | "high">("high");
  const [docRenderMode, setDocRenderMode] = useState<"quotation" | "schedule" | "combined">("quotation");
  const [docIncludePerils, setDocIncludePerils] = useState<boolean>(true);
  const [docSelectedSessionId, setDocSelectedSessionId] = useState<string>("");
  const [docTemplates, setDocTemplates] = useState<Array<{ id: string; name: string }>>([]);
  const [docSelectedTemplateId, setDocSelectedTemplateId] = useState<string>("");
  const [docSessions, setDocSessions] = useState<Array<{ id: string; vehicle_plate?: string; insured_name?: string; vehicle_model?: string }>>([]);
  const [docZoom, setDocZoom] = useState<number>(0.65);
  const [docHtml, setDocHtml] = useState<string>("");
  const docBlobUrl = useHtmlPreviewBlobUrl(docHtml);
  const [docLoading, setDocLoading] = useState<boolean>(false);
  const [docError, setDocError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api<{ sessions?: any[] }>("/sessions?page=1&page_size=25")
      .then((res) => {
        if (!cancelled && res.sessions) setDocSessions(res.sessions);
      })
      .catch(() => undefined);

    api<{ templates?: any[] }>("/admin/templates")
      .then((res) => {
        if (!cancelled && res.templates) {
          const list = res.templates.filter((t: any) => !t.name.includes("Copy"));
          setDocTemplates(list);
          const v4 = list.find((t: any) => t.name.includes("v4") && !t.name.includes("No Extras")) || list[0];
          if (v4) setDocSelectedTemplateId(v4.id);
        }
      })
      .catch(() => undefined);

    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    let cancelled = false;
    const timer = setTimeout(async () => {
      setDocLoading(true);
      setDocError(null);
      try {
        const res = await api<{ html: string }>("/admin/templates/preview-render", {
          method: "POST",
          body: JSON.stringify({
            template_id: docSelectedTemplateId || undefined,
            session_id: docSelectedSessionId || undefined,
            load_profile: docLoadProfile,
            include_purchased_perils: docIncludePerils,
            benefit_preset_config: customStyle,
            render_mode: docRenderMode,
          }),
        });
        if (!cancelled) {
          setDocHtml(res.html);
        }
      } catch (err: any) {
        if (!cancelled) {
          setDocError(err.message || "Failed to render A4 preview");
        }
      } finally {
        if (!cancelled) setDocLoading(false);
      }
    }, 250);

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [customStyle, docLoadProfile, docIncludePerils, docSelectedSessionId, docSelectedTemplateId, docRenderMode]);

  const docPageCount = useMemo(() => {
    if (!docHtml) return 1;
    const d2Matches = docHtml.match(/class="d2-page"/g) || [];
    if (d2Matches.length > 0) {
      return !docHtml.includes("data-d2-root") && docRenderMode === "combined"
        ? 1 + d2Matches.length
        : d2Matches.length;
    }
    return 1;
  }, [docHtml, docRenderMode]);
  const docTotalHeight = docPageCount * 1123;

  const handleOpenDocInNewTab = useCallback(() => {
    if (!docHtml) return;
    const blob = new Blob([docHtml], { type: "text/html" });
    const url = URL.createObjectURL(blob);
    window.open(url, "_blank");
  }, [docHtml]);

  // Real Global Benefits for Live Asset Preview
  const [globalBenefits, setGlobalBenefits] = useState<GlobalBenefit[]>([]);
  const [, setLoadingBenefits] = useState(false);

  // Load all presets from Database with fallback to LocalStorage
  const customStyleRef = useRef<BenefitCardStyle>(customStyle);
  useEffect(() => {
    customStyleRef.current = customStyle;
  }, [customStyle]);

  const saveTimerRef = useRef<NodeJS.Timeout | null>(null);
  const [saveStatus, setSaveStatus] = useState<"idle" | "saving" | "saved">("idle");

  const flushPresetSave = useCallback(async (presetToSave: BenefitCardStyle) => {
    try {
      setSaveStatus("saving");
      // 1. Immediately persist synchronously to local storage (both keys)
      savePresetOverride(presetToSave.id, presetToSave);

      // 2. Persist cleanly to backend DB
      const { config, ...cleanPayload } = presetToSave as any;
      await api(`/business/benefit-card-presets/${presetToSave.id}`, {
        method: "PUT",
        body: JSON.stringify(cleanPayload),
      });

      setSaveStatus("saved");
    } catch (e) {
      console.warn("Auto-save to backend had error, saved locally:", e);
      savePresetOverride(presetToSave.id, presetToSave);
      setSaveStatus("saved");
    }
  }, []);

  const updateCustomStyle = useCallback(
    (updates: Partial<BenefitCardStyle>) => {
      setCustomStyle((prev) => {
        const next: BenefitCardStyle = {
          ...prev,
          ...updates,
          is_system_modified: prev.is_custom ? prev.is_system_modified : true,
        };
        customStyleRef.current = next;

        // Immediately update this preset inside in-memory allPresets
        setAllPresets((list) =>
          list.map((p) => (p.id === next.id ? next : p))
        );

        // Immediately sync to localStorage
        savePresetOverride(next.id, next);

        // Debounced backend network save
        if (saveTimerRef.current) {
          clearTimeout(saveTimerRef.current);
        }
        setSaveStatus("saving");
        saveTimerRef.current = setTimeout(() => {
          void flushPresetSave(next);
        }, 500);

        return next;
      });
    },
    [flushPresetSave]
  );

  useEffect(() => {
    return () => {
      if (saveTimerRef.current) {
        clearTimeout(saveTimerRef.current);
        void flushPresetSave(customStyleRef.current);
      }
    };
  }, [flushPresetSave]);

  // Load all presets from Database with fallback to LocalStorage
  const refreshPresets = useCallback(async (targetId?: string) => {
    try {
      const res = await api<{ presets: BenefitCardStyle[] }>("/business/benefit-card-presets");
      if (res.presets && Array.isArray(res.presets) && res.presets.length > 0) {
        const list = res.presets.map((p) => ({
          ...p,
          sectionVisibility: normalizeSectionVisibility(p.sectionVisibility, p),
        }));
        setAllPresets(list);
        try {
          localStorage.setItem("risklocker_cached_benefit_presets", JSON.stringify(list));
        } catch {}

        if (targetId) {
          const found = list.find((p) => p.id === targetId) || list.find((p) => p.is_default) || list[0];
          if (found) {
            setSelectedPresetId(found.id);
            setCustomStyle(found);
            customStyleRef.current = found;
          }
        } else {
          setSelectedPresetId((prev) => {
            const found = list.find((p) => p.id === prev) || list.find((p) => p.is_default) || list[0];
            if (found) {
              setCustomStyle(found);
              customStyleRef.current = found;
              return found.id;
            }
            return prev;
          });
        }
        return;
      }
    } catch {
      // Backend not reached, use local fallback
    }

    const presets = getAllBenefitPresets();
    setAllPresets(presets);
    if (targetId) {
      const found = presets.find((p) => p.id === targetId) || presets.find((p) => p.is_default) || presets[0];
      if (found) {
        setSelectedPresetId(found.id);
        const resolved = {
          ...found,
          sectionVisibility: normalizeSectionVisibility(found.sectionVisibility, found),
        };
        setCustomStyle(resolved);
        customStyleRef.current = resolved;
      }
    } else {
      setSelectedPresetId((prev) => {
        const found = presets.find((p) => p.id === prev) || presets.find((p) => p.is_default) || presets[0];
        if (found) {
          const resolved = {
            ...found,
            sectionVisibility: normalizeSectionVisibility(found.sectionVisibility, found),
          };
          setCustomStyle(resolved);
          customStyleRef.current = resolved;
          return found.id;
        }
        return prev;
      });
    }
  }, []);

  useEffect(() => {
    void refreshPresets();
  }, [refreshPresets]);

  const systemPresets = useMemo(() => {
    return allPresets.filter((p) => !p.is_custom);
  }, [allPresets]);

  const customPresets = useMemo(() => {
    return allPresets.filter((p) => p.is_custom);
  }, [allPresets]);

  const loadGlobalBenefits = useCallback(async () => {
    setLoadingBenefits(true);
    try {
      const res = await api<{ benefit_concepts: { items: GlobalBenefit[] } }>("/business/benefit-concepts?page=1&page_size=100");
      setGlobalBenefits(res.benefit_concepts.items || []);
    } catch {
      // keep fallback
    } finally {
      setLoadingBenefits(false);
    }
  }, []);

  useEffect(() => {
    void loadGlobalBenefits();
  }, [loadGlobalBenefits]);

  async function handleSelectPreset(preset: BenefitCardStyle) {
    if (saveTimerRef.current) {
      clearTimeout(saveTimerRef.current);
      saveTimerRef.current = null;
      await flushPresetSave(customStyleRef.current);
    }
    setSelectedPresetId(preset.id);
    const resolved: BenefitCardStyle = {
      ...preset,
      sectionVisibility: normalizeSectionVisibility(preset.sectionVisibility, preset),
    };
    setCustomStyle(resolved);
    customStyleRef.current = resolved;
  }

  // Save changes to current preset permanently in DB
  async function saveCurrentPreset() {
    if (saveTimerRef.current) {
      clearTimeout(saveTimerRef.current);
      saveTimerRef.current = null;
    }
    try {
      setSaveStatus("saving");
      // Strip any stale nested config so top-level styling fields are saved cleanly
      const { config, ...cleanPayload } = customStyle as any;
      await api(`/business/benefit-card-presets/${customStyle.id}`, {
        method: "PUT",
        body: JSON.stringify(cleanPayload),
      });
      savePresetOverride(customStyle.id, customStyle);
      setAllPresets((list) =>
        list.map((p) => (p.id === customStyle.id ? { ...customStyle, is_system_modified: !customStyle.is_custom ? true : customStyle.is_system_modified } : p))
      );
      setSaveStatus("saved");
      toast(`Saved changes to "${customStyle.name}" in database.`, "success");
    } catch {
      savePresetOverride(customStyle.id, customStyle);
      setSaveStatus("saved");
      toast(`Saved changes to "${customStyle.name}".`, "info");
    }
  }

  // Reset current system preset to factory default
  async function resetCurrentPreset() {
    if (saveTimerRef.current) {
      clearTimeout(saveTimerRef.current);
      saveTimerRef.current = null;
    }
    try {
      await api(`/business/benefit-card-presets/${customStyle.id}/reset`, {
        method: "POST",
      });
      resetPresetToDefault(customStyle.id);
      await refreshPresets(customStyle.id);
      setSaveStatus("saved");
      toast(`"${customStyle.name}" reset to factory system defaults.`, "info");
    } catch {
      resetPresetToDefault(customStyle.id);
      await refreshPresets(customStyle.id);
      setSaveStatus("saved");
      toast(`"${customStyle.name}" reset to factory defaults.`, "info");
    }
  }

  // Save as new custom preset in DB
  function saveAsNewBenefitPreset() {
    setSaveAsName(`${customStyle.name} (Copy)`);
    setSaveAsOpen(true);
  }

  async function handleConfirmSaveAsNewPreset() {
    const trimmed = saveAsName.trim();
    if (!trimmed) return;
    setSaveAsSubmitting(true);
    const newId = `custom-${Date.now()}`;
    const newPreset: BenefitCardStyle = {
      ...customStyle,
      id: newId,
      name: trimmed,
      shortName: trimmed.slice(0, 16),
      is_default: false,
      is_custom: true,
      is_system_modified: false,
      sectionVisibility: normalizeSectionVisibility(customStyle.sectionVisibility, customStyle),
    };

    try {
      await api("/business/benefit-card-presets", {
        method: "POST",
        body: JSON.stringify(newPreset),
      });
      await refreshPresets(newId);
      setSaveAsOpen(false);
      toast(`Preset "${newPreset.name}" created in database.`, "success");
    } catch {
      const saved = localStorage.getItem("risklocker_benefit_card_presets");
      const list: BenefitCardStyle[] = saved ? JSON.parse(saved) : [];
      list.push(newPreset);
      try {
        localStorage.setItem("risklocker_benefit_card_presets", JSON.stringify(list));
      } catch {}
      await refreshPresets(newId);
      setSaveAsOpen(false);
      toast(`Preset "${newPreset.name}" created locally.`, "success");
    } finally {
      setSaveAsSubmitting(false);
    }
  }

  // Set preset as global default in DB
  async function setAsDefaultBenefitPreset() {
    try {
      await api(`/business/benefit-card-presets/${customStyle.id}/set-default`, {
        method: "POST",
      });
      try {
        localStorage.setItem("risklocker_default_benefit_preset", customStyle.id);
      } catch {}
      await refreshPresets(customStyle.id);
      toast(`"${customStyle.name}" set as default benefit style for quotations and builder.`, "success");
    } catch {
      try {
        localStorage.setItem("risklocker_default_benefit_preset", customStyle.id);
      } catch {}
      await refreshPresets(customStyle.id);
      toast(`"${customStyle.name}" set as default style.`, "info");
    }
  }

  // Delete custom preset from DB
  async function deleteCustomPreset(preset: BenefitCardStyle) {
    try {
      await api(`/business/benefit-card-presets/${preset.id}`, {
        method: "DELETE",
      });
      const saved = localStorage.getItem("risklocker_benefit_card_presets");
      const list: BenefitCardStyle[] = saved ? JSON.parse(saved) : [];
      const updated = list.filter((p) => p.id !== preset.id);
      try {
        localStorage.setItem("risklocker_benefit_card_presets", JSON.stringify(updated));
      } catch {}
      await refreshPresets();
      setPendingDeletePreset(null);
      toast(`Preset "${preset.name}" removed from database.`, "success");
    } catch {
      const saved = localStorage.getItem("risklocker_benefit_card_presets");
      const list: BenefitCardStyle[] = saved ? JSON.parse(saved) : [];
      const updated = list.filter((p) => p.id !== preset.id);
      try {
        localStorage.setItem("risklocker_benefit_card_presets", JSON.stringify(updated));
      } catch {}
      await refreshPresets(systemPresets[0]?.id || "masonry-flow");
      setPendingDeletePreset(null);
      toast(`Preset "${preset.name}" removed locally.`, "success");
    }
  }

  // Toggle single component for a given section
  function toggleComponentVisibility(section: BenefitSectionKey, comp: keyof SectionComponentVisibility) {
    const norm = normalizeSectionVisibility(customStyle.sectionVisibility, customStyle);
    const updatedSec: SectionComponentVisibility = {
      ...norm[section],
      [comp]: !norm[section][comp],
    };
    const updatedVis: BenefitSectionVisibility = {
      ...norm,
      [section]: updatedSec,
    };
    updateCustomStyle({
      sectionVisibility: updatedVis,
    });
  }

  // Bulk toggle for a given section
  function setSectionAllVisibility(section: BenefitSectionKey, value: boolean) {
    const norm = normalizeSectionVisibility(customStyle.sectionVisibility, customStyle);
    const updatedSec: SectionComponentVisibility = {
      showAsset: value,
      showTitle: value,
      showCoverage: value,
      showDescription: value,
      showCost: value,
    };
    const updatedVis: BenefitSectionVisibility = {
      ...norm,
      [section]: updatedSec,
    };
    updateCustomStyle({
      sectionVisibility: updatedVis,
    });
  }

  // Render Shape Style Helper
  function getCardRadius(shape: BenefitCardStyle["shape"]) {
    switch (shape) {
      case "racetrack": return "999px";
      case "oval": return "24px / 14px";
      case "soft": return "12px";
      case "square": return "0px";
      case "rounded":
      default:
        return "8px";
    }
  }

  function getCardShadow(elevation: BenefitCardStyle["elevation"]) {
    switch (elevation) {
      case "shadow": return "0 4px 12px rgba(0, 0, 0, 0.08), 0 1px 3px rgba(0,0,0,0.04)";
      case "lift": return "0 8px 20px rgba(0, 0, 0, 0.12)";
      case "flat":
      default:
        return "none";
    }
  }

  // 3-Section 5-Attribute Mock Data (Default, Added Add-ons, Available Add-ons)
  const SAMPLE_3SEC_BENEFITS = [
    // 1. Default Benefits (FOC)
    {
      id: "b1",
      label: "Own Damage",
      sectionKind: "default" as const,
      category: "default" as const,
      coverage: "RM 50,000.00",
      description: "Accidental collision, overturning, fire, explosion & theft protection.",
      cost: "Included (FOC)",
      costStatus: "foc" as const,
    },
    {
      id: "b2",
      label: "Third Party Bodily Injury",
      sectionKind: "default" as const,
      category: "default" as const,
      coverage: "Statutory Unlimited",
      description: "Unlimited coverage for third-party injury, hospitalization & accidental death.",
      cost: "Included (FOC)",
      costStatus: "foc" as const,
    },
    {
      id: "b3",
      label: "Third Party Property Damage",
      sectionKind: "default" as const,
      category: "default" as const,
      coverage: "RM 3,000,000.00",
      description: "Third-party vehicle, roadside fixture, and public property damage.",
      cost: "Included (FOC)",
      costStatus: "foc" as const,
    },
    {
      id: "b4",
      label: "Emergency Towing Assistance",
      sectionKind: "default" as const,
      category: "default" as const,
      coverage: "200 km / RM 500",
      description: "24/7 unlimited breakdown roadside towing to nearest authorized workshop.",
      cost: "Included (FOC)",
      costStatus: "foc" as const,
    },
    // 2. Added Add-ons (Selected Extras)
    {
      id: "b5",
      label: "Windscreen & Glass Protection",
      sectionKind: "addedAddons" as const,
      category: "addon" as const,
      coverage: "RM 1,000.00",
      description: "Repair & replacement of front, rear and all side door glass with 0% excess.",
      cost: "+RM 150.00",
      costStatus: "paid" as const,
    },
    {
      id: "b6",
      label: "Special Perils (Flood & Storm)",
      sectionKind: "addedAddons" as const,
      category: "addon" as const,
      coverage: "RM 50,000.00",
      description: "Full protection against floods, typhoons, landslides, fallen trees & tempests.",
      cost: "+RM 125.00",
      costStatus: "paid" as const,
    },
    // 3. Add-on Section (Available Optional Add-ons)
    {
      id: "b7",
      label: "Driver Passenger Protector (DPP)",
      sectionKind: "optionalAddons" as const,
      category: "addon" as const,
      coverage: "RM 20,000.00",
      description: "Personal accident, accidental death, disablement & medical reimbursement.",
      cost: "RM 70.00 / yr",
      costStatus: "paid" as const,
    },
    {
      id: "b8",
      label: "Legal Liability to Passengers",
      sectionKind: "optionalAddons" as const,
      category: "addon" as const,
      coverage: "Statutory Unlimited",
      description: "Legal protection against third-party negligence lawsuits by passengers.",
      cost: "RM 20.00 / yr",
      costStatus: "paid" as const,
    },
  ];

  // Active preview list: blend real DB Global Benefits with 3-section structure
  const previewItems = useMemo(() => {
    if (globalBenefits.length) {
      const defs = globalBenefits.filter((gb) => (gb.category || (gb.sort_order <= 11 ? "default" : "addon")) === "default").slice(0, 4);
      const addeds = globalBenefits.filter((gb) => (gb.category || (gb.sort_order <= 11 ? "default" : "addon")) !== "default").slice(0, 2);
      const optionals = globalBenefits.filter((gb) => (gb.category || (gb.sort_order <= 11 ? "default" : "addon")) !== "default").slice(2, 4);

      const mappedDefs = defs.map((gb, idx) => ({
        id: gb.id,
        label: gb.label || SAMPLE_3SEC_BENEFITS[idx].label,
        sectionKind: "default" as const,
        category: "default" as const,
        coverage: gb.variants?.[0] || SAMPLE_3SEC_BENEFITS[idx].coverage,
        description: gb.description || SAMPLE_3SEC_BENEFITS[idx].description,
        cost: "Included (FOC)",
        costStatus: "foc" as const,
        asset_url: gb.default_asset?.url || null,
      }));

      const mappedAddeds = addeds.map((gb, idx) => ({
        id: gb.id,
        label: gb.label || SAMPLE_3SEC_BENEFITS[4 + idx].label,
        sectionKind: "addedAddons" as const,
        category: "addon" as const,
        coverage: gb.variants?.[0] ? `Limit: ${gb.variants[0]}` : SAMPLE_3SEC_BENEFITS[4 + idx].coverage,
        description: gb.description || SAMPLE_3SEC_BENEFITS[4 + idx].description,
        cost: SAMPLE_3SEC_BENEFITS[4 + idx].cost,
        costStatus: "paid" as const,
        asset_url: gb.default_asset?.url || null,
      }));

      const mappedOptionals = optionals.map((gb, idx) => ({
        id: gb.id,
        label: gb.label || SAMPLE_3SEC_BENEFITS[6 + idx].label,
        sectionKind: "optionalAddons" as const,
        category: "addon" as const,
        coverage: gb.variants?.[0] ? `Limit: ${gb.variants[0]}` : SAMPLE_3SEC_BENEFITS[6 + idx].coverage,
        description: gb.description || SAMPLE_3SEC_BENEFITS[6 + idx].description,
        cost: SAMPLE_3SEC_BENEFITS[6 + idx].cost,
        costStatus: "paid" as const,
        asset_url: gb.default_asset?.url || null,
      }));

      return [...mappedDefs, ...mappedAddeds, ...mappedOptionals];
    }
    return SAMPLE_3SEC_BENEFITS.map((item) => ({ ...item, asset_url: null }));
  }, [globalBenefits]);

  // Current normalized visibility map
  const activeVisibility = useMemo(() => {
    return normalizeSectionVisibility(customStyle.sectionVisibility, customStyle);
  }, [customStyle]);

  function renderBenefitCardPreview(benefit: (typeof previewItems)[0]) {
    const isDark = customStyle.bgColor === "#0f172a" || customStyle.bgColor === "#1b1717";
    const textColor = customStyle.titleColor || (isDark ? "#ffffff" : customStyle.textColor);
    const subTextColor = customStyle.descColor || (isDark ? "#94a3b8" : "#64748b");
    const covSize = customStyle.coverageSize || 11;
    const covColor = customStyle.coverageColor || (isDark ? "#34d399" : "#10b981");
    const descSize = customStyle.descSize || 9;
    const descColor = customStyle.descColor || (isDark ? "#94a3b8" : "#64748b");
    const costSize = customStyle.costSize || 9;
    const customCostColor = customStyle.costColor;
    const customCostBg = customStyle.costBgColor;

    const renderCostBadge = (costText: string, isDef: boolean) => {
      if (customCostBg || customCostColor) {
        return (
          <span
            style={{
              fontSize: `${costSize}px`,
              color: customCostColor || undefined,
              backgroundColor: customCostBg || undefined,
              borderColor: customCostBg || undefined,
            }}
            className="inline-block rounded px-2 py-0.5 font-bold border leading-tight"
          >
            {costText}
          </span>
        );
      }
      if (customStyle.valueBadgeStyle === "green" || (isDef && customStyle.valueBadgeStyle !== "red")) {
        return (
          <span style={{ fontSize: `${costSize}px` }} className="inline-block rounded px-2 py-0.5 font-bold border bg-emerald-50 text-emerald-700 border-emerald-200">
            {costText}
          </span>
        );
      }
      if (customStyle.valueBadgeStyle === "pill") {
        return (
          <span style={{ fontSize: `${costSize}px` }} className="inline-block rounded-full px-2.5 py-0.5 font-bold bg-slate-900 text-white">
            {costText}
          </span>
        );
      }
      if (customStyle.valueBadgeStyle === "subtle") {
        return (
          <span style={{ fontSize: `${costSize}px` }} className="inline-block rounded px-2 py-0.5 font-bold border bg-neutral-100 text-neutral-700 border-neutral-200">
            {costText}
          </span>
        );
      }
      return (
        <span style={{ fontSize: `${costSize}px` }} className={`inline-block rounded px-2 py-0.5 font-bold border ${isDark ? "bg-red-950/40 text-red-300 border-red-800/50" : "bg-red-50 text-red-600 border-red-200"}`}>
          {costText}
        </span>
      );
    };

    // 5-component visibility resolution for this specific section
    const secVis = activeVisibility[benefit.sectionKind];
    const showAsset = secVis.showAsset;
    const showTitle = secVis.showTitle;
    const showCoverage = secVis.showCoverage;
    const showDescription = secVis.showDescription;
    const showCost = secVis.showCost;

    const isDefault = benefit.sectionKind === "default";
    const isAdded = benefit.sectionKind === "addedAddons";

    // If all 5 components are switched off for this section
    const allHidden = !showAsset && !showTitle && !showCoverage && !showDescription && !showCost;

    const descClampClass =
      customStyle.descMaxLines === 1 ? "line-clamp-1" :
      customStyle.descMaxLines === 2 ? "line-clamp-2" :
      customStyle.descMaxLines === 3 ? "line-clamp-3" :
      customStyle.descMaxLines === 4 ? "line-clamp-4" :
      customStyle.descMaxLines === 5 ? "line-clamp-5" :
      customStyle.descMaxLines === 0 ? "" : "line-clamp-4";

    const titleWrapClass =
      customStyle.textWrap === "truncate" ? "truncate" :
      customStyle.textWrap === "wrap" ? "line-clamp-2 leading-tight break-words" :
      "leading-tight break-words";

    if (allHidden) {
      return (
        <div
          key={benefit.id}
          style={{
            borderRadius: getCardRadius(customStyle.shape),
            borderColor: customStyle.borderColor,
            borderWidth: `${customStyle.borderWidth}px`,
            borderStyle: "dashed",
          }}
          className="p-3 text-center text-xs text-[var(--rl-text-muted)] bg-neutral-50/50"
        >
          <span className="italic opacity-60">All 5 card components hidden for this section</span>
        </div>
      );
    }

    // 1. Signature 2-Column or Masonry (Merged 2-Column)
    if (customStyle.layout === "merged-2col" || customStyle.layout === "masonry") {
      return (
        <div
          key={benefit.id}
          style={{
            borderRadius: getCardRadius(customStyle.shape),
            boxShadow: getCardShadow(customStyle.elevation),
            backgroundColor: customStyle.bgColor,
            borderColor: customStyle.borderColor,
            borderWidth: `${customStyle.borderWidth}px`,
            borderStyle: customStyle.borderStyle,
            minHeight: customStyle.uniformHeight ? `${customStyle.uniformHeight}px` : "auto",
            ...(customStyle.layout === "masonry" ? { breakInside: "avoid" as const, marginBottom: "12px" } : {}),
          }}
          className={`flex flex-col justify-between p-3.5 transition-all ${
            isAdded
              ? isDark ? "border-amber-500/40 bg-amber-950/10" : "border-amber-300/80 bg-amber-50/20"
              : benefit.sectionKind === "optionalAddons"
              ? isDark ? "border-sky-500/40 bg-sky-950/10" : "border-sky-200 bg-sky-50/20"
              : ""
          }`}
        >
          {/* Row 1: Full-Width Title (no redundant category badge) */}
          {showTitle && (
            <div className="mb-2 pb-1.5 border-b border-black/5 dark:border-white/10">
              <h5
                style={{
                  fontSize: `${customStyle.titleSize}px`,
                  fontWeight: customStyle.titleWeight === "bold" ? 700 : customStyle.titleWeight === "semibold" ? 600 : 500,
                  color: textColor,
                }}
                className={titleWrapClass}
                title={benefit.label}
              >
                {benefit.label}
              </h5>
            </div>
          )}

          {/* Row 2: Image Left + Details Stack Right */}
          <div className="flex items-start gap-3 min-h-0 flex-1">
            {/* Benefit Image (Component 1) */}
            {showAsset && (
              <div
                style={{
                  width: `${customStyle.iconSize}px`,
                  height: `${customStyle.iconSize}px`,
                  borderRadius: customStyle.iconPadShape === "circle" ? "999px" : customStyle.iconPadShape === "box" ? "6px" : "0px",
                  backgroundColor:
                    customStyle.iconPadShape === "dark"
                      ? "#020617"
                      : customStyle.iconPadShape === "box" || customStyle.iconPadShape === "circle"
                      ? isDark ? "#1e293b" : "#f1f5f9"
                      : "transparent",
                }}
                className="grid place-items-center shrink-0 overflow-hidden border border-black/5"
              >
                {benefit.asset_url ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={fileUrl(benefit.asset_url)}
                    alt={benefit.label}
                    style={{
                      width: `${customStyle.iconSize}px`,
                      height: `${customStyle.iconSize}px`,
                      objectFit: customStyle.imageFit,
                    }}
                    className="transition-all"
                  />
                ) : isDefault ? (
                  <ShieldCheck
                    size={customStyle.iconSize * 0.58}
                    weight="bold"
                    className={customStyle.iconPadShape === "dark" ? "text-white" : isDark ? "text-white" : "text-[var(--rl-black)]"}
                  />
                ) : (
                  <Sparkle
                    size={customStyle.iconSize * 0.58}
                    weight="bold"
                    className={customStyle.iconPadShape === "dark" ? "text-white" : isAdded ? "text-[var(--rl-red)]" : "text-sky-600"}
                  />
                )}
              </div>
            )}

            {/* Right Column: Coverage, Description, Cost */}
            <div className="flex-1 min-w-0 flex flex-col justify-start">
              {/* Coverage Info (Component 3) */}
              {showCoverage && (
                <span
                  className="font-bold tracking-tight leading-tight truncate"
                  style={{ fontSize: `${covSize}px`, color: covColor }}
                >
                  {benefit.coverage}
                </span>
              )}

              {/* Description (Component 4) */}
              {showDescription && benefit.description && (
                <p
                  style={{
                    color: descColor,
                    fontSize: `${descSize}px`,
                    fontWeight: customStyle.descWeight ? (customStyle.descWeight === "bold" ? 700 : customStyle.descWeight === "semibold" ? 600 : customStyle.descWeight === "medium" ? 500 : 400) : undefined,
                  }}
                  className={`leading-snug mt-0.5 ${descClampClass}`}
                >
                  {benefit.description}
                </p>
              )}

              {/* Costing (Component 5) */}
              {showCost && (
                <div className="mt-1.5 flex items-center gap-1.5">
                  {renderCostBadge(benefit.cost, isDefault)}
                </div>
              )}
            </div>
          </div>
        </div>
      );
    }

    // 2. Vertical Tile Layout
    if (customStyle.layout === "tile") {
      return (
        <div
          key={benefit.id}
          style={{
            borderRadius: getCardRadius(customStyle.shape),
            boxShadow: getCardShadow(customStyle.elevation),
            backgroundColor: customStyle.bgColor,
            borderColor: customStyle.borderColor,
            borderWidth: `${customStyle.borderWidth}px`,
            borderStyle: customStyle.borderStyle,
            minHeight: customStyle.uniformHeight ? `${customStyle.uniformHeight}px` : "auto",
          }}
          className="flex flex-col items-center text-center justify-between p-4 transition-all"
        >
          {showAsset && (
            <div
              style={{
                width: `${customStyle.iconSize}px`,
                height: `${customStyle.iconSize}px`,
                borderRadius: customStyle.iconPadShape === "circle" ? "999px" : "6px",
                backgroundColor: isDark ? "#1e293b" : "#f1f5f9",
              }}
              className="grid place-items-center shrink-0 overflow-hidden mb-2"
            >
              {benefit.asset_url ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={fileUrl(benefit.asset_url)} alt="" style={{ width: "100%", height: "100%", objectFit: customStyle.imageFit }} />
              ) : isDefault ? (
                <ShieldCheck size={customStyle.iconSize * 0.55} weight="bold" className="text-[var(--rl-black)]" />
              ) : (
                <Sparkle size={customStyle.iconSize * 0.55} weight="bold" className="text-[var(--rl-red)]" />
              )}
            </div>
          )}

          {showTitle && (
            <h5
              style={{ fontSize: `${customStyle.titleSize}px`, color: textColor }}
              className={`font-bold w-full ${titleWrapClass}`}
            >
              {benefit.label}
            </h5>
          )}

          {showCoverage && (
            <span style={{ fontSize: `${covSize}px`, color: covColor }} className="font-bold mt-0.5 block truncate w-full">
              {benefit.coverage}
            </span>
          )}

          {showDescription && benefit.description && (
            <p
              style={{
                color: descColor,
                fontSize: `${descSize}px`,
                fontWeight: customStyle.descWeight ? (customStyle.descWeight === "bold" ? 700 : customStyle.descWeight === "semibold" ? 600 : customStyle.descWeight === "medium" ? 500 : 400) : undefined,
              }}
              className={`mt-1 w-full leading-snug ${descClampClass}`}
            >
              {benefit.description}
            </p>
          )}

          {showCost && (
            <div className="mt-2">
              {renderCostBadge(benefit.cost, isDefault)}
            </div>
          )}
        </div>
      );
    }

    // 3. Horizontal Split Layout
    if (customStyle.layout === "horizontal") {
      return (
        <div
          key={benefit.id}
          style={{
            borderRadius: getCardRadius(customStyle.shape),
            boxShadow: getCardShadow(customStyle.elevation),
            backgroundColor: customStyle.bgColor,
            borderColor: customStyle.borderColor,
            borderWidth: `${customStyle.borderWidth}px`,
            borderStyle: customStyle.borderStyle,
            minHeight: customStyle.uniformHeight ? `${customStyle.uniformHeight}px` : "auto",
          }}
          className="flex items-center justify-between p-3 transition-all gap-3"
        >
          <div className="flex items-center gap-3 min-w-0 flex-1">
            {showAsset && (
              <div
                style={{ width: `${customStyle.iconSize}px`, height: `${customStyle.iconSize}px` }}
                className="grid place-items-center rounded bg-neutral-100 shrink-0 overflow-hidden"
              >
                {benefit.asset_url ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={fileUrl(benefit.asset_url)} alt="" style={{ width: "100%", height: "100%", objectFit: customStyle.imageFit }} />
                ) : isDefault ? (
                  <ShieldCheck size={customStyle.iconSize * 0.55} weight="bold" className="text-[var(--rl-black)]" />
                ) : (
                  <Sparkle size={customStyle.iconSize * 0.55} weight="bold" className="text-[var(--rl-red)]" />
                )}
              </div>
            )}
            <div className="min-w-0 flex-1">
              {showTitle && (
                <h5 style={{ fontSize: `${customStyle.titleSize}px`, color: textColor }} className="font-bold truncate">
                  {benefit.label}
                </h5>
              )}
              {showCoverage && (
                <span style={{ fontSize: `${covSize}px`, color: covColor }} className="font-bold block truncate">
                  {benefit.coverage}
                </span>
              )}
              {showDescription && (
                <p
                  style={{
                    color: descColor,
                    fontSize: `${descSize}px`,
                    fontWeight: customStyle.descWeight ? (customStyle.descWeight === "bold" ? 700 : customStyle.descWeight === "semibold" ? 600 : customStyle.descWeight === "medium" ? 500 : 400) : undefined,
                  }}
                  className="truncate leading-snug"
                >
                  {benefit.description}
                </p>
              )}
            </div>
          </div>
          {showCost && (
            <div className="shrink-0">
              {renderCostBadge(benefit.cost, isDefault)}
            </div>
          )}
        </div>
      );
    }

    // 4. Compact Minimalist Row
    return (
      <div
        key={benefit.id}
        style={{
          borderRadius: getCardRadius(customStyle.shape),
          boxShadow: getCardShadow(customStyle.elevation),
          backgroundColor: customStyle.bgColor,
          borderColor: customStyle.borderColor,
          borderWidth: `${customStyle.borderWidth}px`,
          borderStyle: customStyle.borderStyle,
          minHeight: customStyle.uniformHeight ? `${customStyle.uniformHeight}px` : "auto",
        }}
        className="flex items-center justify-between px-3.5 py-2 transition-all gap-2"
      >
        <div className="flex items-center gap-2.5 min-w-0 flex-1">
          {showAsset && (
            <div
              style={{ width: `${Math.min(customStyle.iconSize, 32)}px`, height: `${Math.min(customStyle.iconSize, 32)}px` }}
              className="grid place-items-center rounded bg-neutral-100 shrink-0 overflow-hidden"
            >
              {benefit.asset_url ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={fileUrl(benefit.asset_url)} alt="" style={{ width: "100%", height: "100%", objectFit: customStyle.imageFit }} />
              ) : (
                <ShieldCheck size={16} weight="bold" className="text-[var(--rl-black)]" />
              )}
            </div>
          )}
          <div className="min-w-0 flex-1">
            {showTitle && (
              <h5 style={{ fontSize: `${customStyle.titleSize}px`, color: textColor }} className="font-bold truncate">
                {benefit.label}
              </h5>
            )}
            {showCoverage && (
              <span className="text-[10.5px] font-bold text-[var(--rl-red)] truncate block">
                {benefit.coverage}
              </span>
            )}
          </div>
        </div>
        {showCost && (
          <span className="shrink-0 text-[9.5px] font-bold rounded px-1.5 py-0.5 bg-red-50 text-red-600 border border-red-200">
            {benefit.cost}
          </span>
        )}
      </div>
    );
  }

  const isCurrentSystemModified = customStyle.is_system_modified || (!customStyle.is_custom && typeof window !== "undefined" && Boolean(localStorage.getItem("risklocker_benefit_preset_overrides")?.includes(customStyle.id)));

  const isDocked = typeof window !== "undefined" && window.location.search.includes("docked=true");

  const content = (
    <>
      <section className={`grid gap-6 ${isDocked ? 'p-2' : ''}`}>
        {/* Top Header */}
        {/* Top Header */}
        {!isDocked ? (
        <header className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="mb-2 text-[11px] font-bold uppercase tracking-[0.14em] text-[var(--rl-red)]">Builder</p>
            <h1 className="m-0 font-[var(--font-manrope)] text-[30px] font-bold text-[var(--rl-text-strong)]">Benefit Templates</h1>
            <p className="mt-1 text-[14px] text-[var(--rl-text-muted)]">
              Design, preview, and configure benefit card component styles and 3-section visibility for quotation displays.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {saveStatus === "saving" ? (
              <span className="flex items-center gap-1.5 rounded-full bg-amber-50 border border-amber-200 px-2.5 py-1 text-[11px] font-bold text-amber-700 animate-pulse shadow-2xs">
                <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
                <span>Saving changes...</span>
              </span>
            ) : saveStatus === "saved" ? (
              <span className="flex items-center gap-1.5 rounded-full bg-emerald-50 border border-emerald-200 px-2.5 py-1 text-[11px] font-bold text-emerald-700 shadow-2xs">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                <span>All changes saved to database</span>
              </span>
            ) : null}

            {isCurrentSystemModified && (
              <Button variant="secondary" size="sm" icon={<ArrowCounterClockwise size={14} />} onClick={resetCurrentPreset}>
                Reset to Default
              </Button>
            )}
            <Button variant="secondary" size="sm" icon={<FloppyDisk size={14} />} onClick={saveCurrentPreset}>
              Save Changes to Preset
            </Button>
            <Button variant="secondary" size="sm" icon={<CopySimple size={14} />} onClick={saveAsNewBenefitPreset}>
              Save as New Preset
            </Button>
            <Button size="sm" icon={<Star size={14} weight="fill" />} onClick={setAsDefaultBenefitPreset}>
              Set as Default Template
            </Button>
          </div>
        </header>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-2 p-2 bg-slate-100 rounded border border-slate-200">
             <div className="flex items-center gap-2">
               {saveStatus === "saving" ? (
                 <span className="flex items-center gap-1.5 rounded-full bg-amber-50 border border-amber-200 px-2.5 py-1 text-[11px] font-bold text-amber-700 animate-pulse shadow-2xs">
                   <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
                   <span>Saving changes...</span>
                 </span>
               ) : saveStatus === "saved" ? (
                 <span className="flex items-center gap-1.5 rounded-full bg-emerald-50 border border-emerald-200 px-2.5 py-1 text-[11px] font-bold text-emerald-700 shadow-2xs">
                   <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                   <span>All changes saved</span>
                 </span>
               ) : null}
             </div>
             <div className="flex items-center gap-2">
               {isCurrentSystemModified && (
                 <Button variant="secondary" size="sm" icon={<ArrowCounterClockwise size={14} />} onClick={resetCurrentPreset}>
                   Reset
                 </Button>
               )}
               <Button variant="secondary" size="sm" icon={<FloppyDisk size={14} />} onClick={saveCurrentPreset}>
                 Save Changes
               </Button>
               <Button variant="secondary" size="sm" icon={<CopySimple size={14} />} onClick={saveAsNewBenefitPreset}>
                 Save as New
               </Button>
               <Button size="sm" icon={<Star size={14} weight="fill" />} onClick={setAsDefaultBenefitPreset}>
                 Set as Default
               </Button>
             </div>
          </div>
        )}

        {!isDocked && <BuilderNav />}

        {/* Top Subtabs Navigation: Quotation Templates vs Benefit Templates */}
        {!isDocked && (
        <div className="flex items-center gap-2 border-b border-[var(--rl-border)] pb-2">
          <Link
            href={"/builder/templates/quotation-templates" as Route}
            className="flex items-center gap-2 rounded-t-[var(--rl-radius-sm)] border border-transparent bg-transparent px-4 py-2 text-xs font-bold text-[var(--rl-text-muted)] transition-all hover:bg-neutral-100 hover:text-[var(--rl-text-strong)]"
          >
            <FilePdf size={16} weight="bold" />
            <span>Quotation Templates</span>
          </Link>

          <Link
            href={"/builder/templates/benefit-templates" as Route}
            className="flex items-center gap-2 rounded-t-[var(--rl-radius-sm)] bg-[var(--rl-black)] px-4 py-2 text-xs font-bold text-white shadow-sm transition-all"
          >
            <ShieldCheck size={16} weight="bold" />
            <span>Benefit Templates</span>
            <span className="ml-1 rounded-full bg-white/20 px-1.5 py-0.5 text-[10px] font-bold text-white">
              {systemPresets.length + customPresets.length}
            </span>
          </Link>
        </div>
        )}

        {/* BENEFIT CARD COMPONENT TEMPLATES DESIGNER */}
        <div className="space-y-6">
          {/* Presets Organized into 2 Distinct Rows (System vs Custom) */}
          <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-5 shadow-sm space-y-4">
            {/* Row 1: System Presets */}
            <div>
              <div className="flex items-center justify-between mb-2">
                <h3 className="text-xs font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                  System Presets (Permanent)
                </h3>
                <span className="text-[11px] text-[var(--rl-text-muted)]">Out-of-the-box templates · Click to select & customize</span>
              </div>

              <div className="flex flex-wrap gap-2">
                {systemPresets.map((preset) => {
                  const isCurrent = preset.id === selectedPresetId;
                  const isModified = preset.is_system_modified;
                  return (
                    <button
                      key={preset.id}
                      type="button"
                      onClick={() => handleSelectPreset(preset)}
                      className={`flex items-center gap-2 rounded-[var(--rl-radius-sm)] px-3.5 py-2 text-xs font-semibold transition-all ${
                        isCurrent
                          ? "bg-[var(--rl-black)] text-white shadow-sm ring-1 ring-[var(--rl-black)]"
                          : "border border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-strong)] hover:border-[var(--rl-text-muted)]"
                      }`}
                    >
                      <PaintBrush size={14} className={isCurrent ? "text-white" : "text-[var(--rl-text-muted)]"} />
                      <span>{preset.name}</span>
                      {preset.is_default && (
                        <span className={`rounded px-1.5 py-0.2 text-[9px] font-bold uppercase ${isCurrent ? "bg-white/20 text-white" : "bg-neutral-200 text-neutral-800"}`}>
                          Default
                        </span>
                      )}
                      {isModified && (
                        <span className={`rounded px-1.5 py-0.2 text-[9px] font-bold uppercase ${isCurrent ? "bg-amber-400 text-black" : "bg-amber-100 text-amber-800 border border-amber-300"}`}>
                          Modified
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Row 2: Custom Saved Presets */}
            <div className="border-t border-[var(--rl-border)] pt-3">
              <div className="flex items-center justify-between mb-2">
                <h3 className="text-xs font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                  Custom Saved Presets ({customPresets.length})
                </h3>
                <span className="text-[11px] text-[var(--rl-text-muted)]">User-created styles saved in browser</span>
              </div>

              {customPresets.length ? (
                <div className="flex flex-wrap gap-2">
                  {customPresets.map((preset) => {
                    const isCurrent = preset.id === selectedPresetId;
                    return (
                      <div
                        key={preset.id}
                        className={`flex items-center rounded-[var(--rl-radius-sm)] border text-xs font-semibold transition-all ${
                          isCurrent
                            ? "border-[var(--rl-black)] bg-[var(--rl-black)] text-white shadow-sm ring-1 ring-[var(--rl-black)]"
                            : "border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-strong)] hover:border-[var(--rl-text-muted)]"
                        }`}
                      >
                        <button
                          type="button"
                          onClick={() => handleSelectPreset(preset)}
                          className="flex items-center gap-2 px-3 py-2 text-left"
                        >
                          <Sparkle size={14} className={isCurrent ? "text-white" : "text-[var(--rl-red)]"} />
                          <span>{preset.name}</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => setPendingDeletePreset(preset)}
                          title={`Delete preset ${preset.name}`}
                          className={`px-2 py-2 text-xs transition-colors hover:text-red-500 ${isCurrent ? "text-white/70 hover:text-white" : "text-neutral-400"}`}
                        >
                          <Trash size={13} weight="bold" />
                        </button>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className="flex items-center justify-between rounded-[var(--rl-radius-sm)] border border-dashed border-[var(--rl-border)] bg-[#fafafa] px-4 py-3 text-xs text-[var(--rl-text-muted)]">
                  <span>No custom presets saved yet. Customize any style and click &quot;Save as New Preset&quot; above.</span>
                  <Button variant="secondary" size="sm" icon={<Plus size={13} />} onClick={saveAsNewBenefitPreset}>
                    Create Preset
                  </Button>
                </div>
              )}
            </div>
          </div>

          {/* Customizer + Live Preview 2-Column Split */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            {/* Left Column (5 cols): Style Controls & 3-Section 5-Component Visibility */}
            <div className="lg:col-span-5 space-y-4">
              {/* SECTION COMPONENT VISIBILITY (QUOTATION SYNC) */}
              <div className="rounded-[var(--rl-radius)] border-2 border-[var(--rl-red)] bg-[var(--rl-surface)] p-4 shadow-sm space-y-4">
                <div className="flex items-center justify-between border-b border-[var(--rl-border)] pb-2.5">
                  <div>
                    <h4 className="text-xs font-bold uppercase tracking-wider text-[var(--rl-red)] flex items-center gap-1.5">
                      <ShieldCheck size={16} weight="bold" />
                      <span>3-Section Component Visibility</span>
                    </h4>
                    <p className="text-[11px] text-[var(--rl-text-muted)] mt-0.5">
                      Control which of the 5 card elements appear in each quotation section.
                    </p>
                  </div>
                  <Tooltip content="Configures which of the 5 elements (Image, Title, Coverage, Description, Costing) display in the 3 quotation benefit sections.">
                    <Info size={14} className="text-[var(--rl-text-muted)]" />
                  </Tooltip>
                </div>

                {/* 3 Section Selector Tabs */}
                <div className="grid grid-cols-3 gap-1 rounded-[var(--rl-radius-sm)] bg-neutral-100 p-1 text-xs font-bold">
                  {[
                    { key: "default" as const, label: "1. Default Benefits", sub: "FOC" },
                    { key: "addedAddons" as const, label: "2. Added Add-ons", sub: "Extras" },
                    { key: "optionalAddons" as const, label: "3. Optional Add-ons", sub: "Available" },
                  ].map((tab) => {
                    const isActive = activeSectionTab === tab.key;
                    return (
                      <button
                        key={tab.key}
                        type="button"
                        onClick={() => setActiveSectionTab(tab.key)}
                        className={`rounded-[var(--rl-radius-sm)] px-2 py-2 text-center transition-all ${
                          isActive
                            ? "bg-white text-[var(--rl-text-strong)] shadow-xs"
                            : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                        }`}
                      >
                        <div className="leading-tight">{tab.label}</div>
                        <div className={`text-[9px] font-semibold mt-0.5 ${isActive ? "text-[var(--rl-red)]" : "text-neutral-400"}`}>
                          {tab.sub}
                        </div>
                      </button>
                    );
                  })}
                </div>

                {/* Quick Toggle Helpers for active section */}
                <div className="flex items-center justify-between text-[11px] text-[var(--rl-text-muted)] px-1">
                  <span>
                    Configuring: <strong className="text-[var(--rl-text-strong)]">
                      {activeSectionTab === "default" ? "Default Benefits (FOC)" : activeSectionTab === "addedAddons" ? "Added Add-ons (Extras)" : "Available Optional Add-ons"}
                    </strong>
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setSectionAllVisibility(activeSectionTab, true)}
                      className="text-[10px] font-bold text-emerald-700 hover:underline"
                    >
                      All ON
                    </button>
                    <span>·</span>
                    <button
                      type="button"
                      onClick={() => setSectionAllVisibility(activeSectionTab, false)}
                      className="text-[10px] font-bold text-red-600 hover:underline"
                    >
                      All OFF
                    </button>
                  </div>
                </div>

                {/* 5 Component Switches for Active Section */}
                <div className="space-y-2">
                  {[
                    {
                      key: "showAsset" as const,
                      label: "1. Benefit Image / Icon",
                      desc: "High-resolution icon container or insurer artwork",
                      icon: <ImageSquare size={16} weight="bold" className="text-sky-600" />,
                    },
                    {
                      key: "showTitle" as const,
                      label: "2. Benefit Title / Header",
                      desc: "Main benefit endorsement name and typography styling",
                      icon: <TextT size={16} weight="bold" className="text-violet-600" />,
                    },
                    {
                      key: "showCoverage" as const,
                      label: "3. Coverage Info / Limit (RM)",
                      desc: "Sum insured limit or statutory unlimited entitlement",
                      icon: <ShieldCheck size={16} weight="bold" className="text-emerald-600" />,
                    },
                    {
                      key: "showDescription" as const,
                      label: "4. Benefit Description",
                      desc: "Explanatory legal coverage and terms bullet points",
                      icon: <Article size={16} weight="bold" className="text-amber-600" />,
                    },
                    {
                      key: "showCost" as const,
                      label: "5. Costing / Price Tag",
                      desc: "Included (FOC) badge or calculated annual premium fee",
                      icon: <CurrencyCircleDollar size={16} weight="bold" className="text-red-600" />,
                    },
                  ].map((comp) => {
                    const isEnabled = activeVisibility[activeSectionTab][comp.key];
                    return (
                      <div
                        key={comp.key}
                        onClick={() => toggleComponentVisibility(activeSectionTab, comp.key)}
                        className={`flex items-center justify-between p-3 rounded-[var(--rl-radius-sm)] border cursor-pointer select-none transition-all ${
                          isEnabled
                            ? "border-emerald-200 bg-emerald-50/30 hover:border-emerald-300"
                            : "border-neutral-200 bg-neutral-50/60 opacity-70 hover:opacity-100"
                        }`}
                      >
                        <div className="flex items-center gap-3 min-w-0 pr-2">
                          <div className="p-1.5 rounded bg-white shadow-2xs shrink-0 border border-black/5">
                            {comp.icon}
                          </div>
                          <div className="min-w-0">
                            <div className="text-xs font-bold text-[var(--rl-text-strong)] flex items-center gap-1.5">
                              <span>{comp.label}</span>
                              {isEnabled ? (
                                <Eye size={13} className="text-emerald-600" />
                              ) : (
                                <EyeSlash size={13} className="text-neutral-400" />
                              )}
                            </div>
                            <div className="text-[10.5px] text-[var(--rl-text-muted)] truncate">
                              {comp.desc}
                            </div>
                          </div>
                        </div>

                        {/* Interactive Toggle Pill */}
                        <div
                          className={`relative inline-flex h-5 w-10 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out ${
                            isEnabled ? "bg-emerald-600" : "bg-neutral-300"
                          }`}
                        >
                          <span
                            className={`pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow-sm ring-0 transition duration-200 ease-in-out ${
                              isEnabled ? "translate-x-5" : "translate-x-0"
                            }`}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Section 0: Layout Architecture & Presentation */}
              <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 shadow-sm space-y-3">
                <div className="flex items-center justify-between">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                    0. Layout Architecture & Flow
                  </h4>
                  <span className="rounded bg-red-50 border border-red-200 px-1.5 py-0.2 text-[9px] font-bold uppercase text-[var(--rl-red)]">
                    Dynamic Flow
                  </span>
                </div>

                <div className="grid grid-cols-2 gap-1.5 text-xs">
                  {[
                    { key: "merged-2col", label: "★ Signature 2-Col" },
                    { key: "masonry", label: "Masonry Flow" },
                    { key: "horizontal", label: "Horizontal Split" },
                    { key: "tile", label: "Vertical Grid Tile" },
                    { key: "compact", label: "Compact Row" },
                  ].map((item) => (
                    <button
                      key={item.key}
                      type="button"
                      onClick={() => updateCustomStyle({ layout: item.key as BenefitCardStyle["layout"] })}
                      className={`rounded-[var(--rl-radius-sm)] border p-2 text-center text-xs font-medium transition-all ${
                        customStyle.layout === item.key
                          ? "border-[var(--rl-black)] bg-[var(--rl-black)] text-white shadow-xs font-bold"
                          : "border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-strong)] hover:border-[var(--rl-text-muted)]"
                      }`}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Section 1: Container & Shape */}
              <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 shadow-sm space-y-3">
                <h4 className="text-xs font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                  1. Container Shape & Elevation
                </h4>

                <div>
                  <label className="block text-xs font-semibold text-[var(--rl-text-strong)]">Shape Style</label>
                  <div className="mt-1.5 grid grid-cols-3 gap-1.5 text-xs">
                    {[
                      { key: "rounded", label: "Rounded 8px" },
                      { key: "racetrack", label: "Racetrack (Pill)" },
                      { key: "soft", label: "Soft Card (12px)" },
                      { key: "oval", label: "Oval" },
                      { key: "square", label: "Square 0px" },
                    ].map((item) => (
                      <button
                        key={item.key}
                        type="button"
                        onClick={() => updateCustomStyle({ shape: item.key as BenefitCardStyle["shape"] })}
                        className={`rounded-[var(--rl-radius-sm)] border p-2 text-center text-xs font-medium transition-all ${
                          customStyle.shape === item.key
                            ? "border-[var(--rl-black)] bg-[var(--rl-black)] text-white shadow-xs font-bold"
                            : "border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-strong)] hover:border-[var(--rl-text-muted)]"
                        }`}
                      >
                        {item.label}
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-[var(--rl-text-strong)]">Elevation & Shadow</label>
                  <div className="mt-1.5 grid grid-cols-3 gap-1.5 text-xs">
                    {[
                      { key: "flat", label: "Flat (No Shadow)" },
                      { key: "shadow", label: "Subtle 3D Lift" },
                      { key: "lift", label: "Elevated 3D Card" },
                    ].map((item) => (
                      <button
                        key={item.key}
                        type="button"
                        onClick={() => updateCustomStyle({ elevation: item.key as BenefitCardStyle["elevation"] })}
                        className={`rounded-[var(--rl-radius-sm)] border p-2 text-center text-xs font-medium transition-all ${
                          customStyle.elevation === item.key
                            ? "border-[var(--rl-black)] bg-[var(--rl-black)] text-white font-bold"
                            : "border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-strong)] hover:border-[var(--rl-text-muted)]"
                        }`}
                      >
                        {item.label}
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-semibold text-[var(--rl-text-strong)]">
                      Uniform Height Across All Benefits
                    </label>
                    <span className="text-xs font-bold text-[var(--rl-text-muted)]">
                      {customStyle.uniformHeight ? `${customStyle.uniformHeight}px` : "Auto"}
                    </span>
                  </div>
                  <div className="mt-1.5 grid grid-cols-5 gap-1 text-xs">
                    {[
                      { val: 0, label: "Auto" },
                      { val: 68, label: "68px" },
                      { val: 84, label: "84px" },
                      { val: 96, label: "96px" },
                      { val: 112, label: "112px" },
                    ].map((item) => (
                      <button
                        key={item.val}
                        type="button"
                        onClick={() => updateCustomStyle({ uniformHeight: item.val })}
                        className={`rounded-[var(--rl-radius-sm)] border py-1.5 text-center text-xs font-medium transition-all ${
                          customStyle.uniformHeight === item.val
                            ? "border-[var(--rl-black)] bg-[var(--rl-black)] text-white font-bold"
                            : "border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-strong)] hover:border-[var(--rl-text-muted)]"
                        }`}
                      >
                        {item.label}
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              {/* Section 2: Asset / Image Fitting & Sizing (Up to 60px) */}
              <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 shadow-sm space-y-3">
                <div className="flex items-center justify-between">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                    2. Image Size & Asset Fit
                  </h4>
                  <Tooltip content="Choose how uploaded benefit artwork fits inside the icon container (contain vs cover crop) and size up to 60px">
                    <Info size={13} className="text-[var(--rl-text-muted)]" />
                  </Tooltip>
                </div>

                <div>
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-semibold text-[var(--rl-text-strong)]">Icon Artwork Size</label>
                    <span className="text-xs font-bold text-[var(--rl-red)]">{customStyle.iconSize}px</span>
                  </div>
                  <div className="mt-1.5 grid grid-cols-5 gap-1 text-xs">
                    {[28, 36, 44, 52, 60].map((size) => (
                      <button
                        key={size}
                        type="button"
                        onClick={() => updateCustomStyle({ iconSize: size })}
                        className={`rounded-[var(--rl-radius-sm)] border py-1.5 text-center text-xs font-medium transition-all ${
                          customStyle.iconSize === size
                            ? "border-[var(--rl-black)] bg-[var(--rl-black)] text-white font-bold"
                            : "border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-strong)] hover:border-[var(--rl-text-muted)]"
                        }`}
                      >
                        {size}px
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-[var(--rl-text-strong)]">
                    Image Behavior / Crop Ratio
                  </label>
                  <div className="mt-1.5 grid grid-cols-3 gap-1.5 text-xs">
                    {[
                      { key: "contain", label: "Contain (Fit all)" },
                      { key: "cover", label: "Cover (Crop to fill)" },
                      { key: "scale-down", label: "Original Scale" },
                    ].map((item) => (
                      <button
                        key={item.key}
                        type="button"
                        onClick={() => updateCustomStyle({ imageFit: item.key as BenefitCardStyle["imageFit"] })}
                        className={`rounded-[var(--rl-radius-sm)] border p-2 text-center text-xs font-medium transition-all ${
                          customStyle.imageFit === item.key
                            ? "border-[var(--rl-black)] bg-[var(--rl-black)] text-white font-bold"
                            : "border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-strong)] hover:border-[var(--rl-text-muted)]"
                        }`}
                      >
                        {item.label}
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-[var(--rl-text-strong)]">Icon Pad Background</label>
                  <div className="mt-1.5 grid grid-cols-4 gap-1 text-xs">
                    {[
                      { key: "box", label: "Gray Box" },
                      { key: "circle", label: "Circle Pad" },
                      { key: "dark", label: "Dark Pad" },
                      { key: "none", label: "No Pad" },
                    ].map((item) => (
                      <button
                        key={item.key}
                        type="button"
                        onClick={() => updateCustomStyle({ iconPadShape: item.key as BenefitCardStyle["iconPadShape"] })}
                        className={`rounded-[var(--rl-radius-sm)] border py-1.5 text-center text-xs font-medium transition-all ${
                          customStyle.iconPadShape === item.key
                            ? "border-[var(--rl-black)] bg-[var(--rl-black)] text-white font-bold"
                            : "border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-strong)] hover:border-[var(--rl-text-muted)]"
                        }`}
                      >
                        {item.label}
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              {/* Section 3: Typography, Colors & Badges */}
              <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 shadow-sm space-y-4">
                <div className="flex items-center justify-between">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                    3. Typography & Colors
                  </h4>
                  <span className="rounded bg-emerald-50 border border-emerald-200 px-1.5 py-0.5 text-[9px] font-bold uppercase text-emerald-700">
                    Granular Control
                  </span>
                </div>

                {/* Sub-item A: Benefit Title */}
                <div className="space-y-2 border-b border-black/5 pb-3">
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-bold text-[var(--rl-text-strong)] flex items-center gap-1.5">
                      <TextT size={14} className="text-violet-600" weight="bold" />
                      <span>Title Typography</span>
                    </label>
                    <span className="text-xs font-bold text-[var(--rl-red)]">{customStyle.titleSize}px</span>
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div>
                      <span className="block text-[11px] text-[var(--rl-text-muted)] mb-1">Font Size</span>
                      <div className="grid grid-cols-4 gap-1">
                        {[11, 12, 13, 14].map((size) => (
                          <button
                            key={size}
                            type="button"
                            onClick={() => updateCustomStyle({ titleSize: size })}
                            className={`rounded border py-1 text-center font-medium ${
                              customStyle.titleSize === size
                                ? "bg-[var(--rl-black)] text-white font-bold"
                                : "bg-[var(--rl-bg)] border-[var(--rl-border)] hover:border-neutral-400"
                            }`}
                          >
                            {size}px
                          </button>
                        ))}
                      </div>
                    </div>
                    <div>
                      <span className="block text-[11px] text-[var(--rl-text-muted)] mb-1">Title Text Wrap</span>
                      <div className="grid grid-cols-3 gap-1">
                        {[
                          { key: "truncate", label: "1 Row" },
                          { key: "wrap", label: "2 Rows" },
                          { key: "multi", label: "Multi-Row" },
                        ].map((item) => (
                          <button
                            key={item.key}
                            type="button"
                            onClick={() => updateCustomStyle({ textWrap: item.key as any })}
                            className={`rounded border py-1 text-center font-medium ${
                              customStyle.textWrap === item.key
                                ? "bg-[var(--rl-black)] text-white font-bold"
                                : "bg-[var(--rl-bg)] border-[var(--rl-border)] hover:border-neutral-400"
                            }`}
                          >
                            {item.label}
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>
                  <div>
                    <span className="block text-[11px] text-[var(--rl-text-muted)] mb-1">Title Color</span>
                    <div className="flex items-center gap-1.5">
                      {["#0f172a", "#1e293b", "#334155", "#1e3a8a", "#065f46", "#ffffff"].map((col) => (
                        <button
                          key={col}
                          type="button"
                          onClick={() => updateCustomStyle({ titleColor: col })}
                          className={`h-6 w-6 rounded-full border shadow-2xs transition-all ${
                            (customStyle.titleColor || "#0f172a") === col ? "ring-2 ring-[var(--rl-red)] ring-offset-2 scale-110" : "border-neutral-300"
                          }`}
                          style={{ backgroundColor: col }}
                          title={col}
                        />
                      ))}
                      <input
                        type="text"
                        value={customStyle.titleColor || "#0f172a"}
                        onChange={(e) => updateCustomStyle({ titleColor: e.target.value })}
                        className="h-6 w-20 rounded border border-[var(--rl-border)] px-1.5 text-[11px] font-mono uppercase bg-[var(--rl-bg)]"
                        placeholder="#0F172A"
                      />
                    </div>
                  </div>
                </div>

                {/* Sub-item B: Coverage Info / Limit */}
                <div className="space-y-2 border-b border-black/5 pb-3">
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-bold text-[var(--rl-text-strong)] flex items-center gap-1.5">
                      <ShieldCheck size={14} className="text-emerald-600" weight="bold" />
                      <span>Coverage Limit Typography</span>
                    </label>
                    <span className="text-xs font-bold text-emerald-600">{customStyle.coverageSize || 11}px</span>
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div>
                      <span className="block text-[11px] text-[var(--rl-text-muted)] mb-1">Text Size</span>
                      <div className="grid grid-cols-5 gap-1">
                        {[9, 10, 11, 12, 13].map((size) => (
                          <button
                            key={size}
                            type="button"
                            onClick={() => updateCustomStyle({ coverageSize: size })}
                            className={`rounded border py-1 text-center font-medium ${
                              (customStyle.coverageSize || 11) === size
                                ? "bg-[var(--rl-black)] text-white font-bold"
                                : "bg-[var(--rl-bg)] border-[var(--rl-border)] hover:border-neutral-400"
                            }`}
                          >
                            {size}px
                          </button>
                        ))}
                      </div>
                    </div>
                    <div>
                      <span className="block text-[11px] text-[var(--rl-text-muted)] mb-1">Coverage Color</span>
                      <div className="flex items-center gap-1.5 pt-0.5">
                        {["#10b981", "#0f172a", "#dc2626", "#1d4ed8", "#475569"].map((col) => (
                          <button
                            key={col}
                            type="button"
                            onClick={() => updateCustomStyle({ coverageColor: col })}
                            className={`h-6 w-6 rounded-full border shadow-2xs transition-all ${
                              (customStyle.coverageColor || "#10b981") === col ? "ring-2 ring-[var(--rl-red)] ring-offset-2 scale-110" : "border-neutral-300"
                            }`}
                            style={{ backgroundColor: col }}
                            title={col}
                          />
                        ))}
                        <input
                          type="text"
                          value={customStyle.coverageColor || "#10b981"}
                          onChange={(e) => updateCustomStyle({ coverageColor: e.target.value })}
                          className="h-6 w-20 rounded border border-[var(--rl-border)] px-1 text-[11px] font-mono uppercase bg-[var(--rl-bg)]"
                          placeholder="#10B981"
                        />
                      </div>
                    </div>
                  </div>
                </div>

                {/* Sub-item C: Short Description */}
                <div className="space-y-2 border-b border-black/5 pb-3">
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-bold text-[var(--rl-text-strong)] flex items-center gap-1.5">
                      <Article size={14} className="text-amber-600" weight="bold" />
                      <span>Short Description Typography</span>
                    </label>
                    <span className="text-xs font-bold text-slate-600">{customStyle.descSize || 9}px</span>
                  </div>
                  <div className="space-y-3 text-xs">
                    <div className="grid grid-cols-2 gap-2">
                      <div>
                        <span className="block text-[11px] text-[var(--rl-text-muted)] mb-1">Text Size</span>
                        <div className="grid grid-cols-7 gap-1">
                          {[8, 9, 10, 11, 12, 13, 14].map((size) => (
                            <button
                              key={size}
                              type="button"
                              onClick={() => updateCustomStyle({ descSize: size })}
                              className={`rounded border py-1 text-center font-medium ${
                                (customStyle.descSize || 9) === size
                                  ? "bg-[var(--rl-black)] text-white font-bold"
                                  : "bg-[var(--rl-bg)] border-[var(--rl-border)] hover:border-neutral-400"
                              }`}
                            >
                              {size}
                            </button>
                          ))}
                        </div>
                      </div>
                      <div>
                        <span className="block text-[11px] text-[var(--rl-text-muted)] mb-1">Text Color</span>
                        <div className="flex items-center gap-1.5 pt-0.5">
                          {["#0f172a", "#1e293b", "#334155", "#475569", "#64748b", "#000000"].map((col) => (
                            <button
                              key={col}
                              type="button"
                              onClick={() => updateCustomStyle({ descColor: col })}
                              className={`h-6 w-6 rounded-full border shadow-2xs transition-all ${
                                (customStyle.descColor || "#64748b") === col ? "ring-2 ring-[var(--rl-red)] ring-offset-2 scale-110" : "border-neutral-300"
                              }`}
                              style={{ backgroundColor: col }}
                              title={col}
                            />
                          ))}
                          <input
                            type="text"
                            value={customStyle.descColor || "#64748b"}
                            onChange={(e) => updateCustomStyle({ descColor: e.target.value })}
                            className="h-6 w-16 rounded border border-[var(--rl-border)] px-1 text-[10px] font-mono uppercase bg-[var(--rl-bg)]"
                            placeholder="#64748B"
                          />
                        </div>
                      </div>
                    </div>
                    <div>
                      <span className="block text-[11px] text-[var(--rl-text-muted)] mb-1">Font Weight</span>
                      <div className="grid grid-cols-4 gap-1">
                        {[
                          { key: "normal", label: "Normal (400)" },
                          { key: "medium", label: "Medium (500)" },
                          { key: "semibold", label: "Semibold (600)" },
                          { key: "bold", label: "Bold (700)" },
                        ].map((w) => (
                          <button
                            key={w.key}
                            type="button"
                            onClick={() => updateCustomStyle({ descWeight: w.key as any })}
                            className={`rounded border py-1 text-center font-medium ${
                              (customStyle.descWeight || "normal") === w.key
                                ? "bg-[var(--rl-black)] text-white font-bold"
                                : "bg-[var(--rl-bg)] border-[var(--rl-border)] hover:border-neutral-400"
                            }`}
                          >
                            {w.label}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div>
                      <span className="block text-[11px] text-[var(--rl-text-muted)] mb-1">Max Description Rows</span>
                      <div className="grid grid-cols-6 gap-1">
                        {[
                          { key: 1, label: "1 Row" },
                          { key: 2, label: "2 Rows" },
                          { key: 3, label: "3 Rows" },
                          { key: 4, label: "4 Rows" },
                          { key: 5, label: "5 Rows" },
                          { key: 0, label: "Auto" },
                        ].map((item) => (
                          <button
                            key={item.key}
                            type="button"
                            onClick={() => updateCustomStyle({ descMaxLines: item.key })}
                            className={`rounded border py-1 text-center font-medium ${
                              (customStyle.descMaxLines ?? 4) === item.key
                                ? "bg-[var(--rl-black)] text-white font-bold"
                                : "bg-[var(--rl-bg)] border-[var(--rl-border)] hover:border-neutral-400"
                            }`}
                          >
                            {item.label}
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>
                </div>

                {/* Sub-item D: Cost / Tag Badge Style & Colors */}
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-bold text-[var(--rl-text-strong)] flex items-center gap-1.5">
                      <CurrencyCircleDollar size={14} className="text-red-600" weight="bold" />
                      <span>Cost Badge & Custom Colors</span>
                    </label>
                    <span className="text-xs font-bold text-red-600">{customStyle.costSize || 9}px</span>
                  </div>

                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div>
                      <span className="block text-[11px] text-[var(--rl-text-muted)] mb-1">Badge Text Size</span>
                      <div className="grid grid-cols-4 gap-1">
                        {[8, 9, 10, 11].map((size) => (
                          <button
                            key={size}
                            type="button"
                            onClick={() => updateCustomStyle({ costSize: size })}
                            className={`rounded border py-1 text-center font-medium ${
                              (customStyle.costSize || 9) === size
                                ? "bg-[var(--rl-black)] text-white font-bold"
                                : "bg-[var(--rl-bg)] border-[var(--rl-border)] hover:border-neutral-400"
                            }`}
                          >
                            {size}px
                          </button>
                        ))}
                      </div>
                    </div>
                    <div>
                      <span className="block text-[11px] text-[var(--rl-text-muted)] mb-1">Badge Style</span>
                      <div className="grid grid-cols-4 gap-1">
                        {[
                          { key: "red", label: "Red" },
                          { key: "green", label: "Green" },
                          { key: "pill", label: "Pill" },
                          { key: "subtle", label: "Gray" },
                        ].map((item) => (
                          <button
                            key={item.key}
                            type="button"
                            onClick={() => updateCustomStyle({ valueBadgeStyle: item.key as BenefitCardStyle["valueBadgeStyle"] })}
                            className={`rounded border py-1 text-center font-medium ${
                              customStyle.valueBadgeStyle === item.key
                                ? "bg-[var(--rl-black)] text-white font-bold"
                                : "bg-[var(--rl-bg)] border-[var(--rl-border)] hover:border-neutral-400"
                            }`}
                          >
                            {item.label}
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-2 text-xs pt-1">
                    <div>
                      <span className="block text-[11px] text-[var(--rl-text-muted)] mb-1">Custom Text Color</span>
                      <div className="flex items-center gap-1.5">
                        {["#b91c1c", "#047857", "#0f172a", "#475569"].map((col) => (
                          <button
                            key={col}
                            type="button"
                            onClick={() => updateCustomStyle({ costColor: col })}
                            className={`h-5 w-5 rounded-full border shadow-2xs transition-all ${
                              customStyle.costColor === col ? "ring-2 ring-[var(--rl-red)] ring-offset-1 scale-110" : "border-neutral-300"
                            }`}
                            style={{ backgroundColor: col }}
                            title={col}
                          />
                        ))}
                        <input
                          type="text"
                          value={customStyle.costColor || ""}
                          onChange={(e) => updateCustomStyle({ costColor: e.target.value })}
                          className="h-6 w-20 rounded border border-[var(--rl-border)] px-1 text-[11px] font-mono uppercase bg-[var(--rl-bg)]"
                          placeholder="#B91C1C"
                        />
                      </div>
                    </div>
                    <div>
                      <span className="block text-[11px] text-[var(--rl-text-muted)] mb-1">Custom BG Color</span>
                      <div className="flex items-center gap-1.5">
                        {["#fee2e2", "#d1fae5", "#f1f5f9", "#0f172a"].map((col) => (
                          <button
                            key={col}
                            type="button"
                            onClick={() => updateCustomStyle({ costBgColor: col })}
                            className={`h-5 w-5 rounded-full border shadow-2xs transition-all ${
                              customStyle.costBgColor === col ? "ring-2 ring-[var(--rl-red)] ring-offset-1 scale-110" : "border-neutral-300"
                            }`}
                            style={{ backgroundColor: col }}
                            title={col}
                          />
                        ))}
                        <input
                          type="text"
                          value={customStyle.costBgColor || ""}
                          onChange={(e) => updateCustomStyle({ costBgColor: e.target.value })}
                          className="h-6 w-20 rounded border border-[var(--rl-border)] px-1 text-[11px] font-mono uppercase bg-[var(--rl-bg)]"
                          placeholder="#FEE2E2"
                        />
                      </div>
                    </div>
                  </div>
                </div>
              </div>

              {/* Section 4: Color Customization */}
              <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 shadow-sm space-y-3">
                <h4 className="text-xs font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                  4. Color Palette
                </h4>

                <div className="grid grid-cols-2 gap-3 text-xs">
                  <div>
                    <label className="block font-semibold text-[var(--rl-text-strong)]">Card Background</label>
                    <div className="mt-1.5 flex gap-1.5">
                      {["#ffffff", "#fafafc", "#f8fafc", "#0f172a"].map((col) => (
                        <button
                          key={col}
                          type="button"
                          onClick={() => updateCustomStyle({ bgColor: col })}
                          className={`h-7 w-7 rounded-full border shadow-xs transition-all ${
                            customStyle.bgColor === col ? "ring-2 ring-[var(--rl-red)] ring-offset-2 scale-110" : "border-neutral-300"
                          }`}
                          style={{ backgroundColor: col }}
                          title={col}
                        />
                      ))}
                    </div>
                  </div>

                  <div>
                    <label className="block font-semibold text-[var(--rl-text-strong)]">Border Color</label>
                    <div className="mt-1.5 flex gap-1.5">
                      {["#e2e8f0", "#d1d5db", "#334155", "#dc2626"].map((col) => (
                        <button
                          key={col}
                          type="button"
                          onClick={() => updateCustomStyle({ borderColor: col })}
                          className={`h-7 w-7 rounded-full border shadow-xs transition-all ${
                            customStyle.borderColor === col ? "ring-2 ring-[var(--rl-red)] ring-offset-2 scale-110" : "border-neutral-300"
                          }`}
                          style={{ backgroundColor: col }}
                          title={col}
                        />
                      ))}
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* Right Column (7 cols): Live Dynamic Benefit Cards & A4 Quotation Preview Studio */}
            <div className="lg:col-span-7 space-y-4 lg:sticky lg:top-6 lg:self-start max-h-[calc(100vh-3rem)] overflow-y-auto pr-1">
              {/* View Mode Switcher Header */}
              <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-3 shadow-xs flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-1 bg-slate-100 p-1 rounded-md border border-slate-200">
                  <button
                    type="button"
                    onClick={() => setViewMode("document")}
                    className={`flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-bold transition-all ${
                      viewMode === "document"
                        ? "bg-slate-900 text-white shadow-xs"
                        : "text-slate-600 hover:text-slate-900"
                    }`}
                  >
                    <FilePdf size={15} weight="bold" className={viewMode === "document" ? "text-red-400" : ""} />
                    <span>Final Customer A4 PDF Document</span>
                    <span className="ml-1 text-[9.5px] bg-red-600 text-white px-1.5 py-0.2 rounded font-mono font-bold">1:1 Engine</span>
                  </button>

                  <button
                    type="button"
                    onClick={() => setViewMode("studio")}
                    className={`flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-bold transition-all ${
                      viewMode === "studio"
                        ? "bg-slate-900 text-white shadow-xs"
                        : "text-slate-600 hover:text-slate-900"
                    }`}
                  >
                    <Cards size={15} weight="bold" />
                    <span>Card Components Studio</span>
                  </button>
                </div>

                <div className="flex items-center gap-2 text-xs">
                  <span className="text-[11px] font-semibold text-[var(--rl-text-muted)]">Active Preset:</span>
                  <span className="font-bold text-[var(--rl-text-strong)] bg-slate-100 px-2 py-0.5 rounded border border-slate-200">
                    {customStyle.name}
                  </span>
                  <span className="font-mono text-xs font-bold text-emerald-600">
                    {customStyle.iconSize}px icon · {customStyle.titleSize}px title
                  </span>
                </div>
              </div>

              {/* View Mode 1: Authentic Final A4 PDF Quotation View */}
              {viewMode === "document" && (
                <div className="rounded-[var(--rl-radius)] border border-slate-800 bg-slate-950 overflow-hidden shadow-xl flex flex-col">
                  {/* Document Controls Top Bar */}
                  <div className="p-3 border-b border-slate-800 bg-slate-900 flex flex-wrap items-center justify-between gap-2.5 text-white">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      {/* Stress Profile Selector */}
                      <div className="flex items-center gap-1 bg-slate-800 p-0.5 rounded border border-slate-700">
                        <span className="text-slate-400 px-1.5 font-bold text-[10.5px]">LOAD:</span>
                        {(["minimum", "medium", "high"] as const).map((prof) => (
                          <button
                            key={prof}
                            type="button"
                            onClick={() => { setDocSelectedSessionId(""); setDocLoadProfile(prof); }}
                            className={`px-2 py-0.5 rounded text-[11px] font-bold capitalize transition-colors ${
                              !docSelectedSessionId && docLoadProfile === prof
                                ? "bg-emerald-600 text-white shadow-xs"
                                : "text-slate-400 hover:text-slate-200"
                            }`}
                            title={prof === "high" ? "Max Benefits Stress Test (6 Specials + 6 Extras + 9 Add-ons)" : undefined}
                          >
                            {prof === "high" ? "Max Benefits" : prof}
                          </button>
                        ))}
                      </div>

                      {/* Real Customer Session Picker */}
                      {docSessions.length > 0 && (
                        <select
                          aria-label="Preview Data Source"
                          value={docSelectedSessionId}
                          onChange={(e) => setDocSelectedSessionId(e.target.value)}
                          className="bg-slate-800 text-slate-100 border border-slate-700 rounded px-2 py-1 text-xs font-semibold focus:outline-none focus:ring-1 focus:ring-emerald-500 max-w-[200px] truncate"
                        >
                          <option value="">Stress Test Data Profile</option>
                          {docSessions.map((s) => (
                            <option key={s.id} value={s.id}>
                              {s.vehicle_plate || "—"} · {s.insured_name || "Customer"}
                            </option>
                          ))}
                        </select>
                      )}

                      {/* Template Picker */}
                      {docTemplates.length > 0 && (
                        <select
                          aria-label="Target Quotation Template"
                          value={docSelectedTemplateId}
                          onChange={(e) => setDocSelectedTemplateId(e.target.value)}
                          className="bg-slate-800 text-slate-100 border border-slate-700 rounded px-2 py-1 text-xs font-semibold focus:outline-none focus:ring-1 focus:ring-emerald-500 max-w-[190px] truncate"
                        >
                          {docTemplates.map((t) => (
                            <option key={t.id} value={t.id}>{t.name}</option>
                          ))}
                        </select>
                      )}

                      {/* Render Mode Switcher: Quotation / Schedule / Combined */}
                      <div className="flex items-center gap-1 bg-slate-800 p-0.5 rounded border border-slate-700">
                        <span className="text-slate-400 px-1.5 font-bold text-[10.5px]">SHEET:</span>
                        {(
                          [
                            { id: "quotation", label: "Quotation" },
                            { id: "schedule", label: "Schedule" },
                            { id: "combined", label: "Quote + Schedule" },
                          ] as const
                        ).map((mode) => (
                          <button
                            key={mode.id}
                            type="button"
                            onClick={() => setDocRenderMode(mode.id)}
                            className={`px-2 py-0.5 rounded text-[11px] font-bold transition-colors ${
                              docRenderMode === mode.id
                                ? "bg-rose-600 text-white shadow-xs"
                                : "text-slate-400 hover:text-slate-200"
                            }`}
                          >
                            {mode.label}
                          </button>
                        ))}
                      </div>

                      {/* Purchased Perils Toggle */}
                      <button
                        type="button"
                        onClick={() => setDocIncludePerils((prev) => !prev)}
                        className={`flex items-center gap-1.5 px-2.5 py-1 rounded text-xs font-bold border transition-colors ${
                          docIncludePerils
                            ? "bg-emerald-950/80 border-emerald-500 text-emerald-300 hover:bg-emerald-900"
                            : "bg-slate-800 border-slate-600 text-slate-300 hover:bg-slate-700"
                        }`}
                        title="Toggle customer perils and paid add-ons"
                      >
                        {docIncludePerils ? (
                          <>
                            <CheckCircle size={14} weight="fill" className="text-emerald-400" />
                            <span>Perils: Active</span>
                          </>
                        ) : (
                          <>
                            <XCircle size={14} weight="fill" className="text-slate-400" />
                            <span>No Perils</span>
                          </>
                        )}
                      </button>
                    </div>

                    {/* Right Toolbar: Zoom & Open HTML */}
                    <div className="flex items-center gap-2">
                      <div className="flex items-center gap-1 bg-slate-800 rounded p-0.5 border border-slate-700">
                        <button
                          type="button"
                          onClick={() => setDocZoom((z) => Math.max(0.35, z - 0.05))}
                          className="p-1 rounded text-slate-400 hover:text-white"
                          title="Zoom Out"
                        >
                          <MagnifyingGlassMinus size={14} weight="bold" />
                        </button>
                        <span className="text-[10.5px] font-mono text-slate-300 w-10 text-center font-bold">
                          {Math.round(docZoom * 100)}%
                        </span>
                        <button
                          type="button"
                          onClick={() => setDocZoom((z) => Math.min(1.2, z + 0.05))}
                          className="p-1 rounded text-slate-400 hover:text-white"
                          title="Zoom In"
                        >
                          <MagnifyingGlassPlus size={14} weight="bold" />
                        </button>
                        <button
                          type="button"
                          onClick={() => setDocZoom(0.65)}
                          className="px-1.5 py-0.5 text-[10px] font-bold text-slate-400 hover:text-white transition-colors"
                          title="Reset Zoom to Fit"
                        >
                          Fit
                        </button>
                      </div>

                      <Button
                        variant="secondary"
                        size="sm"
                        icon={<ArrowSquareOut size={14} weight="bold" />}
                        onClick={handleOpenDocInNewTab}
                        disabled={!docHtml}
                        className="bg-slate-800 text-slate-200 border-slate-700 hover:bg-slate-700 text-xs"
                      >
                        Open HTML
                      </Button>
                    </div>
                  </div>

                  {/* Document Viewport Area */}
                  <div className="p-4 flex justify-center items-start bg-slate-900 relative min-h-[720px] overflow-auto">
                    <div
                      style={{
                        width: "794px",
                        height: `${docTotalHeight}px`,
                        marginBottom: `-${Math.round(docTotalHeight * (1 - docZoom))}px`,
                        transform: `scale(${docZoom})`,
                        transformOrigin: "top center",
                      }}
                      className="bg-white shadow-2xl relative shrink-0 rounded-xs border border-slate-700"
                    >
                      {docLoading && !docHtml && (
                        <div className="absolute inset-0 z-20 flex flex-col items-center justify-center bg-white/95 gap-3">
                          <div className="w-9 h-9 rounded-full border-3 border-emerald-500 border-t-transparent animate-spin" />
                          <span className="text-xs font-bold text-slate-700">Rendering customer A4 quotation with {customStyle.name}...</span>
                        </div>
                      )}

                      {docError && !docHtml && (
                        <div className="absolute inset-0 z-20 flex flex-col items-center justify-center bg-white p-8 text-center">
                          <span className="text-sm font-bold text-red-600 mb-1">Preview Generation Failed</span>
                          <span className="text-xs text-slate-500 mb-4 max-w-md">{docError}</span>
                        </div>
                      )}

                      {docBlobUrl && (
                        <iframe
                          src={docBlobUrl}
                          sandbox=""
                          title="Authentic Customer PDF Quotation Preview"
                          style={{ width: "794px", height: `${docTotalHeight}px` }}
                          className="border-0 select-auto pointer-events-auto bg-white block"
                        />
                      )}
                    </div>
                  </div>
                </div>
              )}

              {/* View Mode 2: Card Components Studio */}
              {viewMode === "studio" && (
                <>
                  <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-5 shadow-sm space-y-4">
                    <div className="flex flex-wrap items-center justify-between border-b border-[var(--rl-border)] pb-3 gap-2">
                      <div>
                        <h3 className="text-sm font-bold text-[var(--rl-text-strong)]">
                          Live Benefit Cards Template Preview
                        </h3>
                        <p className="text-xs text-[var(--rl-text-muted)]">
                          Visualizing with: <span className="font-semibold text-[var(--rl-text-strong)]">{customStyle.name}</span>
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="rounded bg-red-50 border border-red-200 px-2 py-0.5 text-xs font-bold text-[var(--rl-red)] uppercase">
                          {customStyle.layout.toUpperCase()}
                        </span>
                        <span className="rounded bg-[var(--rl-bg)] border border-[var(--rl-border)] px-2 py-0.5 text-xs font-bold text-[var(--rl-text-strong)]">
                          {customStyle.shape.toUpperCase()} · {customStyle.iconSize}px ICON
                        </span>
                      </div>
                    </div>

                    {/* Section 1: Default Benefits (4 items) */}
                    <div>
                      <div className="flex items-center justify-between mb-2">
                        <div className="flex items-center gap-2">
                          <span className="h-2 w-2 rounded-full bg-emerald-500" />
                          <span className="text-xs font-bold uppercase tracking-wider text-[var(--rl-text-strong)]">
                            Section 1: Default Benefits (FOC)
                          </span>
                        </div>
                        <span className="text-[11px] text-[var(--rl-text-muted)]">
                          {previewItems.filter((i) => i.sectionKind === "default").length} cards
                        </span>
                      </div>

                      {customStyle.layout === "masonry" ? (
                        <div style={{ columnCount: 2, columnGap: "12px" }}>
                          {previewItems.filter((i) => i.sectionKind === "default").map((b) => renderBenefitCardPreview(b))}
                        </div>
                      ) : (
                        <div className={`grid gap-3 ${customStyle.layout === "tile" ? "grid-cols-1 sm:grid-cols-2 md:grid-cols-3" : "grid-cols-1 sm:grid-cols-2"}`}>
                          {previewItems.filter((i) => i.sectionKind === "default").map((b) => renderBenefitCardPreview(b))}
                        </div>
                      )}
                    </div>

                    {/* Section 2: Added Add-ons (2 items) */}
                    <div className="border-t border-[var(--rl-border)] pt-4">
                      <div className="flex items-center justify-between mb-2">
                        <div className="flex items-center gap-2">
                          <span className="h-2 w-2 rounded-full bg-amber-500" />
                          <span className="text-xs font-bold uppercase tracking-wider text-[var(--rl-text-strong)]">
                            Section 2: Added Add-ons (Selected Extras)
                          </span>
                        </div>
                        <span className="text-[11px] text-[var(--rl-text-muted)]">
                          {previewItems.filter((i) => i.sectionKind === "addedAddons").length} cards
                        </span>
                      </div>

                      {customStyle.layout === "masonry" ? (
                        <div style={{ columnCount: 2, columnGap: "12px" }}>
                          {previewItems.filter((i) => i.sectionKind === "addedAddons").map((b) => renderBenefitCardPreview(b))}
                        </div>
                      ) : (
                        <div className={`grid gap-3 ${customStyle.layout === "tile" ? "grid-cols-1 sm:grid-cols-2 md:grid-cols-3" : "grid-cols-1 sm:grid-cols-2"}`}>
                          {previewItems.filter((i) => i.sectionKind === "addedAddons").map((b) => renderBenefitCardPreview(b))}
                        </div>
                      )}
                    </div>

                    {/* Section 3: Available Optional Add-ons (2 items) */}
                    <div className="border-t border-[var(--rl-border)] pt-4">
                      <div className="flex items-center justify-between mb-2">
                        <div className="flex items-center gap-2">
                          <span className="h-2 w-2 rounded-full bg-sky-500" />
                          <span className="text-xs font-bold uppercase tracking-wider text-[var(--rl-text-strong)]">
                            Section 3: Add-on Section (Available Endorsements)
                          </span>
                        </div>
                        <span className="text-[11px] text-[var(--rl-text-muted)]">
                          {previewItems.filter((i) => i.sectionKind === "optionalAddons").length} cards
                        </span>
                      </div>

                      {customStyle.layout === "masonry" ? (
                        <div style={{ columnCount: 2, columnGap: "12px" }}>
                          {previewItems.filter((i) => i.sectionKind === "optionalAddons").map((b) => renderBenefitCardPreview(b))}
                        </div>
                      ) : (
                        <div className={`grid gap-3 ${customStyle.layout === "tile" ? "grid-cols-1 sm:grid-cols-2 md:grid-cols-3" : "grid-cols-1 sm:grid-cols-2"}`}>
                          {previewItems.filter((i) => i.sectionKind === "optionalAddons").map((b) => renderBenefitCardPreview(b))}
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Quotation Canvas Integration Visualizer */}
                  <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-5 shadow-sm space-y-3">
                    <div className="flex items-center justify-between">
                      <h4 className="text-xs font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                        Quotation A4 Layout Integration
                      </h4>
                      <span className="text-[11px] text-[var(--rl-text-muted)]">
                        Live dynamic preview in quotation benefit slot · {customStyle.iconSize}px icon
                      </span>
                    </div>

                    <div className="rounded-[var(--rl-radius-sm)] border border-dashed border-[var(--rl-red)] bg-[#fafafc] p-4">
                      <div className="mb-2 flex items-center justify-between">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-red)]">
                          Your Benefits (Dynamic Slot · 3-Section Sync)
                        </span>
                        <span className="text-[10px] text-[var(--rl-text-muted)]">A4 Canvas Bounding Box</span>
                      </div>

                      <div className="grid grid-cols-2 gap-2.5">
                        {previewItems.filter((i) => i.sectionKind === "default").map((b) => renderBenefitCardPreview(b))}
                      </div>

                      {previewItems.filter((i) => i.sectionKind === "addedAddons").length > 0 && (
                        <>
                          <div className="mt-4 mb-2 flex items-center justify-between">
                            <span className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-red)]">
                              Purchased Extras & Add-ons
                            </span>
                          </div>
                          <div className="grid grid-cols-2 gap-2.5">
                            {previewItems.filter((i) => i.sectionKind === "addedAddons").map((b) => renderBenefitCardPreview(b))}
                          </div>
                        </>
                      )}

                      {previewItems.filter((i) => i.sectionKind === "optionalAddons").length > 0 && (
                        <>
                          <div className="mt-4 mb-2 flex items-center justify-between">
                            <span className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-red)]">
                              You May Also Add On
                            </span>
                          </div>
                          <div className="grid grid-cols-2 gap-2.5">
                            {previewItems.filter((i) => i.sectionKind === "optionalAddons").map((b) => renderBenefitCardPreview(b))}
                          </div>
                        </>
                      )}
                    </div>
                  </div>
                </>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* Delete Custom Benefit Preset Dialog */}
      {pendingDeletePreset ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => { if (!open) setPendingDeletePreset(null); }}
          title={`Delete Preset “${pendingDeletePreset.name}”?`}
          message="Are you sure you want to delete this custom benefit preset? This action cannot be undone."
          confirmLabel="Delete Preset"
          onConfirm={() => deleteCustomPreset(pendingDeletePreset)}
        />
      ) : null}

      <Dialog
        open={saveAsOpen}
        onOpenChange={setSaveAsOpen}
        title="Save As Custom Benefit Preset"
        description="Enter a name for the new custom benefit card preset."
        confirmLabel="Save Preset"
        loading={saveAsSubmitting}
        onConfirm={() => {
          void handleConfirmSaveAsNewPreset();
        }}
      >
        <Input
          value={saveAsName}
          onChange={(e) => setSaveAsName(e.target.value)}
          placeholder="Preset name"
          autoFocus
        />
      </Dialog>
    </>
  );

  if (isDocked) {
    return <div className="bg-white min-h-screen text-slate-900">{content}</div>;
  }

  return (
    <AppShell>
      {content}
    </AppShell>
  );
}
