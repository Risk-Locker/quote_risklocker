"use client";

import React, { useEffect, useMemo, useState } from "react";
import { Camera, ChatCircleDots, Check, Copy, DownloadSimple, SlidersHorizontal, X } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import type {
  CompanyAddonCatalog,
  ComparisonEntry,
  DynamicAddonDefinition,
  RoundingMode,
  TenureSpec,
} from "../types";
import { SnapshotControlsPanel } from "../snapshot/SnapshotControlsPanel";
import { ExecutiveSnapshotTemplate } from "../snapshot/templates/ExecutiveSnapshotTemplate";
import { useSnapshotPreferences } from "../snapshot/useSnapshotPreferences";

interface SnapshotPreviewModalProps {
  isOpen: boolean;
  onClose: () => void;
  onCopy: () => void;
  isCopying: boolean;
  onDownload: () => void;
  isDownloading: boolean;
  gridRef: React.RefObject<HTMLDivElement | null>;
  tenure: TenureSpec;
  snapshotVisibleCards: ComparisonEntry[];
  activeWinnerPeriod: string;
  visibleRanksMap: Record<string, number>;
  ncdData?: {
    current?: number | null;
    next?: number | null;
  };
  roundingMode?: RoundingMode;
  activeDynamicAddons?: DynamicAddonDefinition[];
  companyAddonCatalogs?: Record<string, CompanyAddonCatalog>;
  showBundleRow?: boolean;
  onOpenWhatsAppTeaser?: () => void;
  onQuickCopyWhatsApp?: () => void;
  copiedWhatsApp?: boolean;
  whatsappConfirmed?: boolean;
}

