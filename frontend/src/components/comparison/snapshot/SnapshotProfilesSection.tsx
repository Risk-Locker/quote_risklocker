"use client";

import React, { useEffect, useState } from "react";
import {
  BookmarkSimple,
  Check,
  FloppyDisk,
  PencilSimple,
  Plus,
  Star,
  Trash,
  X,
} from "@phosphor-icons/react";
import type { DynamicAddonDefinition } from "../types";
import { ALL_SNAPSHOT_SECTION_KEYS, type SnapshotProfile } from "./types";

interface SnapshotProfilesSectionProps {
  profiles: SnapshotProfile[];
  selectedProfile: SnapshotProfile | null;
  defaultProfileId: string | null;
  isProfileModified: boolean;
  activeDynamicAddons: DynamicAddonDefinition[];
  loading: boolean;
  profileBusy: boolean;
  onSelectProfile: (profileId: string) => void;
  onCreateProfile: (name: string) => Promise<boolean>;
  onRenameProfile: (profileId: string, name: string) => Promise<boolean>;
  onUpdateProfileSettings: (profileId: string) => Promise<boolean>;
  onDeleteProfile: (profileId: string) => Promise<boolean>;
}

function countHiddenItems(
  profile: SnapshotProfile,
  activeDynamicAddons: DynamicAddonDefinition[]
): number {
  const hiddenSections = ALL_SNAPSHOT_SECTION_KEYS.filter(
    (key) => !profile.visibility[key]
  ).length;
  const hiddenAddons = activeDynamicAddons.filter((addon) =>
    Boolean(profile.hidden_addons[addon.key])
  ).length;
  return hiddenSections + hiddenAddons;
}

