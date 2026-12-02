"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { useToast } from "@/components/ui/toast";
import type { DynamicAddonDefinition } from "../types";
import {
  ALL_SNAPSHOT_SECTION_KEYS,
  DEFAULT_BETTERMENT_NOTES,
  DEFAULT_BETTERMENT_NOTE_VERSIONS,
  DEFAULT_SNAPSHOT_VISIBILITY,
  SNAPSHOT_TEMPLATES,
  arePreferencesEqual,
  mergeVisibilityWithDefaults,
  normalizeBettermentNotes,
  normalizeBettermentVersionsMap,
  normalizeHiddenAddons,
  normalizeNoteWhitespace,
  normalizeSnapshotProfile,
  normalizeTemplateId,
  type BettermentNoteCase,
  type BettermentNoteVersionsMap,
  type BettermentNotesConfig,
  type SnapshotDefaultMeta,
  type SnapshotPreferencesResponse,
  type SnapshotPreferencesState,
  type SnapshotProfile,
  type SnapshotSectionKey,
  type SnapshotTemplateId,
  type SnapshotTemplateMeta,
} from "./types";

const FACTORY_STATE: SnapshotPreferencesState = {
  template_id: "executive_v1",
  visibility: { ...DEFAULT_SNAPSHOT_VISIBILITY },
  hidden_addons: {},
  betterment_notes: normalizeBettermentNotes(null),
};

function cloneBettermentNotes(notes: BettermentNotesConfig): BettermentNotesConfig {
  return {
    waived: notes.waived,
    copay: notes.copay,
    not_covered: notes.not_covered,
    selected_version_ids: { ...notes.selected_version_ids },
  };
}

const EMPTY_META: SnapshotDefaultMeta = {
  isCustomized: false,
  updatedByName: null,
  updatedByEmail: null,
  updatedAt: null,
};

interface ApplyResponseOptions {
  preserveCurrent?: boolean;
  nextSelectedProfileId?: string | null;
}