export function SnapshotPreviewModal({
  isOpen,
  onClose,
  onCopy,
  isCopying,
  onDownload,
  isDownloading,
  gridRef,
  tenure,
  snapshotVisibleCards,
  activeWinnerPeriod,
  visibleRanksMap,
  ncdData,
  roundingMode = "exact",
  activeDynamicAddons = [],
  companyAddonCatalogs = {},
  showBundleRow = false,
  onOpenWhatsAppTeaser,
  onQuickCopyWhatsApp,
  copiedWhatsApp = false,
  whatsappConfirmed = false,
}: SnapshotPreviewModalProps) {
  const [failedLogos, setFailedLogos] = useState<Record<string, boolean>>({});
  const [showControls, setShowControls] = useState(true);
  const [highlightedCardIds, setHighlightedCardIds] = useState<string[]>([]);

  const {
    current,
    defaultMeta,
    templates,
    profiles,
    bettermentVersions,
    defaultProfileId,
    selectedProfile,
    isProfileModified,
    loading,
    saving,
    profileBusy,
    versionBusy,
    hasUnsavedDefaultChanges,
    hiddenCount,
    setTemplateId,
    selectProfile,
    toggleSection,
    toggleAddon,
    setGroupVisibility,
    resetToSavedDefault,
    showAllSections,
    setBettermentNoteText,
    selectBettermentVersion,
    resetBettermentCaseToFactory,
    saveAsDefault,
    createProfile,
    updateProfile,
    deleteProfile,
    createBettermentVersion,
    updateBettermentVersion,
    deleteBettermentVersion,
  } = useSnapshotPreferences(isOpen, activeDynamicAddons);

  useEffect(() => {
    if (isOpen) {
      setFailedLogos({});
    }
  }, [isOpen]);

  useEffect(() => {
    setHighlightedCardIds([]);
  }, [tenure.id]);

  const activeHighlightedCardIds = useMemo(() => {
    const validIds = new Set(snapshotVisibleCards.map((card) => card.id));
    return new Set(highlightedCardIds.filter((id) => validIds.has(id)));
  }, [highlightedCardIds, snapshotVisibleCards]);

  if (!isOpen) return null;

  const cardCount = snapshotVisibleCards.length;

  const handleLogoError = (logoKey: string) => {
    setFailedLogos((prev) => ({ ...prev, [logoKey]: true }));
  };

  const handleToggleHighlightCard = (cardId: string) => {
    setHighlightedCardIds((prev) =>
      prev.includes(cardId) ? prev.filter((id) => id !== cardId) : [...prev, cardId]
    );
  };

  const handleClearHighlights = () => {
    setHighlightedCardIds([]);
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-xs flex items-center justify-center p-4 overflow-y-auto no-print">
      <div className="bg-white rounded-3xl shadow-2xl border border-neutral-200 max-w-[96vw] w-full flex flex-col h-[94vh] max-h-[94vh] overflow-hidden animate-in fade-in zoom-in-95 duration-200">
        {/* Modal Control Header */}
        <div className="flex items-center justify-between gap-4 px-6 py-4 border-b border-[#e5e5ea] bg-[#f5f5f7] shrink-0">
          <div className="min-w-0">
            <div className="flex items-center gap-2.5 flex-wrap">
              <h3 className="text-base font-bold text-[#1b1717] flex items-center gap-2">
                <Camera size={20} weight="fill" className="text-[#1b1717]" />
                Executive Comparison Snapshot Grid
              </h3>
              {selectedProfile && (
                <span className="inline-flex items-center rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-2 py-0.5 text-[11px] font-semibold text-[#1b1717]">
                  Profile:{" "}
                  <span className="ml-1 font-bold">{selectedProfile.name}</span>
                  {isProfileModified && (
                    <span className="ml-1 text-[#ed1c24] font-bold">· Modified</span>
                  )}
                </span>
              )}
              {defaultMeta.isCustomized && defaultMeta.updatedByName && (
                <span className="inline-flex items-center rounded-[var(--rl-radius-sm)] border border-[#e5e5ea] bg-white px-2 py-0.5 text-[11px] font-semibold text-[#6e6e73]">
                  Default by{" "}
                  <span className="ml-1 font-bold text-[#1b1717]">
                    {defaultMeta.updatedByName}
                  </span>
                </span>
              )}
            </div>
            <p className="text-xs text-[#6e6e73] mt-0.5">
              High-resolution landscape snapshot of {cardCount}{" "}
              {current.visibility.rank_badge ? "ranked " : ""}underwriter option
              {cardCount !== 1 ? "s" : ""}
              {hiddenCount > 0 ? ` · ${hiddenCount} hidden` : ""}
              {activeHighlightedCardIds.size > 0
                ? ` · ${activeHighlightedCardIds.size} highlighted`
                : ""}
            </p>
          </div>

          <div className="flex items-center justify-end gap-2 flex-wrap shrink-0">
            <Button
              variant={showControls ? "primary" : "secondary"}
              size="sm"
              onClick={() => setShowControls((prev) => !prev)}
              icon={<SlidersHorizontal size={15} weight="bold" />}
              className={
                showControls
                  ? "bg-[#1b1717] hover:bg-black text-white font-bold"
                  : "font-bold border-neutral-300 hover:border-black"
              }
            >
              <span>Customize</span>
              {(hiddenCount > 0 ||
                hasUnsavedDefaultChanges ||
                activeHighlightedCardIds.size > 0) && (
                <span
                  className={`ml-1 rounded px-1.5 py-0.5 text-[10px] font-bold leading-none ${
                    showControls
                      ? "bg-white/20 text-white"
                      : "bg-[#ed1c24] text-white"
                  }`}
                >
                  {hiddenCount > 0 ? hiddenCount : "•"}
                </span>
              )}
            </Button>

            {onOpenWhatsAppTeaser && (
              <div className="inline-flex items-center rounded-lg overflow-hidden bg-white shadow-2xs border border-[#e5e5ea]">
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={onOpenWhatsAppTeaser}
                  icon={<ChatCircleDots weight="bold" size={15} className="text-emerald-700" />}
                  className="border-0 rounded-none bg-white hover:bg-neutral-50 text-[#1b1717] text-xs font-semibold shadow-none"
                  title="Open WhatsApp Teaser Studio (single/multi, styles, AI rewrite & templates)"
                >
                  <span>WhatsApp Teaser</span>
                  {whatsappConfirmed && (
                    <span
                      className="ml-1 inline-block h-1.5 w-1.5 rounded-full bg-emerald-600"
                      title="Confirmed teaser fixed for this comparison"
                    />
                  )}
                </Button>
                {onQuickCopyWhatsApp && (
                  <button
                    type="button"
                    onClick={onQuickCopyWhatsApp}
                    title="Quick-copy confirmed or default WhatsApp teaser"
                    className={`inline-flex items-center justify-center px-2 min-h-[32px] border-l border-[#e5e5ea] text-xs font-semibold transition-colors cursor-pointer ${
                      copiedWhatsApp
                        ? "bg-emerald-50 text-emerald-700"
                        : "bg-white hover:bg-neutral-50 text-neutral-600"
                    }`}
                  >
                    {copiedWhatsApp ? (
                      <Check weight="bold" size={14} className="text-emerald-600" />
                    ) : (
                      <Copy weight="bold" size={14} />
                    )}
                  </button>
                )}
              </div>
            )}

            <Button
              variant="secondary"
              size="sm"
              onClick={onCopy}
              loading={isCopying}
              icon={<Copy size={15} weight="bold" />}
              className="font-bold border-neutral-300 hover:border-black"
            >
              Copy to Clipboard
            </Button>
            <Button
              variant="primary"
              size="sm"
              onClick={onDownload}
              loading={isDownloading}
              icon={<DownloadSimple size={15} weight="bold" />}
              className="bg-[#1b1717] hover:bg-black text-white font-bold"
            >
              Download PNG
            </Button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-xl border border-neutral-300 hover:bg-neutral-200 text-neutral-600 transition-colors ml-1 cursor-pointer"
              title="Close Snapshot"
              aria-label="Close Snapshot"
            >
              <X size={18} weight="bold" />
            </button>
          </div>
        </div>

        {/* Modal Body: Collapsible Customization Panel + Scrollable Canvas Container */}
        <div className="flex-1 min-h-0 flex overflow-hidden">
          {showControls && (
            <SnapshotControlsPanel
              current={current}
              defaultMeta={defaultMeta}
              templates={templates}
              profiles={profiles}
              bettermentVersions={bettermentVersions}
              defaultProfileId={defaultProfileId}
              selectedProfile={selectedProfile}
              isProfileModified={isProfileModified}
              activeDynamicAddons={activeDynamicAddons}
              snapshotVisibleCards={snapshotVisibleCards}
              visibleRanksMap={visibleRanksMap}
              tenure={tenure}
              roundingMode={roundingMode}
              highlightedCardIds={activeHighlightedCardIds}
              loading={loading}
              saving={saving}
              profileBusy={profileBusy}
              versionBusy={versionBusy}
              hasUnsavedDefaultChanges={hasUnsavedDefaultChanges}
              onSelectTemplate={setTemplateId}
              onSelectProfile={selectProfile}
              onCreateProfile={createProfile}
              onRenameProfile={(profileId, name) => updateProfile(profileId, { name })}
              onUpdateProfileSettings={(profileId) =>
                updateProfile(profileId, { useCurrentSettings: true })
              }
              onDeleteProfile={deleteProfile}
              onToggleHighlightCard={handleToggleHighlightCard}
              onClearHighlights={handleClearHighlights}
              onToggleSection={toggleSection}
              onToggleAddon={toggleAddon}
              onSetGroupVisibility={setGroupVisibility}
              onChangeBettermentNoteText={setBettermentNoteText}
              onSelectBettermentVersion={selectBettermentVersion}
              onResetBettermentCaseToFactory={resetBettermentCaseToFactory}
              onCreateBettermentVersion={createBettermentVersion}
              onUpdateBettermentVersion={updateBettermentVersion}
              onDeleteBettermentVersion={deleteBettermentVersion}
              onSaveAsDefault={saveAsDefault}
              onResetToDefault={resetToSavedDefault}
              onShowAll={showAllSections}
            />
          )}

          <div className="flex-1 min-w-0 overflow-auto bg-neutral-100">
            <div className="min-w-full w-fit p-6 flex justify-center items-start">
              <div className="rounded-xl overflow-hidden shadow-2xl border border-neutral-200 shrink-0 bg-white">
                {/* Full-Bleed Export Target for html-to-image */}
                <div ref={gridRef} className="w-fit bg-white">
                  {current.template_id === "executive_v1" && (
                    <ExecutiveSnapshotTemplate
                      tenure={tenure}
                      snapshotVisibleCards={snapshotVisibleCards}
                      activeWinnerPeriod={activeWinnerPeriod}
                      visibleRanksMap={visibleRanksMap}
                      ncdData={ncdData}
                      roundingMode={roundingMode}
                      activeDynamicAddons={activeDynamicAddons}
                      companyAddonCatalogs={companyAddonCatalogs}
                      showBundleRow={showBundleRow}
                      visibility={current.visibility}
                      hiddenAddons={current.hidden_addons}
                      bettermentNotes={current.betterment_notes}
                      highlightedCardIds={activeHighlightedCardIds}
                      failedLogos={failedLogos}
                      onLogoError={handleLogoError}
                    />
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
