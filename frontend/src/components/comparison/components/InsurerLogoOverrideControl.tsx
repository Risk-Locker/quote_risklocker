/* eslint-disable @next/next/no-img-element */
"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CloudArrowUp, Spinner, X } from "@phosphor-icons/react";
import { api, fileUrl } from "@/lib/api";
import { getCompanyInitials, getCompanyLogoPath } from "@/lib/company-logos";
import type { InsurerLogoOverride, StoredCompanyLogoOption } from "../types";

const ACCEPTED_EXTENSIONS = [".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif", ".avif", ".bmp", ".ico"];

function isImageCandidate(file: File): boolean {
  if (file.type && file.type.startsWith("image/")) return true;
  const lower = (file.name || "").toLowerCase();
  return ACCEPTED_EXTENSIONS.some((ext) => lower.endsWith(ext));
}

function fileStem(filename: string): string {
  const cleaned = (filename || "custom-logo").replace(/\.[^.]+$/, "").trim();
  return cleaned || "custom-logo";
}

/**
 * Best-effort client-side conversion of SVG / WEBP / AVIF / GIF / BMP / ICO into a crisp
 * transparent PNG so Snapshot export, Canvas trim, and Chromium PDF all render identically.
 * Falls back to the raw file if canvas conversion fails (backend accepts SVG/WEBP/etc. too).
 */