export function SnapshotProfilesSection({
  profiles,
  selectedProfile,
  defaultProfileId,
  isProfileModified,
  activeDynamicAddons,
  loading,
  profileBusy,
  onSelectProfile,
  onCreateProfile,
  onRenameProfile,
  onUpdateProfileSettings,
  onDeleteProfile,
}: SnapshotProfilesSectionProps) {
  const [creating, setCreating] = useState(false);
  const [newName, setNewName] = useState("");
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  useEffect(() => {
    if (renamingId && !profiles.some((p) => p.id === renamingId)) {
      setRenamingId(null);
      setRenameValue("");
    }
    if (confirmDeleteId && !profiles.some((p) => p.id === confirmDeleteId)) {
      setConfirmDeleteId(null);
    }
  }, [profiles, renamingId, confirmDeleteId]);

  const handleStartCreate = () => {
    setRenamingId(null);
    setConfirmDeleteId(null);
    setNewName("");
    setCreating(true);
  };

  const handleSubmitCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim() || profileBusy) return;
    const ok = await onCreateProfile(newName);
    if (ok) {
      setCreating(false);
      setNewName("");
    }
  };

  const handleStartRename = (profile: SnapshotProfile) => {
    setCreating(false);
    setConfirmDeleteId(null);
    setRenamingId(profile.id);
    setRenameValue(profile.name);
  };

  const handleSubmitRename = async (e: React.FormEvent, profileId: string) => {
    e.preventDefault();
    if (!renameValue.trim() || profileBusy) return;
    const ok = await onRenameProfile(profileId, renameValue);
    if (ok) {
      setRenamingId(null);
      setRenameValue("");
    }
  };

  const handleConfirmDelete = async (profileId: string) => {
    if (profileBusy) return;
    const ok = await onDeleteProfile(profileId);
    if (ok) {
      setConfirmDeleteId(null);
    }
  };

  return (
    <section className="space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] flex items-center gap-1.5">
          <BookmarkSimple size={13} weight="bold" />
          Team Profiles
          {profiles.length > 0 && (
            <span className="text-[10.5px] font-semibold tabular-nums text-[var(--rl-text-muted)]">
              ({profiles.length})
            </span>
          )}
        </span>
        <button
          type="button"
          onClick={creating ? () => setCreating(false) : handleStartCreate}
          disabled={loading || profileBusy}
          className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 py-0.5 text-[11px] font-bold text-[var(--rl-text-strong)] hover:border-[var(--rl-text-strong)] disabled:opacity-50 cursor-pointer transition-colors"
        >
          {creating ? <X size={11} weight="bold" /> : <Plus size={11} weight="bold" />}
          <span>{creating ? "Cancel" : "New"}</span>
        </button>
      </div>

      {/* Inline Create Profile Form */}
      {creating && (
        <form
          onSubmit={handleSubmitCreate}
          className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-text-strong)] bg-white p-2.5 space-y-2"
        >
          <input
            type="text"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                setCreating(false);
              }
            }}
            placeholder="e.g. No LLP/LLOP, Minimal..."
            maxLength={60}
            autoFocus
            disabled={profileBusy}
            className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2 py-1.5 text-[12px] font-medium text-[var(--rl-text-strong)] placeholder:text-[var(--rl-text-muted)] focus:outline-none focus:border-[var(--rl-text-strong)]"
          />
          <p className="text-[10.5px] text-[var(--rl-text-muted)] leading-snug">
            Saves current show/hide toggles for everyone on the team.
          </p>
          <div className="flex items-center justify-end gap-1.5">
            <button
              type="button"
              onClick={() => setCreating(false)}
              disabled={profileBusy}
              className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2.5 py-1 text-[11px] font-semibold text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={!newName.trim() || profileBusy}
              className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] bg-[var(--rl-text-strong)] px-2.5 py-1 text-[11px] font-bold text-white hover:bg-black disabled:opacity-45 cursor-pointer"
            >
              <Check size={11} weight="bold" />
              <span>Save Profile</span>
            </button>
          </div>
        </form>
      )}

      {/* Profile List */}
      {profiles.length === 0 ? (
        !creating && (
          <div className="rounded-[var(--rl-radius-sm)] border border-dashed border-[var(--rl-border)] bg-[var(--rl-bg)] px-3 py-2.5 text-[11px] text-[var(--rl-text-muted)] leading-snug">
            No saved profiles for this template yet. Toggle sections below and click{" "}
            <button
              type="button"
              onClick={handleStartCreate}
              disabled={loading || profileBusy}
              className="font-bold text-[var(--rl-text-strong)] underline cursor-pointer"
            >
              + New
            </button>{" "}
            to save a 1-click preset for the team.
          </div>
        )
      ) : (
        <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white divide-y divide-[#f1f1f4] max-h-[192px] overflow-y-auto">
          {profiles.map((profile) => {
            const isSelected = selectedProfile?.id === profile.id;
            const isDefault = defaultProfileId === profile.id;
            const hiddenCount = countHiddenItems(profile, activeDynamicAddons);
            const authorName = profile.updated_by_name || profile.created_by_name;

            if (renamingId === profile.id) {
              return (
                <form
                  key={profile.id}
                  onSubmit={(e) => handleSubmitRename(e, profile.id)}
                  className="p-2 bg-[var(--rl-bg)] flex items-center gap-1.5"
                >
                  <input
                    type="text"
                    value={renameValue}
                    onChange={(e) => setRenameValue(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Escape") {
                        setRenamingId(null);
                      }
                    }}
                    maxLength={60}
                    autoFocus
                    disabled={profileBusy}
                    className="flex-1 min-w-0 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 py-1 text-[12px] font-medium text-[var(--rl-text-strong)] focus:outline-none focus:border-[var(--rl-text-strong)]"
                  />
                  <button
                    type="submit"
                    disabled={!renameValue.trim() || profileBusy}
                    title="Save Name"
                    className="p-1.5 rounded-[var(--rl-radius-sm)] bg-[var(--rl-text-strong)] text-white hover:bg-black disabled:opacity-45 cursor-pointer"
                  >
                    <Check size={12} weight="bold" />
                  </button>
                  <button
                    type="button"
                    onClick={() => setRenamingId(null)}
                    disabled={profileBusy}
                    title="Cancel Rename"
                    className="p-1.5 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer"
                  >
                    <X size={12} weight="bold" />
                  </button>
                </form>
              );
            }

            if (confirmDeleteId === profile.id) {
              return (
                <div
                  key={profile.id}
                  className="px-2.5 py-2 bg-[#fff1f2] flex items-center justify-between gap-2"
                >
                  <span className="text-[11.5px] font-semibold text-[#9f1239] truncate">
                    Delete &ldquo;{profile.name}&rdquo;?
                  </span>
                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      type="button"
                      onClick={() => handleConfirmDelete(profile.id)}
                      disabled={profileBusy}
                      className="rounded-[var(--rl-radius-sm)] bg-[#dc2626] px-2 py-0.5 text-[11px] font-bold text-white hover:bg-[#b91c1c] disabled:opacity-50 cursor-pointer"
                    >
                      Yes
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmDeleteId(null)}
                      disabled={profileBusy}
                      className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 py-0.5 text-[11px] font-semibold text-[var(--rl-text-strong)] cursor-pointer"
                    >
                      No
                    </button>
                  </div>
                </div>
              );
            }

            return (
              <div
                key={profile.id}
                className={`flex items-center gap-1.5 px-2.5 py-2 transition-colors ${
                  isSelected
                    ? "bg-[#f4f4f6] shadow-[inset_3px_0_0_var(--rl-text-strong)]"
                    : "hover:bg-[var(--rl-bg)]"
                }`}
              >
                <button
                  type="button"
                  onClick={() => onSelectProfile(profile.id)}
                  disabled={loading || profileBusy}
                  className="flex-1 min-w-0 text-left cursor-pointer disabled:opacity-60"
                >
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span
                      className={`text-[12px] truncate ${
                        isSelected
                          ? "font-bold text-[var(--rl-text-strong)]"
                          : "font-semibold text-[var(--rl-text-strong)]"
                      }`}
                    >
                      {profile.name}
                    </span>
                    {isDefault && (
                      <span
                        title="Current Global Team Default"
                        className="inline-flex items-center gap-0.5 shrink-0 rounded bg-[#111827] px-1.5 py-0.5 text-[9.5px] font-bold text-white leading-none"
                      >
                        <Star size={9} weight="fill" />
                        Default
                      </span>
                    )}
                    {isSelected && isProfileModified && (
                      <span className="shrink-0 rounded bg-[#fff1f2] border border-[#fecdd3] px-1.5 py-0.5 text-[9.5px] font-bold text-[var(--rl-red)] leading-none">
                        Modified
                      </span>
                    )}
                  </div>
                  <div className="text-[10.5px] text-[var(--rl-text-muted)] truncate mt-0.5">
                    {hiddenCount === 0 ? "All shown" : `${hiddenCount} hidden`}
                    {authorName ? ` · by ${authorName}` : ""}
                  </div>
                </button>

                <div className="flex items-center gap-0.5 shrink-0">
                  <button
                    type="button"
                    onClick={() => handleStartRename(profile)}
                    disabled={loading || profileBusy}
                    title={`Rename "${profile.name}"`}
                    aria-label={`Rename ${profile.name}`}
                    className="p-1 rounded text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] hover:bg-white cursor-pointer disabled:opacity-45"
                  >
                    <PencilSimple size={12} weight="bold" />
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setCreating(false);
                      setRenamingId(null);
                      setConfirmDeleteId(profile.id);
                    }}
                    disabled={loading || profileBusy}
                    title={`Delete "${profile.name}"`}
                    aria-label={`Delete ${profile.name}`}
                    className="p-1 rounded text-[var(--rl-text-muted)] hover:text-[#dc2626] hover:bg-white cursor-pointer disabled:opacity-45"
                  >
                    <Trash size={12} weight="bold" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Quick Update / Save-as-New Bar when an active profile is modified */}
      {selectedProfile && isProfileModified && (
        <div className="rounded-[var(--rl-radius-sm)] border border-[#fecdd3] bg-[#fff5f6] px-2.5 py-2 space-y-1.5">
          <p className="text-[10.5px] font-semibold text-[#9f1239] truncate">
            Toggles changed from &ldquo;{selectedProfile.name}&rdquo;
          </p>
          <div className="grid grid-cols-2 gap-1.5">
            <button
              type="button"
              onClick={() => onUpdateProfileSettings(selectedProfile.id)}
              disabled={profileBusy || loading}
              className="inline-flex items-center justify-center gap-1 rounded-[var(--rl-radius-sm)] bg-[var(--rl-text-strong)] px-2 py-1 text-[10.5px] font-bold text-white hover:bg-black disabled:opacity-50 cursor-pointer"
            >
              <FloppyDisk size={11} weight="bold" />
              <span>Update Profile</span>
            </button>
            <button
              type="button"
              onClick={handleStartCreate}
              disabled={profileBusy || loading}
              className="inline-flex items-center justify-center gap-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 py-1 text-[10.5px] font-bold text-[var(--rl-text-strong)] hover:border-[var(--rl-text-strong)] disabled:opacity-50 cursor-pointer"
            >
              <Plus size={11} weight="bold" />
              <span>Save as New</span>
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
