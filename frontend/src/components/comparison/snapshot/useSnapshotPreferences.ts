"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { useToast } from "@/components/ui/toast";
import type { DynamicAddonDefinition } from "../types";
import {
  ALL_SNAPSHOT_SECTION_KEYS,
  DEFAULT_SNAPSHOT_VISIBILITY,
  SNAPSHOT_TEMPLATES,
  arePreferencesEqual,
  mergeVisibilityWithDefaults,
  normalizeHiddenAddons,
  normalizeTemplateId,
  type SnapshotDefaultMeta,
  type SnapshotPreferencesResponse,
  type SnapshotPreferencesState,
  type SnapshotSectionKey,
  type SnapshotTemplateId,
  type SnapshotTemplateMeta,
} from "./types";

const FACTORY_STATE: SnapshotPreferencesState = {
  template_id: "executive_v1",
  visibility: { ...DEFAULT_SNAPSHOT_VISIBILITY },
  hidden_addons: {},
};

const EMPTY_META: SnapshotDefaultMeta = {
  isCustomized: false,
  updatedByName: null,
  updatedByEmail: null,
  updatedAt: null,
};

export function useSnapshotPreferences(
  isOpen: boolean,
  activeDynamicAddons: DynamicAddonDefinition[] = []
) {
  const { toast } = useToast();
  const [current, setCurrent] = useState<SnapshotPreferencesState>(FACTORY_STATE);
  const [savedDefault, setSavedDefault] = useState<SnapshotPreferencesState>(FACTORY_STATE);
  const [defaultMeta, setDefaultMeta] = useState<SnapshotDefaultMeta>(EMPTY_META);
  const [templates, setTemplates] = useState<SnapshotTemplateMeta[]>(SNAPSHOT_TEMPLATES);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);

  const applyServerResponse = useCallback((res: SnapshotPreferencesResponse) => {
    const normalizedState: SnapshotPreferencesState = {
      template_id: normalizeTemplateId(res.template_id),
      visibility: mergeVisibilityWithDefaults(res.visibility),
      hidden_addons: normalizeHiddenAddons(res.hidden_addons),
    };
    setSavedDefault(normalizedState);
    setCurrent(normalizedState);
    setDefaultMeta({
      isCustomized: Boolean(res.is_customized),
      updatedByName: res.updated_by_name ?? null,
      updatedByEmail: res.updated_by_email ?? null,
      updatedAt: res.updated_at ?? null,
    });
    if (Array.isArray(res.templates) && res.templates.length > 0) {
      setTemplates(res.templates);
    }
  }, []);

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

  const setTemplateId = useCallback((templateId: SnapshotTemplateId) => {
    setCurrent((prev) => ({
      ...prev,
      template_id: normalizeTemplateId(templateId),
    }));
  }, []);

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
    });
  }, [savedDefault]);

  const showAllSections = useCallback(() => {
    setCurrent((prev) => ({
      template_id: prev.template_id,
      visibility: { ...DEFAULT_SNAPSHOT_VISIBILITY },
      hidden_addons: {},
    }));
  }, []);

  const saveAsDefault = useCallback(async () => {
    try {
      setSaving(true);
      const res = await api<SnapshotPreferencesResponse>("/comparison/snapshot-preferences", {
        method: "PUT",
        body: JSON.stringify({
          template_id: current.template_id,
          visibility: current.visibility,
          hidden_addons: normalizeHiddenAddons(current.hidden_addons),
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
  }, [current, applyServerResponse, toast]);

  const activeAddonKeys = useMemo(
    () => activeDynamicAddons.map((a) => a.key),
    [activeDynamicAddons]
  );

  const hasUnsavedDefaultChanges = useMemo(
    () => !arePreferencesEqual(current, savedDefault, activeAddonKeys),
    [current, savedDefault, activeAddonKeys]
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
    loading,
    saving,
    hasUnsavedDefaultChanges,
    hiddenCount,
    setTemplateId,
    toggleSection,
    toggleAddon,
    setGroupVisibility,
    resetToSavedDefault,
    showAllSections,
    saveAsDefault,
  };
}
