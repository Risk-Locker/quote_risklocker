"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowCounterClockwise,
  CaretDown,
  CaretRight,
  Check,
  Eye,
  EyeSlash,
  FloppyDisk,
  NotePencil,
  PencilSimple,
  Plus,
  Trash,
  X,
} from "@phosphor-icons/react";
import type { ComparisonEntry } from "../types";
import { formatBettermentSubtext, resolveCardBettermentCase } from "./formatters";
import {
  MAX_BETTERMENT_NOTE_TEXT_LENGTH,
  MAX_BETTERMENT_VERSION_LABEL_LENGTH,
  normalizeNoteWhitespace,
  type BettermentNoteCase,
  type BettermentNoteVersionsMap,
  type BettermentNotesConfig,
} from "./types";

interface SnapshotBettermentNotesSectionProps {
  cards: ComparisonEntry[];
  bettermentRowVisible: boolean;
  bettermentNoteVisible: boolean;
  bettermentNotes: BettermentNotesConfig;
  bettermentVersions: BettermentNoteVersionsMap;
  loading: boolean;
  versionBusy: boolean;
  onToggleNoteVisibility: () => void;
  onChangeNoteText: (caseKey: BettermentNoteCase, text: string) => void;
  onSelectVersion: (caseKey: BettermentNoteCase, versionId: string) => void;
  onResetCaseToFactory: (caseKey: BettermentNoteCase) => void;
  onCreateVersion: (
    caseKey: BettermentNoteCase,
    label: string,
    text: string
  ) => Promise<boolean>;
  onUpdateVersion: (
    caseKey: BettermentNoteCase,
    versionId: string,
    updates: { label?: string; text?: string }
  ) => Promise<boolean>;
  onDeleteVersion: (
    caseKey: BettermentNoteCase,
    versionId: string
  ) => Promise<boolean>;
}

const CASE_TABS: Array<{
  key: BettermentNoteCase;
  shortLabel: string;
  hint: string;
}> = [
  {
    key: "waived",
    shortLabel: "Yes (0%)",
    hint: "Shown when Betterment Waiver is Yes (0%).",
  },
  {
    key: "copay",
    shortLabel: "No (X%)",
    hint: "Shown when a percentage co-pay applies (use {rate} for card %).",
  },
  {
    key: "not_covered",
    shortLabel: "No (100%)",
    hint: "Shown when Betterment Waiver is bare No (no percentage).",
  },
];