export function useSnapshotPreferences(
  isOpen: boolean,
  activeDynamicAddons: DynamicAddonDefinition[] = []
) {
  const { toast } = useToast();
  const [current, setCurrent] = useState<SnapshotPreferencesState>(FACTORY_STATE);
  const [savedDefault, setSavedDefault] = useState<SnapshotPreferencesState>(FACTORY_STATE);
  const [defaultMeta, setDefaultMeta] = useState<SnapshotDefaultMeta>(EMPTY_META);
  const [templates, setTemplates] = useState<SnapshotTemplateMeta[]>(SNAPSHOT_TEMPLATES);
  const [profiles, setProfiles] = useState<SnapshotProfile[]>([]);
  const [bettermentVersions, setBettermentVersions] = useState<BettermentNoteVersionsMap>(
    () => normalizeBettermentVersionsMap(DEFAULT_BETTERMENT_NOTE_VERSIONS)
  );
  const [defaultProfileId, setDefaultProfileId] = useState<string | null>(null);
  const [selectedProfileId, setSelectedProfileId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [profileBusy, setProfileBusy] = useState(false);
  const [versionBusy, setVersionBusy] = useState(false);

  const applyServerResponse = useCallback(
    (res: SnapshotPreferencesResponse, opts?: ApplyResponseOptions) => {
      const normalizedState: SnapshotPreferencesState = {
        template_id: normalizeTemplateId(res.template_id),
        visibility: mergeVisibilityWithDefaults(res.visibility),
        hidden_addons: normalizeHiddenAddons(res.hidden_addons),
        betterment_notes: normalizeBettermentNotes(res.betterment_notes),
      };
      const nextProfiles = Array.isArray(res.profiles)
        ? res.profiles.map(normalizeSnapshotProfile)
        : [];
      const nextDefaultProfileId = res.active_profile_id ?? null;

      setSavedDefault(normalizedState);
      setProfiles(nextProfiles);
      if (res.betterment_note_versions) {
        setBettermentVersions(normalizeBettermentVersionsMap(res.betterment_note_versions));
      }
      setDefaultProfileId(nextDefaultProfileId);
      setDefaultMeta({
        isCustomized: Boolean(res.is_customized),
        updatedByName: res.updated_by_name ?? null,
        updatedByEmail: res.updated_by_email ?? null,
        updatedAt: res.updated_at ?? null,
      });
      if (Array.isArray(res.templates) && res.templates.length > 0) {
        setTemplates(res.templates);
      }

      if (!opts?.preserveCurrent) {
        setCurrent(normalizedState);
        setSelectedProfileId(
          opts?.nextSelectedProfileId !== undefined
            ? opts.nextSelectedProfileId
            : nextDefaultProfileId
        );
      } else if (opts?.nextSelectedProfileId !== undefined) {
        setSelectedProfileId(opts.nextSelectedProfileId);
      } else {
        setSelectedProfileId((prev) =>
          prev && nextProfiles.some((p) => p.id === prev) ? prev : null
        );
      }
    },
    []
  );

  useEffect(() => {
    if (!isOpen) return;
    const controller = new AbortController();
    let active = true;

    setLoading(true);
    api<SnapshotPreferencesResponse>("/comparison/snapshot-preferences", {
      signal: controller.signal,
    })
      .then((res) => {
        if (!active) return;
        applyServerResponse(res);
      })
      .catch((err: unknown) => {
        if (!active || (err instanceof Error && err.name === "AbortError")) return;
        const msg = err instanceof Error ? err.message : String(err);
        toast(`Could not load team snapshot defaults: ${msg}`, "error");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [isOpen, applyServerResponse, toast]);

  const templateProfiles = useMemo(
    () => profiles.filter((profile) => profile.template_id === current.template_id),
    [profiles, current.template_id]
  );

  const selectedProfile = useMemo(
    () => templateProfiles.find((profile) => profile.id === selectedProfileId) ?? null,
    [templateProfiles, selectedProfileId]
  );

  const setTemplateId = useCallback(
    (templateId: SnapshotTemplateId) => {
      const normalizedTemplate = normalizeTemplateId(templateId);
      setCurrent((prev) => ({
        ...prev,
        template_id: normalizedTemplate,
      }));
      setSelectedProfileId((prevSelected) => {
        if (!prevSelected) return null;
        const stillMatches = profiles.some(
          (p) => p.id === prevSelected && p.template_id === normalizedTemplate
        );
        return stillMatches ? prevSelected : null;
      });
    },
    [profiles]
  );

  const selectProfile = useCallback(
    (profileId: string) => {
      const target = templateProfiles.find((p) => p.id === profileId);
      if (!target) return;
      setCurrent({
        template_id: target.template_id,
        visibility: { ...target.visibility },
        hidden_addons: { ...target.hidden_addons },
        betterment_notes: cloneBettermentNotes(target.betterment_notes),
      });
      setSelectedProfileId(target.id);
    },
    [templateProfiles]
  );

  const toggleSection = useCallback((key: SnapshotSectionKey) => {
    setCurrent((prev) => ({
      ...prev,
      visibility: {
        ...prev.visibility,
        [key]: !prev.visibility[key],
      },
    }));
  }, []);

  const toggleAddon = useCallback((addonKey: string) => {
    const cleaned = addonKey.trim();
    if (!cleaned) return;
    setCurrent((prev) => {
      const nextHidden = { ...prev.hidden_addons };
      if (nextHidden[cleaned]) {
        delete nextHidden[cleaned];
      } else {
        nextHidden[cleaned] = true;
      }
      return {
        ...prev,
        hidden_addons: nextHidden,
      };
    });
  }, []);

  const setGroupVisibility = useCallback(
    (keys: SnapshotSectionKey[], visible: boolean, addonKeys: string[] = []) => {
      setCurrent((prev) => {
        const nextVisibility = { ...prev.visibility };
        for (const key of keys) {
          nextVisibility[key] = visible;
        }
        const nextHiddenAddons = { ...prev.hidden_addons };
        for (const addonKey of addonKeys) {
          if (visible) {
            delete nextHiddenAddons[addonKey];
          } else {
            nextHiddenAddons[addonKey] = true;
          }
        }
        return {
          ...prev,
          visibility: nextVisibility,
          hidden_addons: nextHiddenAddons,
        };
      });
    },
    []
  );

  const resetToSavedDefault = useCallback(() => {
    setCurrent({
      template_id: savedDefault.template_id,
      visibility: { ...savedDefault.visibility },
      hidden_addons: { ...savedDefault.hidden_addons },
      betterment_notes: cloneBettermentNotes(savedDefault.betterment_notes),
    });
    setSelectedProfileId(defaultProfileId);
  }, [savedDefault, defaultProfileId]);

  const showAllSections = useCallback(() => {
    setCurrent((prev) => ({
      template_id: prev.template_id,
      visibility: { ...DEFAULT_SNAPSHOT_VISIBILITY },
      hidden_addons: {},
      betterment_notes: cloneBettermentNotes(prev.betterment_notes),
    }));
    setSelectedProfileId(null);
  }, []);

  const setBettermentNoteText = useCallback((caseKey: BettermentNoteCase, text: string) => {
    setCurrent((prev) => ({
      ...prev,
      betterment_notes: {
        ...prev.betterment_notes,
        selected_version_ids: { ...prev.betterment_notes.selected_version_ids },
        [caseKey]: text,
      },
    }));
  }, []);

  const selectBettermentVersion = useCallback(
    (caseKey: BettermentNoteCase, versionId: string) => {
      const found = bettermentVersions[caseKey]?.find((v) => v.id === versionId);
      if (!found) return;
      setCurrent((prev) => ({
        ...prev,
        betterment_notes: {
          ...prev.betterment_notes,
          [caseKey]: found.text,
          selected_version_ids: {
            ...prev.betterment_notes.selected_version_ids,
            [caseKey]: found.id,
          },
        },
      }));
    },
    [bettermentVersions]
  );

  const resetBettermentCaseToFactory = useCallback((caseKey: BettermentNoteCase) => {
    setCurrent((prev) => ({
      ...prev,
      betterment_notes: {
        ...prev.betterment_notes,
        [caseKey]: DEFAULT_BETTERMENT_NOTES[caseKey],
        selected_version_ids: {
          ...prev.betterment_notes.selected_version_ids,
          [caseKey]: DEFAULT_BETTERMENT_NOTES.selected_version_ids[caseKey],
        },
      },
    }));
  }, []);

  const activeAddonKeys = useMemo(
    () => activeDynamicAddons.map((a) => a.key),
    [activeDynamicAddons]
  );

  const isProfileModified = useMemo(() => {
    if (!selectedProfile) return false;
    return !arePreferencesEqual(current, selectedProfile, activeAddonKeys);
  }, [selectedProfile, current, activeAddonKeys]);

  const effectiveSelectedProfileId =
    selectedProfile && !isProfileModified ? selectedProfile.id : null;

  const saveAsDefault = useCallback(async () => {
    try {
      setSaving(true);
      const res = await api<SnapshotPreferencesResponse>("/comparison/snapshot-preferences", {
        method: "PUT",
        body: JSON.stringify({
          template_id: current.template_id,
          visibility: current.visibility,
          hidden_addons: normalizeHiddenAddons(current.hidden_addons),
          betterment_notes: normalizeBettermentNotes(current.betterment_notes),
          active_profile_id: effectiveSelectedProfileId,
        }),
      });
      applyServerResponse(res);
      toast("Snapshot settings saved as the global team default.", "success");
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      toast(`Failed to save team snapshot default: ${msg}`, "error");
    } finally {
      setSaving(false);
    }
  }, [current, effectiveSelectedProfileId, applyServerResponse, toast]);

  const createProfile = useCallback(
    async (name: string): Promise<boolean> => {
      const trimmed = name.trim();
      if (!trimmed) {
        toast("Please enter a profile name.", "error");
        return false;
      }
      try {
        setProfileBusy(true);
        const res = await api<SnapshotPreferencesResponse>("/comparison/snapshot-profiles", {
          method: "POST",
          body: JSON.stringify({
            template_id: current.template_id,
            name: trimmed,
            visibility: current.visibility,
            hidden_addons: normalizeHiddenAddons(current.hidden_addons),
            betterment_notes: normalizeBettermentNotes(current.betterment_notes),
          }),
        });
        applyServerResponse(res, {
          preserveCurrent: true,
          nextSelectedProfileId: res.profile?.id ?? null,
        });
        toast(`Saved team profile "${res.profile?.name ?? trimmed}".`, "success");
        return true;
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : String(err);
        toast(`Failed to create profile: ${msg}`, "error");
        return false;
      } finally {
        setProfileBusy(false);
      }
    },
    [current, applyServerResponse, toast]
  );

  const updateProfile = useCallback(
    async (
      profileId: string,
      updates: { name?: string; useCurrentSettings?: boolean }
    ): Promise<boolean> => {
      const body: Record<string, unknown> = {};
      if (updates.name !== undefined) {
        const trimmed = updates.name.trim();
        if (!trimmed) {
          toast("Profile name cannot be empty.", "error");
          return false;
        }
        body.name = trimmed;
      }
      if (updates.useCurrentSettings) {
        body.visibility = current.visibility;
        body.hidden_addons = normalizeHiddenAddons(current.hidden_addons);
        body.betterment_notes = normalizeBettermentNotes(current.betterment_notes);
      }

      try {
        setProfileBusy(true);
        const res = await api<SnapshotPreferencesResponse>(
          `/comparison/snapshot-profiles/${encodeURIComponent(profileId)}`,
          {
            method: "PUT",
            body: JSON.stringify(body),
          }
        );
        applyServerResponse(res, { preserveCurrent: true });
        toast(
          `Updated profile "${res.profile?.name ?? "Snapshot Profile"}".`,
          "success"
        );
        return true;
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : String(err);
        toast(`Failed to update profile: ${msg}`, "error");
        return false;
      } finally {
        setProfileBusy(false);
      }
    },
    [current, applyServerResponse, toast]
  );

  const deleteProfile = useCallback(
    async (profileId: string): Promise<boolean> => {
      try {
        setProfileBusy(true);
        const res = await api<SnapshotPreferencesResponse>(
          `/comparison/snapshot-profiles/${encodeURIComponent(profileId)}`,
          {
            method: "DELETE",
          }
        );
        applyServerResponse(res, {
          preserveCurrent: true,
          nextSelectedProfileId:
            selectedProfileId === profileId ? null : selectedProfileId,
        });
        toast("Team profile deleted.", "success");
        return true;
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : String(err);
        toast(`Failed to delete profile: ${msg}`, "error");
        return false;
      } finally {
        setProfileBusy(false);
      }
    },
    [selectedProfileId, applyServerResponse, toast]
  );

  const createBettermentVersion = useCallback(
    async (caseKey: BettermentNoteCase, label: string, text: string): Promise<boolean> => {
      const trimmedLabel = label.trim();
      if (!trimmedLabel) {
        toast("Please enter a version name.", "error");
        return false;
      }
      const cleanedText = normalizeNoteWhitespace(text);
      try {
        setVersionBusy(true);
        const res = await api<SnapshotPreferencesResponse>(
          "/comparison/snapshot-betterment-versions",
          {
            method: "POST",
            body: JSON.stringify({
              case_key: caseKey,
              label: trimmedLabel,
              text: cleanedText,
            }),
          }
        );
        applyServerResponse(res, { preserveCurrent: true });
        if (res.version) {
          setCurrent((prev) => ({
            ...prev,
            betterment_notes: {
              ...prev.betterment_notes,
              [caseKey]: res.version!.text,
              selected_version_ids: {
                ...prev.betterment_notes.selected_version_ids,
                [caseKey]: res.version!.id,
              },
            },
          }));
        }
        toast(`Saved wording version "${res.version?.label ?? trimmedLabel}".`, "success");
        return true;
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : String(err);
        toast(`Failed to save wording version: ${msg}`, "error");
        return false;
      } finally {
        setVersionBusy(false);
      }
    },
    [applyServerResponse, toast]
  );

  const updateBettermentVersion = useCallback(
    async (
      caseKey: BettermentNoteCase,
      versionId: string,
      updates: { label?: string; text?: string }
    ): Promise<boolean> => {
      const body: Record<string, string> = {};
      if (updates.label !== undefined) {
        const trimmedLabel = updates.label.trim();
        if (!trimmedLabel) {
          toast("Version name cannot be empty.", "error");
          return false;
        }
        body.label = trimmedLabel;
      }
      if (updates.text !== undefined) {
        body.text = normalizeNoteWhitespace(updates.text);
      }
      try {
        setVersionBusy(true);
        const res = await api<SnapshotPreferencesResponse>(
          `/comparison/snapshot-betterment-versions/${encodeURIComponent(caseKey)}/${encodeURIComponent(versionId)}`,
          {
            method: "PUT",
            body: JSON.stringify(body),
          }
        );
        applyServerResponse(res, { preserveCurrent: true });
        if (res.version) {
          setCurrent((prev) => {
            if (prev.betterment_notes.selected_version_ids[caseKey] !== versionId) {
              return prev;
            }
            return {
              ...prev,
              betterment_notes: {
                ...prev.betterment_notes,
                [caseKey]: res.version!.text,
              },
            };
          });
        }
        toast(`Updated wording version "${res.version?.label ?? "Version"}".`, "success");
        return true;
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : String(err);
        toast(`Failed to update wording version: ${msg}`, "error");
        return false;
      } finally {
        setVersionBusy(false);
      }
    },
    [applyServerResponse, toast]
  );

  const deleteBettermentVersion = useCallback(
    async (caseKey: BettermentNoteCase, versionId: string): Promise<boolean> => {
      try {
        setVersionBusy(true);
        const res = await api<SnapshotPreferencesResponse>(
          `/comparison/snapshot-betterment-versions/${encodeURIComponent(caseKey)}/${encodeURIComponent(versionId)}`,
          {
            method: "DELETE",
          }
        );
        applyServerResponse(res, { preserveCurrent: true });
        setCurrent((prev) => {
          if (prev.betterment_notes.selected_version_ids[caseKey] !== versionId) {
            return prev;
          }
          return {
            ...prev,
            betterment_notes: {
              ...prev.betterment_notes,
              selected_version_ids: {
                ...prev.betterment_notes.selected_version_ids,
                [caseKey]: null,
              },
            },
          };
        });
        toast("Wording version deleted.", "success");
        return true;
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : String(err);
        toast(`Failed to delete wording version: ${msg}`, "error");
        return false;
      } finally {
        setVersionBusy(false);
      }
    },
    [applyServerResponse, toast]
  );

  const hasUnsavedDefaultChanges = useMemo(
    () =>
      !arePreferencesEqual(current, savedDefault, activeAddonKeys) ||
      effectiveSelectedProfileId !== defaultProfileId,
    [current, savedDefault, activeAddonKeys, effectiveSelectedProfileId, defaultProfileId]
  );

  const hiddenCount = useMemo(() => {
    const hiddenSections = ALL_SNAPSHOT_SECTION_KEYS.filter(
      (key) => !current.visibility[key]
    ).length;
    const hiddenAddonsCount = activeAddonKeys.filter(
      (addonKey) => Boolean(current.hidden_addons[addonKey])
    ).length;
    return hiddenSections + hiddenAddonsCount;
  }, [current, activeAddonKeys]);

  return {
    current,
    savedDefault,
    defaultMeta,
    templates,
    profiles: templateProfiles,
    bettermentVersions,
    defaultProfileId,
    selectedProfileId,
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
  };
}