async function normalizeLogoFileForUpload(file: File): Promise<File> {
  if (typeof window === "undefined") return file;
  const lower = (file.name || "").toLowerCase();
  const isSvg = file.type === "image/svg+xml" || lower.endsWith(".svg");
  const isAlreadyPng = file.type === "image/png" && lower.endsWith(".png");
  if (isAlreadyPng) return file;

  try {
    const objectUrl = URL.createObjectURL(file);
    try {
      const img = await new Promise<HTMLImageElement>((resolve, reject) => {
        const el = new Image();
        el.onload = () => resolve(el);
        el.onerror = () => reject(new Error("Image decode failed"));
        el.src = objectUrl;
      });
      const rawW = img.naturalWidth || (isSvg ? 800 : 0);
      const rawH = img.naturalHeight || (isSvg ? 400 : 0);
      if (rawW <= 0 || rawH <= 0) return file;

      const maxDim = isSvg ? 800 : 1200;
      let targetW = rawW;
      let targetH = rawH;
      if (isSvg) {
        const scale = 800 / Math.max(rawW, rawH);
        targetW = Math.max(1, Math.round(rawW * scale));
        targetH = Math.max(1, Math.round(rawH * scale));
      } else if (Math.max(rawW, rawH) > maxDim) {
        const scale = maxDim / Math.max(rawW, rawH);
        targetW = Math.max(1, Math.round(rawW * scale));
        targetH = Math.max(1, Math.round(rawH * scale));
      }

      const canvas = document.createElement("canvas");
      canvas.width = targetW;
      canvas.height = targetH;
      const ctx = canvas.getContext("2d");
      if (!ctx) return file;
      ctx.drawImage(img, 0, 0, targetW, targetH);

      const blob = await new Promise<Blob | null>((resolve) =>
        canvas.toBlob((b) => resolve(b), "image/png")
      );
      if (!blob || blob.size === 0) return file;
      return new File([blob], `${fileStem(file.name)}.png`, { type: "image/png" });
    } finally {
      URL.revokeObjectURL(objectUrl);
    }
  } catch {
    return file;
  }
}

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
  const [uploadSuccessLabel, setUploadSuccessLabel] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [previewFailed, setPreviewFailed] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [textDraft, setTextDraft] = useState<string>(
    initialOverride?.mode === "text" ? initialOverride.text : ""
  );
  const [selectedStudioAssetId, setSelectedStudioAssetId] = useState<string>(
    initialOverride?.mode === "asset" && initialOverride.source !== "upload"
      ? initialOverride.asset_id
      : ""
  );
  const [lastUploadedAsset, setLastUploadedAsset] = useState<{
    asset_id: string;
    label: string;
  } | null>(
    initialOverride?.mode === "asset" && initialOverride.source === "upload"
      ? { asset_id: initialOverride.asset_id, label: initialOverride.label || "Custom logo" }
      : null
  );

  // Sync local controls strictly when modal opens or switches quote (never on mid-edit value changes)
  const initialOverrideRef = useRef<InsurerLogoOverride | null>(initialOverride);
  initialOverrideRef.current = initialOverride;
  useEffect(() => {
    if (!isOpen) return;
    const init = initialOverrideRef.current;
    setTextDraft(init?.mode === "text" ? init.text : "");
    setSelectedStudioAssetId(
      init?.mode === "asset" && init.source !== "upload" ? init.asset_id : ""
    );
    setLastUploadedAsset(
      init?.mode === "asset" && init.source === "upload"
        ? { asset_id: init.asset_id, label: init.label || "Custom logo" }
        : null
    );
    setUploadError(null);
    setUploadSuccessLabel(null);
    setIsDragging(false);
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
          (l.company_name &&
            (norm.includes(l.company_name.toLowerCase()) ||
              l.company_name.toLowerCase().includes(norm))) ||
          l.label.toLowerCase().includes(norm)
      ) || null
    );
  }, [library, studioLogoAssetId, companyName]);

  const localFallbackPath = getCompanyLogoPath(companyName);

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

  const uploadLogoFile = useCallback(
    async (rawFile: File | null | undefined) => {
      if (!rawFile || uploading) return;
      if (!isImageCandidate(rawFile)) {
        setUploadError("Please drop or paste an image (PNG, JPG, WEBP, SVG, GIF, AVIF).");
        return;
      }
      if (rawFile.size > 10 * 1024 * 1024) {
        setUploadError("Logo image must be 10 MB or smaller.");
        return;
      }
      setUploading(true);
      setUploadError(null);
      setUploadSuccessLabel(null);
      try {
        const prepared = await normalizeLogoFileForUpload(rawFile);
        const formData = new FormData();
        formData.append("file", prepared);
        const res = await api<{
          asset: { id: string; label: string; original_filename: string; url: string };
        }>("/comparison/logo-upload", { method: "POST", body: formData });
        const asset = res?.asset;
        if (!asset?.id) {
          throw new Error("Upload completed without an asset ID.");
        }
        const label = rawFile.name || asset.original_filename || asset.label || "Custom logo";
        setLastUploadedAsset({ asset_id: asset.id, label });
        setSelectedStudioAssetId("");
        setTextDraft("");
        setUploadSuccessLabel(label);
        onChange({
          mode: "asset",
          asset_id: asset.id,
          source: "upload",
          label,
        });
      } catch (err: unknown) {
        setUploadError(err instanceof Error ? err.message : "Failed to upload logo.");
      } finally {
        setUploading(false);
        if (fileInputRef.current) fileInputRef.current.value = "";
      }
    },
    [onChange, uploading]
  );

  // Global modal-scoped Ctrl+V paste support (images from browser, screenshots, Finder/Explorer files, or SVG text)
  useEffect(() => {
    if (!isOpen) return;
    const handlePaste = (e: ClipboardEvent) => {
      const cd = e.clipboardData;
      if (!cd) return;

      // 1. Check clipboard image items (browser "Copy Image" or Snipping Tool / screenshot)
      const items = Array.from(cd.items || []);
      const imgItem = items.find((item) => item.kind === "file" && item.type.startsWith("image/"));
      if (imgItem) {
        const blob = imgItem.getAsFile();
        if (blob) {
          e.preventDefault();
          const ext = blob.type.split("/")[1]?.replace("jpeg", "jpg").replace("svg+xml", "svg") || "png";
          const pastedFile =
            blob.name && blob.name !== "image.png"
              ? blob
              : new File([blob], `pasted-logo.${ext}`, { type: blob.type || "image/png" });
          void uploadLogoFile(pastedFile);
          return;
        }
      }

      // 2. Check clipboard files list (copied image file from Windows Explorer / macOS Finder)
      const files = Array.from(cd.files || []);
      const imgFile = files.find(isImageCandidate);
      if (imgFile) {
        e.preventDefault();
        void uploadLogoFile(imgFile);
        return;
      }

      // 3. Check raw <svg>...</svg> markup pasted when not typing inside a form field
      const target = e.target as HTMLElement | null;
      const isEditable =
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.isContentEditable);
      if (!isEditable) {
        const text = (cd.getData("text/plain") || "").trim();
        if (/^<svg[\s>]/i.test(text) || /^<\?xml[\s\S]*?<svg[\s>]/i.test(text)) {
          e.preventDefault();
          const svgFile = new File([text], "pasted-logo.svg", { type: "image/svg+xml" });
          void uploadLogoFile(svgFile);
        }
      }
    };
    window.addEventListener("paste", handlePaste);
    return () => window.removeEventListener("paste", handlePaste);
  }, [isOpen, uploadLogoFile]);

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
    const files = Array.from(e.dataTransfer.files || []);
    const picked = files.find(isImageCandidate) || files[0];
    if (picked) {
      void uploadLogoFile(picked);
    }
  };

  const handleTextChange = (raw: string) => {
    const next = raw.slice(0, 20);
    setTextDraft(next);
    setUploadError(null);
    const cleaned = next.trim();
    if (cleaned) {
      setSelectedStudioAssetId("");
      onChange({ mode: "text", text: cleaned });
    } else if (lastUploadedAsset) {
      onChange({
        mode: "asset",
        asset_id: lastUploadedAsset.asset_id,
        source: "upload",
        label: lastUploadedAsset.label,
      });
    } else if (selectedStudioAssetId) {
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
  };

  const handleStudioSelect = (assetId: string) => {
    setSelectedStudioAssetId(assetId);
    setTextDraft("");
    setUploadError(null);
    setUploadSuccessLabel(null);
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

  const handleReset = () => {
    setTextDraft("");
    setSelectedStudioAssetId("");
    setLastUploadedAsset(null);
    setUploadError(null);
    setUploadSuccessLabel(null);
    onChange(null);
  };

  const isCustomOverride = Boolean(value);

  return (
    <div className="rounded-xl border border-[#e5e5ea] bg-[#fafafa] p-3 space-y-2">
      <div className="flex items-center justify-between gap-2">
        <div>
          <p className="text-[11px] font-bold uppercase tracking-wider text-[#6e6e73]">
            Insurer Logo (Snapshot &amp; Quotation)
          </p>
          <p className="text-[10.5px] text-[#8e8e93]">
            Drop, paste (Ctrl+V), or pick a logo for this quote only — Studio logos stay untouched.
          </p>
        </div>
        {isCustomOverride && (
          <button
            type="button"
            onClick={handleReset}
            title="Reset to Studio Default"
            className="inline-flex items-center gap-1 rounded-md border border-[#e5e5ea] bg-white px-2 py-1 text-[10.5px] font-semibold text-[#6e6e73] hover:text-[#1b1717] hover:border-neutral-400 cursor-pointer shrink-0"
          >
            <X size={11} weight="bold" />
            <span>Reset</span>
          </button>
        )}
      </div>

      <div className="flex flex-col sm:flex-row items-stretch gap-3">
        {/* Left: Single Interactive Drop / Paste / Click Box */}
        <div
          role="button"
          tabIndex={0}
          onClick={() => !uploading && fileInputRef.current?.click()}
          onKeyDown={(e) => {
            if ((e.key === "Enter" || e.key === " ") && !uploading) {
              e.preventDefault();
              fileInputRef.current?.click();
            }
          }}
          onDragOver={(e) => {
            e.preventDefault();
            e.stopPropagation();
            if (!isDragging) setIsDragging(true);
          }}
          onDragLeave={(e) => {
            e.preventDefault();
            e.stopPropagation();
            setIsDragging(false);
          }}
          onDrop={handleDrop}
          title="Click to browse, drag & drop an image, or press Ctrl+V to paste"
          className={`sm:w-[168px] shrink-0 rounded-xl border-2 border-dashed px-3 py-2.5 flex flex-col items-center justify-center gap-1.5 transition-colors cursor-pointer select-none ${
            isDragging
              ? "border-[#1b1717] bg-neutral-100"
              : "border-[#d1d1d6] bg-white hover:border-[#1b1717]"
          }`}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*,.svg,.webp,.png,.jpg,.jpeg,.gif,.avif,.bmp,.ico"
            className="hidden"
            onChange={(e) => void uploadLogoFile(e.target.files?.[0])}
          />

          <div className="h-10 min-w-[64px] max-w-[140px] flex items-center justify-center overflow-hidden">
            {uploading ? (
              <div className="flex items-center gap-1.5 text-[11px] font-semibold text-[#1b1717]">
                <Spinner size={15} className="animate-spin" />
                <span>Uploading...</span>
              </div>
            ) : previewText ? (
              <span
                className="inline-flex items-center justify-center rounded border-[1.5px] border-[#1b1717] px-2 py-0.5 font-extrabold text-[#1b1717] whitespace-nowrap leading-none"
                style={{
                  fontSize:
                    previewText.length <= 5 ? "12.5px" : previewText.length <= 10 ? "10.5px" : "9px",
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
                className="max-h-9 max-w-[136px] object-contain"
              />
            ) : (
              <span className="inline-flex items-center justify-center rounded border border-[#e5e5ea] bg-[#f5f5f7] px-2.5 py-1 text-[11.5px] font-extrabold text-[#1b1717] whitespace-nowrap">
                {getCompanyInitials(companyName)}
              </span>
            )}
          </div>

          <div className="flex items-center gap-1 text-[10px] font-semibold text-[#6e6e73]">
            <CloudArrowUp size={12} weight="bold" />
            <span>{isDragging ? "Drop image here" : "Drop, Paste or Click"}</span>
          </div>
          <div className="text-[9.5px] text-[#8e8e93]">PNG · JPG · WEBP · SVG</div>
        </div>

        {/* Right: 2 Simple Inline Controls (No Tabs) */}
        <div className="flex-1 min-w-0 flex flex-col justify-center gap-2">
          <div>
            <label className="block text-[10px] font-bold uppercase tracking-wider text-[#6e6e73] mb-1">
              Or Custom Text Box ({textDraft.length}/20)
            </label>
            <input
              type="text"
              maxLength={20}
              value={textDraft}
              onChange={(e) => handleTextChange(e.target.value)}
              placeholder="e.g. AIG, MSIG, RHB, ALLIANZ"
              className="w-full rounded-lg border border-[#e5e5ea] bg-white px-2.5 py-1.5 text-xs font-semibold text-[#1b1717] focus:outline-none focus:ring-2 focus:ring-[#1b1717]"
            />
          </div>

          <div>
            <label className="block text-[10px] font-bold uppercase tracking-wider text-[#6e6e73] mb-1">
              Or Stored Studio Logo
            </label>
            <select
              value={selectedStudioAssetId}
              onChange={(e) => handleStudioSelect(e.target.value)}
              disabled={libraryLoading}
              className="w-full rounded-lg border border-[#e5e5ea] bg-white px-2.5 py-1.5 text-xs font-medium text-[#1b1717] focus:outline-none focus:ring-2 focus:ring-[#1b1717] disabled:opacity-60"
            >
              <option value="">
                {defaultStudioAsset
                  ? `Default (Studio): ${defaultStudioAsset.company_name || defaultStudioAsset.label}`
                  : `Default (${localFallbackPath ? "Built-in logo" : `${getCompanyInitials(companyName)} badge`})`}
              </option>
              {library.map((item) => (
                <option key={item.asset_id} value={item.asset_id}>
                  {item.company_name ? `${item.company_name} — ${item.label}` : item.label}
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>

      {uploadSuccessLabel && !uploadError && (
        <p className="text-[11px] font-semibold text-emerald-700 truncate">
          Logo ready: {uploadSuccessLabel} — click Save below to apply to Snapshot &amp; Quotation.
        </p>
      )}
      {(uploadError || libraryError) && (
        <p className="text-[11px] font-semibold text-[#ed1c24] break-words">
          {uploadError || libraryError}
        </p>
      )}
    </div>
  );
}