export function SnapshotBettermentNotesSection({
  cards,
  bettermentRowVisible,
  bettermentNoteVisible,
  bettermentNotes,
  bettermentVersions,
  loading,
  versionBusy,
  onToggleNoteVisibility,
  onChangeNoteText,
  onSelectVersion,
  onResetCaseToFactory,
  onCreateVersion,
  onUpdateVersion,
  onDeleteVersion,
}: SnapshotBettermentNotesSectionProps) {
  const { presentCases, sampleCopayRate } = useMemo(() => {
    const present = new Set<BettermentNoteCase>();
    let firstCopayRate: string | null = null;
    for (const card of cards) {
      const resolved = resolveCardBettermentCase(card);
      present.add(resolved.caseKey);
      if (resolved.caseKey === "copay" && resolved.rateText && !firstCopayRate) {
        firstCopayRate = resolved.rateText;
      }
    }
    return { presentCases: present, sampleCopayRate: firstCopayRate ?? "30%" };
  }, [cards]);

  const [expanded, setExpanded] = useState(true);
  const [activeCase, setActiveCase] = useState<BettermentNoteCase>(() => {
    if (presentCases.has("waived")) return "waived";
    if (presentCases.has("copay")) return "copay";
    if (presentCases.has("not_covered")) return "not_covered";
    return "waived";
  });
  const [creating, setCreating] = useState(false);
  const [newLabel, setNewLabel] = useState("");
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  const caseVersions = useMemo(
    () => bettermentVersions[activeCase] ?? [],
    [bettermentVersions, activeCase]
  );
  const selectedVersionId = bettermentNotes.selected_version_ids?.[activeCase] ?? null;
  const selectedVersion = useMemo(
    () => caseVersions.find((v) => v.id === selectedVersionId) ?? null,
    [caseVersions, selectedVersionId]
  );

  const currentText = bettermentNotes[activeCase] ?? "";
  const isVersionModified = Boolean(
    selectedVersion &&
      normalizeNoteWhitespace(currentText) !== normalizeNoteWhitespace(selectedVersion.text)
  );

  useEffect(() => {
    setCreating(false);
    setNewLabel("");
    setRenamingId(null);
    setRenameValue("");
    setConfirmDeleteId(null);
  }, [activeCase]);

  useEffect(() => {
    if (renamingId && !caseVersions.some((v) => v.id === renamingId)) {
      setRenamingId(null);
      setRenameValue("");
    }
    if (confirmDeleteId && !caseVersions.some((v) => v.id === confirmDeleteId)) {
      setConfirmDeleteId(null);
    }
  }, [caseVersions, renamingId, confirmDeleteId]);

  const activeTabMeta = CASE_TABS.find((t) => t.key === activeCase)!;
  const previewSubtext = formatBettermentSubtext(
    currentText,
    activeCase === "copay" ? sampleCopayRate : activeCase === "waived" ? "0%" : null
  );

  const handleInsertRateToken = () => {
    const el = textareaRef.current;
    if (!el) {
      const next = `${currentText}${currentText.endsWith(" ") || !currentText ? "" : " "}{rate}`;
      onChangeNoteText(activeCase, next.slice(0, MAX_BETTERMENT_NOTE_TEXT_LENGTH));
      return;
    }
    const start = el.selectionStart ?? currentText.length;
    const end = el.selectionEnd ?? currentText.length;
    const before = currentText.slice(0, start);
    const after = currentText.slice(end);
    const inserted = `${before}{rate}${after}`.slice(0, MAX_BETTERMENT_NOTE_TEXT_LENGTH);
    onChangeNoteText(activeCase, inserted);
    requestAnimationFrame(() => {
      el.focus();
      const pos = Math.min(start + 6, inserted.length);
      el.setSelectionRange(pos, pos);
    });
  };

  const handleSubmitCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newLabel.trim() || versionBusy) return;
    const ok = await onCreateVersion(activeCase, newLabel, currentText);
    if (ok) {
      setCreating(false);
      setNewLabel("");
    }
  };

  const handleSubmitRename = async (e: React.FormEvent, versionId: string) => {
    e.preventDefault();
    if (!renameValue.trim() || versionBusy) return;
    const ok = await onUpdateVersion(activeCase, versionId, { label: renameValue });
    if (ok) {
      setRenamingId(null);
      setRenameValue("");
    }
  };

  const handleConfirmDelete = async (versionId: string) => {
    if (versionBusy) return;
    const ok = await onDeleteVersion(activeCase, versionId);
    if (ok) {
      setConfirmDeleteId(null);
    }
  };

  const noteEffectivelyVisible = bettermentRowVisible && bettermentNoteVisible;

  return (
    <section className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => setExpanded((prev) => !prev)}
          className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer"
        >
          {expanded ? <CaretDown size={11} weight="bold" /> : <CaretRight size={11} weight="bold" />}
          <NotePencil size={13} weight="bold" />
          <span>Betterment Note</span>
        </button>

        <button
          type="button"
          onClick={onToggleNoteVisibility}
          disabled={!bettermentRowVisible}
          aria-pressed={noteEffectivelyVisible}
          title={
            !bettermentRowVisible
              ? "Enable 5. Betterment Waiver above first"
              : bettermentNoteVisible
                ? "Hide betterment elaboration message"
                : "Show betterment elaboration message"
          }
          className={`inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border px-2 py-0.5 text-[10.5px] font-bold transition-colors ${
            !bettermentRowVisible
              ? "border-[var(--rl-border)] bg-[#fafafa] text-[var(--rl-text-muted)] opacity-50 cursor-not-allowed"
              : bettermentNoteVisible
                ? "border-[var(--rl-text-strong)] bg-[var(--rl-text-strong)] text-white cursor-pointer"
                : "border-[var(--rl-border)] bg-white text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer"
          }`}
        >
          {noteEffectivelyVisible ? <Eye size={11} weight="bold" /> : <EyeSlash size={11} weight="bold" />}
          <span>{noteEffectivelyVisible ? "Shown" : "Hidden"}</span>
        </button>
      </div>

      {expanded && (
        <div
          className={`rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-2.5 space-y-2.5 ${
            !noteEffectivelyVisible ? "opacity-65" : ""
          }`}
        >
          {/* 3 Case Tabs */}
          <div className="grid grid-cols-3 gap-1 rounded-[var(--rl-radius-sm)] bg-[var(--rl-bg)] p-1 border border-[var(--rl-border)]">
            {CASE_TABS.map((tab) => {
              const isActive = activeCase === tab.key;
              const isPresent = presentCases.has(tab.key);
              return (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => setActiveCase(tab.key)}
                  className={`relative flex items-center justify-center gap-1 rounded-[4px] px-1.5 py-1 text-[10.5px] font-bold transition-colors cursor-pointer ${
                    isActive
                      ? "bg-white text-[var(--rl-text-strong)] shadow-xs border border-[var(--rl-border)]"
                      : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                  }`}
                  title={tab.hint}
                >
                  <span className="truncate">{tab.shortLabel}</span>
                  {isPresent && (
                    <span
                      className="h-1.5 w-1.5 rounded-full bg-[var(--rl-red)] shrink-0"
                      title="Present on current snapshot cards"
                    />
                  )}
                </button>
              );
            })}
          </div>

          <p className="text-[10.5px] text-[var(--rl-text-muted)] leading-snug">
            {activeTabMeta.hint}
          </p>

          {/* Saved Wording Versions for Active Case */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-[10.5px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                Wording Versions ({caseVersions.length})
              </span>
              <button
                type="button"
                onClick={() => {
                  setRenamingId(null);
                  setConfirmDeleteId(null);
                  setNewLabel("");
                  setCreating((prev) => !prev);
                }}
                disabled={loading || versionBusy}
                className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 py-0.5 text-[10.5px] font-bold text-[var(--rl-text-strong)] hover:border-[var(--rl-text-strong)] disabled:opacity-50 cursor-pointer"
              >
                {creating ? <X size={10} weight="bold" /> : <Plus size={10} weight="bold" />}
                <span>{creating ? "Cancel" : "New"}</span>
              </button>
            </div>

            {creating && (
              <form
                onSubmit={handleSubmitCreate}
                className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-text-strong)] bg-[var(--rl-bg)] p-2 space-y-1.5"
              >
                <input
                  type="text"
                  value={newLabel}
                  onChange={(e) => setNewLabel(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Escape") setCreating(false);
                  }}
                  placeholder="e.g. Short Wording, Formal..."
                  maxLength={MAX_BETTERMENT_VERSION_LABEL_LENGTH}
                  autoFocus
                  disabled={versionBusy}
                  className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 py-1 text-[11.5px] font-medium text-[var(--rl-text-strong)] placeholder:text-[var(--rl-text-muted)] focus:outline-none focus:border-[var(--rl-text-strong)]"
                />
                <div className="flex items-center justify-end gap-1.5">
                  <button
                    type="button"
                    onClick={() => setCreating(false)}
                    disabled={versionBusy}
                    className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 py-0.5 text-[10.5px] font-semibold text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={!newLabel.trim() || versionBusy}
                    className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] bg-[var(--rl-text-strong)] px-2 py-0.5 text-[10.5px] font-bold text-white hover:bg-black disabled:opacity-45 cursor-pointer"
                  >
                    <Check size={10} weight="bold" />
                    <span>Save Version</span>
                  </button>
                </div>
              </form>
            )}

            <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] divide-y divide-[#f1f1f4] max-h-[136px] overflow-y-auto">
              {caseVersions.map((ver) => {
                const isSelected = selectedVersionId === ver.id;

                if (renamingId === ver.id) {
                  return (
                    <form
                      key={ver.id}
                      onSubmit={(e) => handleSubmitRename(e, ver.id)}
                      className="p-1.5 bg-[var(--rl-bg)] flex items-center gap-1"
                    >
                      <input
                        type="text"
                        value={renameValue}
                        onChange={(e) => setRenameValue(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Escape") setRenamingId(null);
                        }}
                        maxLength={MAX_BETTERMENT_VERSION_LABEL_LENGTH}
                        autoFocus
                        disabled={versionBusy}
                        className="flex-1 min-w-0 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 py-0.5 text-[11.5px] font-medium text-[var(--rl-text-strong)] focus:outline-none focus:border-[var(--rl-text-strong)]"
                      />
                      <button
                        type="submit"
                        disabled={!renameValue.trim() || versionBusy}
                        title="Save Name"
                        className="p-1 rounded-[var(--rl-radius-sm)] bg-[var(--rl-text-strong)] text-white hover:bg-black disabled:opacity-45 cursor-pointer"
                      >
                        <Check size={11} weight="bold" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setRenamingId(null)}
                        disabled={versionBusy}
                        title="Cancel"
                        className="p-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white text-[var(--rl-text-muted)] cursor-pointer"
                      >
                        <X size={11} weight="bold" />
                      </button>
                    </form>
                  );
                }

                if (confirmDeleteId === ver.id) {
                  return (
                    <div
                      key={ver.id}
                      className="px-2 py-1.5 bg-[#fff1f2] flex items-center justify-between gap-1.5"
                    >
                      <span className="text-[11px] font-semibold text-[#9f1239] truncate">
                        Delete &ldquo;{ver.label}&rdquo;?
                      </span>
                      <div className="flex items-center gap-1 shrink-0">
                        <button
                          type="button"
                          onClick={() => handleConfirmDelete(ver.id)}
                          disabled={versionBusy}
                          className="rounded-[4px] bg-[#dc2626] px-1.5 py-0.5 text-[10px] font-bold text-white hover:bg-[#b91c1c] cursor-pointer"
                        >
                          Yes
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(null)}
                          disabled={versionBusy}
                          className="rounded-[4px] border border-[var(--rl-border)] bg-white px-1.5 py-0.5 text-[10px] font-semibold text-[var(--rl-text-strong)] cursor-pointer"
                        >
                          No
                        </button>
                      </div>
                    </div>
                  );
                }

                return (
                  <div
                    key={ver.id}
                    className={`flex items-center gap-1 px-2 py-1.5 transition-colors ${
                      isSelected
                        ? "bg-[#f4f4f6] shadow-[inset_3px_0_0_var(--rl-text-strong)]"
                        : "hover:bg-[var(--rl-bg)]"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => onSelectVersion(activeCase, ver.id)}
                      disabled={loading || versionBusy}
                      className="flex-1 min-w-0 text-left cursor-pointer disabled:opacity-60"
                    >
                      <div className="flex items-center gap-1 min-w-0">
                        <span
                          className={`text-[11.5px] truncate ${
                            isSelected
                              ? "font-bold text-[var(--rl-text-strong)]"
                              : "font-semibold text-[var(--rl-text-strong)]"
                          }`}
                        >
                          {ver.label}
                        </span>
                        {isSelected && isVersionModified && (
                          <span className="shrink-0 rounded bg-[#fff1f2] border border-[#fecdd3] px-1 py-0.5 text-[9px] font-bold text-[var(--rl-red)] leading-none">
                            Edited
                          </span>
                        )}
                      </div>
                      <div className="text-[10px] text-[var(--rl-text-muted)] truncate">
                        {ver.text || "(Empty — no note shown)"}
                      </div>
                    </button>

                    <div className="flex items-center gap-0.5 shrink-0">
                      <button
                        type="button"
                        onClick={() => {
                          setCreating(false);
                          setConfirmDeleteId(null);
                          setRenamingId(ver.id);
                          setRenameValue(ver.label);
                        }}
                        disabled={loading || versionBusy}
                        title={`Rename "${ver.label}"`}
                        className="p-1 rounded text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] hover:bg-white cursor-pointer"
                      >
                        <PencilSimple size={11} weight="bold" />
                      </button>
                      {caseVersions.length > 1 && (
                        <button
                          type="button"
                          onClick={() => {
                            setCreating(false);
                            setRenamingId(null);
                            setConfirmDeleteId(ver.id);
                          }}
                          disabled={loading || versionBusy}
                          title={`Delete "${ver.label}"`}
                          className="p-1 rounded text-[var(--rl-text-muted)] hover:text-[#dc2626] hover:bg-white cursor-pointer"
                        >
                          <Trash size={11} weight="bold" />
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Live Textarea Editor */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <label
                htmlFor={`betterment-note-input-${activeCase}`}
                className="text-[10.5px] font-bold text-[var(--rl-text-strong)]"
              >
                Live Message Text
              </label>
              <div className="flex items-center gap-1.5">
                {activeCase === "copay" && (
                  <button
                    type="button"
                    onClick={handleInsertRateToken}
                    className="rounded-[4px] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-1.5 py-0.5 text-[10px] font-bold text-[var(--rl-text-strong)] hover:border-[var(--rl-text-strong)] cursor-pointer"
                    title="Insert dynamic co-pay percentage placeholder"
                  >
                    + {"{rate}"}
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => onResetCaseToFactory(activeCase)}
                  className="inline-flex items-center gap-0.5 text-[10px] font-semibold text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer"
                  title="Reset this case text to factory default"
                >
                  <ArrowCounterClockwise size={10} weight="bold" />
                  <span>Default</span>
                </button>
              </div>
            </div>

            <textarea
              ref={textareaRef}
              id={`betterment-note-input-${activeCase}`}
              value={currentText}
              onChange={(e) =>
                onChangeNoteText(
                  activeCase,
                  e.target.value.slice(0, MAX_BETTERMENT_NOTE_TEXT_LENGTH)
                )
              }
              rows={3}
              maxLength={MAX_BETTERMENT_NOTE_TEXT_LENGTH}
              placeholder="Write wording without parentheses (auto-wrapped in (...)). Leave blank to hide."
              className="w-full resize-y rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2.5 py-1.5 text-[11.5px] leading-snug text-[var(--rl-text-strong)] placeholder:text-[var(--rl-text-muted)] focus:bg-white focus:outline-none focus:border-[var(--rl-text-strong)]"
            />

            <div className="flex items-center justify-between text-[10px] text-[var(--rl-text-muted)]">
              <span>Auto-wrapped in (...) · Blank hides note</span>
              <span className="tabular-nums font-semibold">
                {currentText.length}/{MAX_BETTERMENT_NOTE_TEXT_LENGTH}
              </span>
            </div>

            {previewSubtext && (
              <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2 py-1.5 text-[10.5px] text-[#52525B] leading-snug break-words">
                <span className="font-bold text-[var(--rl-text-strong)] mr-1">Preview:</span>
                <span>{previewSubtext}</span>
              </div>
            )}
          </div>

          {/* Update Selected Version or Save as New */}
          {selectedVersion && isVersionModified && (
            <div className="rounded-[var(--rl-radius-sm)] border border-[#fecdd3] bg-[#fff5f6] px-2 py-1.5 space-y-1.5">
              <p className="text-[10px] font-semibold text-[#9f1239] truncate">
                Text edited from &ldquo;{selectedVersion.label}&rdquo;
              </p>
              <div className="grid grid-cols-2 gap-1.5">
                <button
                  type="button"
                  onClick={() =>
                    onUpdateVersion(activeCase, selectedVersion.id, { text: currentText })
                  }
                  disabled={versionBusy || loading}
                  className="inline-flex items-center justify-center gap-1 rounded-[var(--rl-radius-sm)] bg-[var(--rl-text-strong)] px-2 py-1 text-[10px] font-bold text-white hover:bg-black disabled:opacity-50 cursor-pointer"
                >
                  <FloppyDisk size={10} weight="bold" />
                  <span>Update Version</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setNewLabel("");
                    setCreating(true);
                  }}
                  disabled={versionBusy || loading}
                  className="inline-flex items-center justify-center gap-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 py-1 text-[10px] font-bold text-[var(--rl-text-strong)] hover:border-[var(--rl-text-strong)] disabled:opacity-50 cursor-pointer"
                >
                  <Plus size={10} weight="bold" />
                  <span>Save as New</span>
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
