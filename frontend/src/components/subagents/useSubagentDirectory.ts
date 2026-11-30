"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { SubagentItem } from "./types";

export function useSubagentDirectory(autoLoad: boolean = true) {
  const [subagents, setSubagents] = useState<SubagentItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const reloadSubagents = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api<SubagentItem[]>("/subagents");
      setSubagents(Array.isArray(res) ? res : []);
      setError(null);
      return Array.isArray(res) ? res : [];
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to load subagents";
      setError(msg);
      return [];
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (autoLoad) {
      void reloadSubagents();
    }
  }, [autoLoad, reloadSubagents]);

  return {
    subagents,
    setSubagents,
    loading,
    error,
    reloadSubagents,
  };
}
