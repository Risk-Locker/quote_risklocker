"use client";

import React from "react";
import {
  ArrowCounterClockwise,
  Check,
  Eye,
  FloppyDisk,
  Layout,
  UsersThree,
} from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import type {
  ComparisonEntry,
  DynamicAddonDefinition,
  RoundingMode,
  TenureSpec,
} from "../types";
import { SnapshotBettermentNotesSection } from "./SnapshotBettermentNotesSection";
import { SnapshotCardHighlightSection } from "./SnapshotCardHighlightSection";
import { SnapshotProfilesSection } from "./SnapshotProfilesSection";
import {
  getToggleGroupsForTemplate,
  type BettermentNoteCase,
  type BettermentNoteVersionsMap,
  type SnapshotDefaultMeta,
  type SnapshotPreferencesState,
  type SnapshotProfile,
  type SnapshotSectionKey,
  type SnapshotTemplateId,
  type SnapshotTemplateMeta,
} from "./types";

interface SnapshotControlsPanelProps {
  current: SnapshotPreferencesState;
  defaultMeta: SnapshotDefaultMeta;
  templates: SnapshotTemplateMeta[];
  profiles: SnapshotProfile[];
  bettermentVersions: BettermentNoteVersionsMap;
  defaultProfileId: string | null;
  selectedProfile: SnapshotProfile | null;
  isProfileModified: boolean;
  activeDynamicAddons: DynamicAddonDefinition[];
  snapshotVisibleCards: ComparisonEntry[];
  visibleRanksMap: Record<string, number>;
  tenure: TenureSpec;
  roundingMode: RoundingMode;
  highlightedCardIds: ReadonlySet<string>;
  loading: boolean;
  saving: boolean;
  profileBusy: boolean;
  versionBusy: boolean;
  hasUnsavedDefaultChanges: boolean;
  onSelectTemplate: (templateId: SnapshotTemplateId) => void;
  onSelectProfile: (profileId: string) => void;
  onCreateProfile: (name: string) => Promise<boolean>;
  onRenameProfile: (profileId: string, name: string) => Promise<boolean>;
  onUpdateProfileSettings: (profileId: string) => Promise<boolean>;
  onDeleteProfile: (profileId: string) => Promise<boolean>;
  onToggleHighlightCard: (cardId: string) => void;
  onClearHighlights: () => void;
  onToggleSection: (key: SnapshotSectionKey) => void;
  onToggleAddon: (addonKey: string) => void;
  onSetGroupVisibility: (
    keys: SnapshotSectionKey[],
    visible: boolean,
    addonKeys?: string[]
  ) => void;
  onChangeBettermentNoteText: (caseKey: BettermentNoteCase, text: string) => void;
  onSelectBettermentVersion: (caseKey: BettermentNoteCase, versionId: string) => void;
  onResetBettermentCaseToFactory: (caseKey: BettermentNoteCase) => void;
  onCreateBettermentVersion: (
    caseKey: BettermentNoteCase,
    label: string,
    text: string
  ) => Promise<boolean>;
  onUpdateBettermentVersion: (
    caseKey: BettermentNoteCase,
    versionId: string,
    updates: { label?: string; text?: string }
  ) => Promise<boolean>;
  onDeleteBettermentVersion: (
    caseKey: BettermentNoteCase,
    versionId: string
  ) => Promise<boolean>;
  onSaveAsDefault: () => void;
  onResetToDefault: () => void;
  onShowAll: () => void;
}

