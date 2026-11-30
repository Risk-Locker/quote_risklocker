"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useRealtimeSync } from "@/hooks/useRealtimeSync";

export interface WorkflowPolicyResponse {
  require_subagent_before_workspace: boolean;
  updated_at?: string | null;
  can_edit?: boolean;
}

interface WorkflowPolicySnapshot {
  requireSubagentBeforeWorkspace: boolean;
  loaded: boolean;
  canEdit: boolean;
  updatedAt: string | null;
}

let cachedSnapshot: WorkflowPolicySnapshot = {
  requireSubagentBeforeWorkspace: false,
  loaded: false,
  canEdit: false,
  updatedAt: null,
};

const listeners = new Set<(snap: WorkflowPolicySnapshot) => void>();
let inflightFetch: Promise<WorkflowPolicySnapshot> | null = null;

function notifyAll(next: WorkflowPolicySnapshot) {
  cachedSnapshot = next;
  listeners.forEach((listener) => listener(next));
}

export function setSharedWorkflowPolicy(enabled: boolean, updatedAt?: string | null) {
  notifyAll({
    ...cachedSnapshot,
    requireSubagentBeforeWorkspace: Boolean(enabled),
    loaded: true,
    updatedAt: updatedAt !== undefined ? updatedAt : cachedSnapshot.updatedAt,
  });
}

export async function refreshWorkflowPolicy(force = false): Promise<WorkflowPolicySnapshot> {
  if (!force && cachedSnapshot.loaded) {
    return cachedSnapshot;
  }
  if (!force && inflightFetch) {
    return inflightFetch;
  }
  const run = api<WorkflowPolicyResponse>("/settings/workflow-policy")
    .then((res) => {
      const next: WorkflowPolicySnapshot = {
        requireSubagentBeforeWorkspace: Boolean(res?.require_subagent_before_workspace),
        loaded: true,
        canEdit: Boolean(res?.can_edit),
        updatedAt: res?.updated_at ?? null,
      };
      notifyAll(next);
      return next;
    })
    .catch(() => {
      // Fail-open so transient fetch errors never lock operators out of Quotation Workspace.
      return cachedSnapshot;
    })
    .finally(() => {
      if (inflightFetch === run) {
        inflightFetch = null;
      }
    });

  inflightFetch = run;
  return run;
}

export function useSubagentWorkspaceGate() {
  const [snap, setSnap] = useState<WorkflowPolicySnapshot>(() => cachedSnapshot);

  useEffect(() => {
    listeners.add(setSnap);
    setSnap(cachedSnapshot);
    if (!cachedSnapshot.loaded) {
      void refreshWorkflowPolicy(false);
    }
    return () => {
      listeners.delete(setSnap);
    };
  }, []);

  const handleRemotePolicyChange = useCallback(() => {
    void refreshWorkflowPolicy(true);
  }, []);

  const realtime = useRealtimeSync({
    scope: "subagents",
    resourceId: "workflow-policy",
    registerPresenceOnMount: false,
    onRemoteUpdate: handleRemotePolicyChange,
  });

  useEffect(() => {
    if (realtime.pendingUpdate) {
      realtime.dismissPendingUpdate();
      void refreshWorkflowPolicy(true);
    }
  }, [realtime]);

  return {
    requireSubagentBeforeWorkspace: snap.requireSubagentBeforeWorkspace,
    loaded: snap.loaded,
    canEdit: snap.canEdit,
    updatedAt: snap.updatedAt,
    refreshWorkflowPolicy,
    setSharedWorkflowPolicy,
  };
}
