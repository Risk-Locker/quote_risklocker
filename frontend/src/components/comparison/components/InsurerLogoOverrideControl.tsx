/* eslint-disable @next/next/no-img-element */
"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { CloudArrowUp, Spinner, TextT, Images, X } from "@phosphor-icons/react";
import { api, fileUrl } from "@/lib/api";
import { getCompanyInitials, getCompanyLogoPath } from "@/lib/company-logos";
import type { InsurerLogoOverride, StoredCompanyLogoOption } from "../types";

type LogoModeTab = "studio" | "upload" | "text";

interface InsurerLogoOverrideControlProps {
  companyName: string;
  studioLogoAssetId?: string | null;
  resetKey: string;
  initialOverride: InsurerLogoOverride | null;
  value: InsurerLogoOverride | null;
  onChange: (next: InsurerLogoOverride | null) => void;
  isOpen: boolean;
}

export function InsurerLogoOverrideControl({
  companyName,
  studioLogoAssetId,
  resetKey,
  initialOverride,
  value,
  onChange,
  isOpen,
}: InsurerLogoOverrideControlProps) {
  const [library, setLibrary] = useState<StoredCompanyLogoOption[]>([]);
  const [libraryLoading, setLibraryLoading] = useState(false);
  const [libraryError, setLibraryError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [previewFailed, setPreviewFailed] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const deriveTab = (override: InsurerLogoOverride | null): LogoModeTab => {
    if (!override) return "studio";
    if (override.mode === "text") return "text";
    if (override.source === "upload") return "upload";
    return "studio";
  };

  const [tab, setTab] = useState<LogoModeTab>(() => deriveTab(value));
  const [textDraft, setTextDraft] = useState<string>(value?.mode === "text" ? value.text : "");
  const [uploadedAsset, setUploadedAsset] = useState<{
    asset_id: string;
    label: string;
  } | null>(
    value?.mode === "asset" && value.source === "upload"
      ? { asset_id: value.asset_id, label: value.label || "Custom uploaded logo" }
      : null
  );
  const [selectedStudioAssetId, setSelectedStudioAssetId] = useState<string>(
    value?.mode === "asset" && value.source !== "upload" ? value.asset_id : ""
  );

  // Re-sync local UI controls only when opening modal or switching quote (never on mid-edit value changes)
  const initialOverrideRef = useRef<InsurerLogoOverride | null>(initialOverride);
  initialOverrideRef.current = initialOverride;
  useEffect(() => {
    if (!isOpen) return;
    const init = initialOverrideRef.current;
    setTab(deriveTab(init));
    setTextDraft(init?.mode === "text" ? init.text : "");
    setUploadedAsset(
      init?.mode === "asset" && init.source === "upload"
        ? { asset_id: init.asset_id, label: init.label || "Custom uploaded logo" }
        : null
    );
    setSelectedStudioAssetId(
      init?.mode === "asset" && init.source !== "upload" ? init.asset_id : ""
    );
    setUploadError(null);
    setPreviewFailed(false);
  }, [isOpen, resetKey]);

  useEffect(() => {
    if (!isOpen) return;
    let cancelled = false;
    setLibraryLoading(true);
    setLibraryError(null);
    api<{ logos: StoredCompanyLogoOption[] }>("/comparison/logo-library")
      .then((res) => {
        if (!cancelled) {
          setLibrary(Array.isArray(res?.logos) ? res.logos : []);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setLibraryError(err instanceof Error ? err.message : "Failed to load stored logos.");
        }
      })
      .finally(() => {
        if (!cancelled) setLibraryLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [isOpen]);

  // Resolve default Studio logo for current insurer
  const defaultStudioAsset = useMemo(() => {
    if (studioLogoAssetId) {
      const found = library.find((l) => l.asset_id === studioLogoAssetId);
      if (found) return found;
      return {
        asset_id: studioLogoAssetId,
        label: `${companyName || "Insurer"} (Studio)`,
        original_filename: "",
        company_id: null,
        company_name: companyName || null,
        url: `/business/assets/${studioLogoAssetId}/content?profile=ui`,
      };
    }
    const norm = (companyName || "").trim().toLowerCase();
    if (!norm) return null;
    return (
      library.find(
        (l) =>
          (l.company_name && l.company_name.toLowerCase() === norm) ||
          (l.company_name && (norm.includes(l.company_name.toLowerCase()) || l.company_name.toLowerCase().includes(norm))) ||
          l.label.toLowerCase().includes(norm)
      ) || null
    );
  }, [library, studioLogoAssetId, companyName]);

  const localFallbackPath = getCompanyLogoPath(companyName);

  // Determine current preview image / text
  const previewUrl = useMemo(() => {
    if (value?.mode === "text") return null;
    if (value?.mode === "asset" && value.asset_id) {
      return fileUrl(`/business/assets/${value.asset_id}/content?profile=ui`);
    }
    if (defaultStudioAsset) {
      return fileUrl(`/business/assets/${defaultStudioAsset.asset_id}/content?profile=ui`);
    }
    return localFallbackPath || null;
  }, [value, defaultStudioAsset, localFallbackPath]);

  useEffect(() => {
    setPreviewFailed(false);
  }, [previewUrl]);

  const previewText = value?.mode === "text" && value.text.trim() ? value.text.trim() : "";

  const handleSelectTab = (nextTab: LogoModeTab) => {
    setTab(nextTab);
    setUploadError(null);
    if (nextTab === "studio") {
      if (selectedStudioAssetId) {
        const chosen = library.find((l) => l.asset_id === selectedStudioAssetId);
        onChange({
          mode: "asset",
          asset_id: selectedStudioAssetId,
          source: "studio",
          label: chosen?.company_name || chosen?.label || "Stored logo",
        });
      } else {
        onChange(null);
      }
    } else if (nextTab === "upload") {
      if (uploadedAsset) {
        onChange({
          mode: "asset",
          asset_id: uploadedAsset.asset_id,
          source: "upload",
          label: uploadedAsset.label,
        });
      }
    } else if (nextTab === "text") {
      const cleaned = textDraft.trim();
      onChange(cleaned ? { mode: "text", text: cleaned } : null);
    }
  };

  const handleStudioSelect = (assetId: string) => {
    setSelectedStudioAssetId(assetId);
    if (!assetId) {
      onChange(null);
      return;
    }
    const chosen = library.find((l) => l.asset_id === assetId);
    onChange({
      mode: "asset",
      asset_id: assetId,
      source: "studio",
      label: chosen?.company_name || chosen?.label || "Stored logo",
    });
  };

  const handleFileUpload = async (file: File | null | undefined) => {
    if (!file) return;
    if (!["image/png", "image/jpeg", "image/webp"].includes(file.type)) {
      setUploadError("Please upload a PNG, JPG, or WEBP image.");
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      setUploadError("Logo image must be 5 MB or smaller.");
      return;
    }
    setUploading(true);
    setUploadError(null);
    try {
      const formData = new FormData();
      formData.append("file", file);
      const res = await api<{ asset: { id: string; label: string; original_filename: string; url: string } }>(
        "/comparison/logo-upload",
        { method: "POST", body: formData }
      );
      const asset = res?.asset;
      if (!asset?.id) {
        throw new Error("Upload completed without an asset ID.");
      }
      setUploadedAsset({ asset_id: asset.id, label: asset.original_filename || asset.label });
      onChange({
        mode: "asset",
        asset_id: asset.id,
        source: "upload",
        label: asset.original_filename || asset.label,
      });
    } catch (err: unknown) {
      setUploadError(err instanceof Error ? err.message : "Failed to upload logo.");
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleTextChange = (raw: string) => {
    const next = raw.slice(0, 20);
    setTextDraft(next);
    const cleaned = next.trim();
    onChange(cleaned ? { mode: "text", text: cleaned } : null);
  };

  const isCustomOverride = Boolean(value);

  return (
    <div className="rounded-xl border border-[#e5e5ea] bg-[#fafafa] p-3 space-y-2.5">
      <div className="flex items-center justify-between gap-2">
        <div>
          <p className="text-[11px] font-bold uppercase tracking-wider text-[#6e6e73]">
            Insurer Logo (Snapshot &amp; Quotation)
          </p>
          <p className="text-[10.5px] text-[#8e8e93]">
            Applies to this quote only — never overwrites Studio defaults.
          </p>
        </div>

        {/* Live Preview Box */}
        <div className="flex items-center gap-2 shrink-0">
          <div className="h-10 min-w-[64px] max-w-[126px] px-2 rounded-lg border border-[#d1d1d6] bg-white flex items-center justify-center overflow-hidden">
            {previewText ? (
              <span
                className="inline-flex items-center justify-center rounded border border-[#1b1717] px-2 py-0.5 font-extrabold text-[#1b1717] whitespace-nowrap leading-none"
                style={{
                  fontSize: previewText.length <= 5 ? "12px" : previewText.length <= 10 ? "10px" : "8.5px",
                  letterSpacing: "0.03em",
                }}
              >
                {previewText}
              </span>
            ) : previewUrl && !previewFailed ? (
              <img
                src={previewUrl}
                alt={companyName || "Logo preview"}
                onError={() => setPreviewFailed(true)}
                className="max-h-7 max-w-[106px] object-contain"
              />
            ) : (
              <span className="inline-flex items-center justify-center rounded border border-[#e5e5ea] bg-[#f5f5f7] px-2 py-0.5 text-[11px] font-extrabold text-[#1b1717] whitespace-nowrap">
                {getCompanyInitials(companyName)}
              </span>
            )}
          </div>
          {isCustomOverride && (
            <button
              type="button"
              onClick={() => {
                setTab("studio");
                setSelectedStudioAssetId("");
                setTextDraft("");
                onChange(null);
              }}
              title="Reset to Studio Default"
              className="p-1.5 rounded-lg border border-[#e5e5ea] bg-white text-[#6e6e73] hover:text-[#1b1717] hover:border-neutral-400 cursor-pointer"
            >
              <X size={13} weight="bold" />
            </button>
          )}
        </div>
      </div>

      {/* 3 Simple Mode Tabs */}
      <div className="grid grid-cols-3 gap-1.5">
        <button
          type="button"
          onClick={() => handleSelectTab("studio")}
          className={`flex items-center justify-center gap-1.5 px-2 py-1.5 rounded-lg text-[11.5px] font-semibold border transition-colors cursor-pointer ${
            tab === "studio"
              ? "bg-[#1b1717] text-white border-[#1b1717]"
              : "bg-white text-[#1b1717] border-[#e5e5ea] hover:bg-neutral-50"
          }`}
        >
          <Images size={13} weight="bold" />
          <span>Stored Logo</span>
        </button>
        <button
          type="button"
          onClick={() => handleSelectTab("upload")}
          className={`flex items-center justify-center gap-1.5 px-2 py-1.5 rounded-lg text-[11.5px] font-semibold border transition-colors cursor-pointer ${
            tab === "upload"
              ? "bg-[#1b1717] text-white border-[#1b1717]"
              : "bg-white text-[#1b1717] border-[#e5e5ea] hover:bg-neutral-50"
          }`}
        >
          <CloudArrowUp size={13} weight="bold" />
          <span>Upload Logo</span>
        </button>
        <button
          type="button"
          onClick={() => handleSelectTab("text")}
          className={`flex items-center justify-center gap-1.5 px-2 py-1.5 rounded-lg text-[11.5px] font-semibold border transition-colors cursor-pointer ${
            tab === "text"
              ? "bg-[#1b1717] text-white border-[#1b1717]"
              : "bg-white text-[#1b1717] border-[#e5e5ea] hover:bg-neutral-50"
          }`}
        >
          <TextT size={13} weight="bold" />
          <span>Custom Text</span>
        </button>
      </div>

      {/* Mode 1: Stored Studio / S3 Logo */}
      {tab === "studio" && (
        <div className="space-y-1">
          <select
            value={selectedStudioAssetId}
            onChange={(e) => handleStudioSelect(e.target.value)}
            disabled={libraryLoading}
            className="w-full rounded-lg border border-[#e5e5ea] bg-white px-2.5 py-1.5 text-xs font-medium text-[#1b1717] focus:outline-none focus:ring-2 focus:ring-[#1b1717] disabled:opacity-60"
          >
            <option value="">
              {defaultStudioAsset
                ? `Default (Studio): ${defaultStudioAsset.company_name || defaultStudioAsset.label}`
                : `Default (${localFallbackPath ? "Built-in logo" : `${getCompanyInitials(companyName)} text badge`})`}
            </option>
            {library.map((item) => (
              <option key={item.asset_id} value={item.asset_id}>
                {item.company_name ? `${item.company_name} — ${item.label}` : item.label}
              </option>
            ))}
          </select>
          {libraryError && (
            <p className="text-[11px] font-medium text-[#ed1c24]">{libraryError}</p>
          )}
        </div>
      )}

      {/* Mode 2: Upload Quote-Scoped Logo to S3/Supabase Storage */}
      {tab === "upload" && (
        <div className="space-y-1.5">
          <div className="flex items-center gap-2">
            <input
              ref={fileInputRef}
              type="file"
              accept="image/png,image/jpeg,image/webp"
              className="hidden"
              onChange={(e) => handleFileUpload(e.target.files?.[0])}
            />
            <button
              type="button"
              disabled={uploading}
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#d1d1d6] bg-white px-3 py-1.5 text-xs font-semibold text-[#1b1717] hover:border-[#1b1717] cursor-pointer disabled:opacity-60"
            >
              {uploading ? (
                <Spinner size={13} className="animate-spin" />
              ) : (
                <CloudArrowUp size={13} weight="bold" />
              )}
              <span>{uploading ? "Uploading..." : uploadedAsset ? "Replace Logo" : "Choose PNG / JPG / WEBP"}</span>
            </button>
            {uploadedAsset && (
              <span className="text-[11px] font-medium text-emerald-700 truncate">
                Saved: {uploadedAsset.label}
              </span>
            )}
          </div>
          <p className="text-[10.5px] text-[#8e8e93]">
            Stored separately in cloud storage for this quote only — hidden from Studio assets.
          </p>
          {uploadError && (
            <p className="text-[11px] font-medium text-[#ed1c24]">{uploadError}</p>
          )}
        </div>
      )}

      {/* Mode 3: Custom Short Text Badge */}
      {tab === "text" && (
        <div className="space-y-1">
          <input
            type="text"
            maxLength={20}
            value={textDraft}
            onChange={(e) => handleTextChange(e.target.value)}
            placeholder="e.g. AIG, MSIG, RHB, ALLIANZ"
            className="w-full rounded-lg border border-[#e5e5ea] bg-white px-2.5 py-1.5 text-xs font-semibold text-[#1b1717] focus:outline-none focus:ring-2 focus:ring-[#1b1717]"
          />
          <p className="text-[10.5px] text-[#8e8e93]">
            Displayed inside a clean bordered box ({textDraft.length}/20 chars).
          </p>
        </div>
      )}
    </div>
  );
}