function formatDefaultTimestamp(iso: string | null): string | null {
  if (!iso) return null;
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return null;
  return parsed.toLocaleString("en-MY", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export function SnapshotControlsPanel({
  current,
  defaultMeta,
  templates,
  profiles,
  bettermentVersions,
  defaultProfileId,
  selectedProfile,
  isProfileModified,
  activeDynamicAddons,
  snapshotVisibleCards,
  visibleRanksMap,
  tenure,
  roundingMode,
  highlightedCardIds,
  loading,
  saving,
  profileBusy,
  versionBusy,
  hasUnsavedDefaultChanges,
  onSelectTemplate,
  onSelectProfile,
  onCreateProfile,
  onRenameProfile,
  onUpdateProfileSettings,
  onDeleteProfile,
  onToggleHighlightCard,
  onClearHighlights,
  onToggleSection,
  onToggleAddon,
  onSetGroupVisibility,
  onChangeBettermentNoteText,
  onSelectBettermentVersion,
  onResetBettermentCaseToFactory,
  onCreateBettermentVersion,
  onUpdateBettermentVersion,
  onDeleteBettermentVersion,
  onSaveAsDefault,
  onResetToDefault,
  onShowAll,
}: SnapshotControlsPanelProps) {
  const formattedUpdatedAt = formatDefaultTimestamp(defaultMeta.updatedAt);
  const allVisible =
    Object.values(current.visibility).every(Boolean) &&
    activeDynamicAddons.every((addon) => !current.hidden_addons[addon.key]);
  const toggleGroups = getToggleGroupsForTemplate(current.template_id);
  const saveDefaultLabel =
    selectedProfile && !isProfileModified
      ? `Set "${selectedProfile.name}" as Default`
      : "Set as Team Default";

  return (
    <aside className="w-[316px] shrink-0 border-r border-[var(--rl-border)] bg-[var(--rl-surface)] flex flex-col h-full overflow-hidden">
      <div className="flex-1 overflow-y-auto px-4 py-4 space-y-4">
        {/* Template Selector */}
        <section className="space-y-1.5">
          <div className="flex items-center justify-between">
            <label
              htmlFor="snapshot-template-select"
              className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] flex items-center gap-1.5"
            >
              <Layout size={13} weight="bold" />
              Snapshot Template
            </label>
          </div>
          <select
            id="snapshot-template-select"
            value={current.template_id}
            onChange={(e) => onSelectTemplate(e.target.value as SnapshotTemplateId)}
            disabled={loading}
            className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2.5 py-2 text-[12.5px] font-semibold text-[var(--rl-text-strong)] focus:outline-none focus:border-[var(--rl-text-strong)] disabled:opacity-60"
          >
            {templates.map((tpl) => (
              <option key={tpl.id} value={tpl.id}>
                {tpl.name}
              </option>
            ))}
          </select>
        </section>

        {/* Team Customization Profiles (scoped to active template) */}
        <SnapshotProfilesSection
          profiles={profiles}
          selectedProfile={selectedProfile}
          defaultProfileId={defaultProfileId}
          isProfileModified={isProfileModified}
          activeDynamicAddons={activeDynamicAddons}
          loading={loading}
          profileBusy={profileBusy}
          onSelectProfile={onSelectProfile}
          onCreateProfile={onCreateProfile}
          onRenameProfile={onRenameProfile}
          onUpdateProfileSettings={onUpdateProfileSettings}
          onDeleteProfile={onDeleteProfile}
        />

        {/* Global Team Default Attribution */}
        <section className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-3 py-2.5 space-y-1">
          <div className="flex items-center gap-1.5 text-[11px] font-bold text-[var(--rl-text-strong)]">
            <UsersThree size={14} weight="bold" className="text-[var(--rl-red)] shrink-0" />
            <span>Global Team Default</span>
            {hasUnsavedDefaultChanges && (
              <span className="ml-auto rounded-[var(--rl-radius-sm)] bg-[#fff1f2] border border-[#fecdd3] px-1.5 py-0.5 text-[10px] font-bold text-[var(--rl-red)]">
                Modified
              </span>
            )}
          </div>
          {loading ? (
            <p className="text-[11px] text-[var(--rl-text-muted)]">Loading team default...</p>
          ) : defaultMeta.isCustomized && defaultMeta.updatedByName ? (
            <p className="text-[11px] text-[var(--rl-text-muted)] leading-snug">
              Last set by{" "}
              <span className="font-semibold text-[var(--rl-text-strong)]">
                {defaultMeta.updatedByName}
              </span>
              {formattedUpdatedAt ? ` on ${formattedUpdatedAt}` : ""}
            </p>
          ) : (
            <p className="text-[11px] text-[var(--rl-text-muted)] leading-snug">
              Using factory default (all sections visible).
            </p>
          )}
        </section>

        {/* Ephemeral Manual Card Highlighting (not stored in profiles/defaults) */}
        <SnapshotCardHighlightSection
          cards={snapshotVisibleCards}
          visibleRanksMap={visibleRanksMap}
          tenure={tenure}
          roundingMode={roundingMode}
          rankBadgeVisible={current.visibility.rank_badge}
          highlightedCardIds={highlightedCardIds}
          onToggleHighlightCard={onToggleHighlightCard}
          onClearHighlights={onClearHighlights}
          onDisableRankBadge={() => {
            if (current.visibility.rank_badge) {
              onToggleSection("rank_badge");
            }
          }}
        />

        {/* Grouped Show / Hide Toggles */}
        <div className="space-y-3.5">
          {toggleGroups.map((group) => {
            const isSpecsGroup = group.id === "specs";
            const groupSectionKeys = group.items.map((item) => item.key);
            const addonKeys = isSpecsGroup
              ? activeDynamicAddons.map((addon) => addon.key)
              : [];

            const enabledSectionsCount = group.items.filter(
              (item) => current.visibility[item.key]
            ).length;
            const enabledAddonsCount = addonKeys.filter(
              (addonKey) => !current.hidden_addons[addonKey]
            ).length;
            const totalCount = group.items.length + addonKeys.length;
            const enabledCount = enabledSectionsCount + enabledAddonsCount;
            const allGroupEnabled = enabledCount === totalCount;

            return (
              <section key={group.id} className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                    {group.title}
                  </span>
                  <div className="flex items-center gap-2">
                    <span className="text-[10.5px] font-semibold tabular-nums text-[var(--rl-text-muted)]">
                      {enabledCount}/{totalCount}
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        onSetGroupVisibility(groupSectionKeys, !allGroupEnabled, addonKeys)
                      }
                      className="text-[10.5px] font-semibold text-[var(--rl-red)] hover:underline cursor-pointer"
                    >
                      {allGroupEnabled ? "Hide all" : "Show all"}
                    </button>
                  </div>
                </div>

                <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white divide-y divide-[#f1f1f4] overflow-hidden">
                  {group.items.map((item) => {
                    const isChecked = current.visibility[item.key];
                    const isChildNote = item.key === "betterment_waiver_note";
                    const disabledByParent =
                      (item.key === "valuation_badge" && !current.visibility.sum_insured) ||
                      (isChildNote && !current.visibility.betterment_waiver);

                    return (
                      <button
                        key={item.key}
                        type="button"
                        aria-pressed={isChecked}
                        disabled={disabledByParent}
                        onClick={() => onToggleSection(item.key)}
                        className={`w-full flex items-center justify-between gap-2.5 ${
                          isChildNote ? "pl-5 pr-2.5" : "px-2.5"
                        } py-1.5 text-left transition-colors ${
                          disabledByParent
                            ? "opacity-45 cursor-not-allowed bg-[#fafafa]"
                            : "hover:bg-[var(--rl-bg)] cursor-pointer"
                        }`}
                        title={
                          item.key === "valuation_badge" && !current.visibility.sum_insured
                            ? "Enable Sum Insured to show Valuation Tag"
                            : isChildNote && !current.visibility.betterment_waiver
                              ? "Enable Betterment Waiver to show explanation note"
                              : undefined
                        }
                      >
                        <span
                          className={`text-[12px] font-medium truncate ${
                            isChecked
                              ? "text-[var(--rl-text-strong)]"
                              : "text-[var(--rl-text-muted)] line-through"
                          }`}
                        >
                          {item.label}
                        </span>
                        <span
                          className={`h-4 w-4 shrink-0 rounded-[4px] border flex items-center justify-center transition-colors ${
                            isChecked
                              ? "bg-[var(--rl-text-strong)] border-[var(--rl-text-strong)] text-white"
                              : "bg-white border-[#d1d1d6] text-transparent"
                          }`}
                        >
                          <Check size={10} weight="bold" />
                        </span>
                      </button>
                    );
                  })}

                  {isSpecsGroup &&
                    activeDynamicAddons.map((addon, idx) => {
                      const isChecked = !current.hidden_addons[addon.key];
                      return (
                        <button
                          key={addon.key}
                          type="button"
                          aria-pressed={isChecked}
                          onClick={() => onToggleAddon(addon.key)}
                          className="w-full flex items-center justify-between gap-2.5 px-2.5 py-1.5 text-left hover:bg-[var(--rl-bg)] cursor-pointer transition-colors"
                        >
                          <span
                            className={`text-[12px] font-medium truncate ${
                              isChecked
                                ? "text-[var(--rl-text-strong)]"
                                : "text-[var(--rl-text-muted)] line-through"
                            }`}
                          >
                            {8 + idx}. {addon.label}
                          </span>
                          <span
                            className={`h-4 w-4 shrink-0 rounded-[4px] border flex items-center justify-center transition-colors ${
                              isChecked
                                ? "bg-[var(--rl-text-strong)] border-[var(--rl-text-strong)] text-white"
                                : "bg-white border-[#d1d1d6] text-transparent"
                            }`}
                          >
                            <Check size={10} weight="bold" />
                          </span>
                        </button>
                      );
                    })}
                </div>
              </section>
            );
          })}
        </div>

        {/* Betterment Waiver Elaboration Wording & Per-Case Versions */}
        <SnapshotBettermentNotesSection
          cards={snapshotVisibleCards}
          bettermentRowVisible={current.visibility.betterment_waiver}
          bettermentNoteVisible={current.visibility.betterment_waiver_note}
          bettermentNotes={current.betterment_notes}
          bettermentVersions={bettermentVersions}
          loading={loading}
          versionBusy={versionBusy}
          onToggleNoteVisibility={() => onToggleSection("betterment_waiver_note")}
          onChangeNoteText={onChangeBettermentNoteText}
          onSelectVersion={onSelectBettermentVersion}
          onResetCaseToFactory={onResetBettermentCaseToFactory}
          onCreateVersion={onCreateBettermentVersion}
          onUpdateVersion={onUpdateBettermentVersion}
          onDeleteVersion={onDeleteBettermentVersion}
        />
      </div>

      {/* Sticky Footer Actions */}
      <div className="border-t border-[var(--rl-border)] bg-[var(--rl-bg)] px-4 py-3 space-y-2 shrink-0">
        <Button
          variant="primary"
          size="sm"
          onClick={onSaveAsDefault}
          loading={saving}
          disabled={loading || profileBusy || (defaultMeta.isCustomized && !hasUnsavedDefaultChanges)}
          icon={<FloppyDisk size={14} weight="bold" />}
          className="w-full justify-center font-bold bg-[var(--rl-text-strong)] hover:bg-black text-white"
        >
          <span className="truncate">{saveDefaultLabel}</span>
        </Button>
        <div className="grid grid-cols-2 gap-2">
          <Button
            variant="secondary"
            size="sm"
            onClick={onResetToDefault}
            disabled={!hasUnsavedDefaultChanges || saving || loading || profileBusy}
            icon={<ArrowCounterClockwise size={13} weight="bold" />}
            className="w-full justify-center text-[11.5px] font-semibold"
          >
            Reset
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={onShowAll}
            disabled={allVisible || saving || loading || profileBusy}
            icon={<Eye size={13} weight="bold" />}
            className="w-full justify-center text-[11.5px] font-semibold"
          >
            Show All
          </Button>
        </div>
      </div>
    </aside>
  );
}
