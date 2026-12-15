"use client";

import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import { api, apiRaw } from "@/lib/api";
import { hasPortalAccess, useAuth } from "@/lib/auth";
import type {
  NmCopilotArtifact,
  NmCopilotMemory,
  NmCopilotMessage,
  NmCopilotPageContext,
  NmCopilotSkill,
  NmCopilotStatus,
  NmCopilotThread,
  NmCopilotToolStep,
} from "./types";

type NmCopilotContextValue = {
  isOpen: boolean;
  setIsOpen: (open: boolean) => void;
  drawerMode: "compact" | "wide" | "modal";
  setDrawerMode: (m: "compact" | "wide" | "modal") => void;
  drawerWidth: number;
  setDrawerWidth: (w: number) => void;
  threads: NmCopilotThread[];
  activeThreadId: string | null;
  messages: NmCopilotMessage[];
  loadingThreads: boolean;
  loadingMessages: boolean;
  streaming: boolean;
  error: string | null;
  clearError: () => void;
  status: NmCopilotStatus | null;
  pageContext: NmCopilotPageContext;
  setExplicitContext: (ctx: Partial<NmCopilotPageContext>) => void;
  openWithContext: (ctx?: Partial<NmCopilotPageContext>) => void;
  activeArtifact: NmCopilotArtifact | null;
  setActiveArtifact: (art: NmCopilotArtifact | null) => void;
  webResearch: boolean;
  setWebResearch: (v: boolean) => void;
  memories: NmCopilotMemory[];
  skills: NmCopilotSkill[];
  refreshThreads: () => Promise<void>;
  refreshBrain: () => Promise<void>;
  selectThread: (id: string) => Promise<void>;
  createNewThread: (linkedSessionId?: string | null) => Promise<NmCopilotThread | null>;
  deleteThread: (id: string) => Promise<void>;
  sendMessage: (text: string) => Promise<void>;
  stopStreaming: () => Promise<void>;
  saveMemory: (title: string, content: string, category?: string) => Promise<void>;
  deleteMemory: (id: string) => Promise<void>;
  saveSkill: (name: string, description: string, instructions_markdown: string) => Promise<void>;
  deleteSkill: (id: string) => Promise<void>;
};

const NmCopilotContext = createContext<NmCopilotContextValue | null>(null);

export function NonMotorCopilotProvider({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() || "/non-motor";
  const { user } = useAuth();
  const canNonMotor = hasPortalAccess(user, "non_motor");

  const [isOpen, setIsOpen] = useState(false);
  const [drawerMode, setDrawerMode] = useState<"compact" | "wide" | "modal">("compact");
  const [drawerWidth, setDrawerWidth] = useState(520);
  const [threads, setThreads] = useState<NmCopilotThread[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<string | null>(null);
  const [messages, setMessages] = useState<NmCopilotMessage[]>([]);
  const [loadingThreads, setLoadingThreads] = useState(false);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<NmCopilotStatus | null>(null);
  const [activeArtifact, setActiveArtifact] = useState<NmCopilotArtifact | null>(null);
  const [webResearch, setWebResearch] = useState(false);
  const [memories, setMemories] = useState<NmCopilotMemory[]>([]);
  const [skills, setSkills] = useState<NmCopilotSkill[]>([]);
  const [explicitCtx, setExplicitCtxState] = useState<Partial<NmCopilotPageContext>>({});

  const abortRef = useRef<AbortController | null>(null);

  const pageContext = useMemo<NmCopilotPageContext>(() => {
    const m = pathname.match(/^\/non-motor\/sessions\/([^/]+)/);
    return {
      pathname,
      session_id: explicitCtx.session_id !== undefined ? explicitCtx.session_id : (m ? m[1] : null),
      policy_no: explicitCtx.policy_no ?? null,
    };
  }, [pathname, explicitCtx]);

  const setExplicitContext = useCallback((ctx: Partial<NmCopilotPageContext>) => {
    setExplicitCtxState((prev) => ({ ...prev, ...ctx }));
  }, []);

  const refreshStatus = useCallback(async () => {
    if (!canNonMotor) return;
    try {
      const res = await api<NmCopilotStatus>("/non-motor/copilot/status");
      setStatus(res);
    } catch {}
  }, [canNonMotor]);

  const refreshThreads = useCallback(async () => {
    if (!canNonMotor) return;
    setLoadingThreads(true);
    try {
      const res = await api<{ threads: NmCopilotThread[] }>("/non-motor/copilot/threads");
      setThreads(res.threads || []);
    } catch {} finally {
      setLoadingThreads(false);
    }
  }, [canNonMotor]);

  const refreshBrain = useCallback(async () => {
    if (!canNonMotor) return;
    try {
      const [mRes, sRes] = await Promise.all([
        api<{ memories: NmCopilotMemory[] }>("/non-motor/copilot/memories"),
        api<{ skills: NmCopilotSkill[] }>("/non-motor/copilot/skills"),
      ]);
      setMemories(mRes.memories || []);
      setSkills(sRes.skills || []);
    } catch {}
  }, [canNonMotor]);

  const selectThread = useCallback(async (id: string) => {
    setActiveThreadId(id);
    setLoadingMessages(true);
    setError(null);
    try {
      const res = await api<{ thread: NmCopilotThread; messages: NmCopilotMessage[] }>(
        `/non-motor/copilot/threads/${encodeURIComponent(id)}`,
      );
      setMessages(res.messages || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load conversation.");
    } finally {
      setLoadingMessages(false);
    }
  }, []);

  const createNewThread = useCallback(
    async (linkedSessionId?: string | null): Promise<NmCopilotThread | null> => {
      if (!canNonMotor) return null;
      try {
        const res = await api<{ thread: NmCopilotThread }>("/non-motor/copilot/threads", {
          method: "POST",
          body: JSON.stringify({
            linked_session_id: linkedSessionId ?? pageContext.session_id ?? null,
          }),
        });
        const t = res.thread;
        setThreads((prev) => [t, ...prev]);
        setActiveThreadId(t.id);
        setMessages([]);
        setActiveArtifact(null);
        return t;
      } catch (err) {
        setError(err instanceof Error ? err.message : "Could not create chat.");
        return null;
      }
    },
    [canNonMotor, pageContext.session_id],
  );

  const deleteThread = useCallback(
    async (id: string) => {
      try {
        await api(`/non-motor/copilot/threads/${encodeURIComponent(id)}`, { method: "DELETE" });
        setThreads((prev) => prev.filter((t) => t.id !== id));
        if (activeThreadId === id) {
          setActiveThreadId(null);
          setMessages([]);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to delete chat.");
      }
    },
    [activeThreadId],
  );

  const openWithContext = useCallback(
    (ctx?: Partial<NmCopilotPageContext>) => {
      if (ctx) setExplicitCtxState((prev) => ({ ...prev, ...ctx }));
      setIsOpen(true);
    },
    [],
  );

  useEffect(() => {
    if (canNonMotor && (isOpen || pathname.startsWith("/non-motor"))) {
      refreshStatus();
      refreshThreads();
    }
  }, [canNonMotor, isOpen, pathname, refreshStatus, refreshThreads]);

  const stopStreaming = useCallback(async () => {
    abortRef.current?.abort();
    setStreaming(false);
    const endpoint = activeThreadId
      ? `/non-motor/copilot/threads/${encodeURIComponent(activeThreadId)}/cancel`
      : "/non-motor/copilot/streams/cancel";
    try {
      await api(endpoint, { method: "POST" });
    } catch {}
  }, [activeThreadId]);

  const sendMessage = useCallback(
    async (text: string) => {
      const q = text.trim();
      if (!q || streaming) return;
      setError(null);

      let tid = activeThreadId;
      if (!tid) {
        const created = await createNewThread(pageContext.session_id);
        if (!created) return;
        tid = created.id;
      }

      const optUserId = `u-${Date.now()}`;
      const optAiId = `a-${Date.now() + 1}`;
      setMessages((prev) => [
        ...prev,
        { id: optUserId, thread_id: tid!, role: "user", content_markdown: q },
        {
          id: optAiId,
          thread_id: tid!,
          role: "assistant",
          content_markdown: "",
          tool_trace: [],
          verified_links: [],
          artifacts: [],
          isStreaming: true,
        },
      ]);

      setStreaming(true);
      const ctrl = new AbortController();
      abortRef.current = ctrl;

      try {
        const res = await apiRaw("/non-motor/copilot/chat/stream", {
          method: "POST",
          body: JSON.stringify({
            thread_id: tid,
            query: q,
            page_context: pageContext,
            enable_web_research: webResearch,
          }),
          signal: ctrl.signal,
        });
        if (!res.ok || !res.body) {
          throw new Error(`Copilot request failed (${res.status})`);
        }

        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";

        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const chunks = buffer.split("\n\n");
          buffer = chunks.pop() || "";

          for (const chunk of chunks) {
            const line = chunk.trim();
            if (!line.startsWith("data:")) continue;
            const jsonStr = line.slice(5).trim();
            if (!jsonStr) continue;
            let evt: Record<string, unknown>;
            try {
              evt = JSON.parse(jsonStr);
            } catch {
              continue;
            }

            const etype = String(evt.type || "");
            if (etype === "thread" && evt.thread) {
              const tObj = evt.thread as NmCopilotThread;
              setThreads((prev) => prev.map((x) => (x.id === tObj.id ? tObj : x)));
            } else if (etype === "delta") {
              const txt = String(evt.text || "");
              setMessages((prev) =>
                prev.map((m) => (m.id === optAiId ? { ...m, content_markdown: `${m.content_markdown}${txt}` } : m)),
              );
            } else if (etype === "step") {
              const step: NmCopilotToolStep = {
                step_id: String(evt.step_id || ""),
                status: (evt.status as NmCopilotToolStep["status"]) || "done",
                tool: String(evt.tool || ""),
                label: String(evt.label || ""),
                elapsed_ms: typeof evt.elapsed_ms === "number" ? evt.elapsed_ms : undefined,
              };
              setMessages((prev) =>
                prev.map((m) => {
                  if (m.id !== optAiId) return m;
                  const trace = [...(m.tool_trace || [])];
                  const idx = trace.findIndex((s) => s.step_id === step.step_id);
                  if (idx >= 0) trace[idx] = step;
                  else trace.push(step);
                  return { ...m, tool_trace: trace };
                }),
              );
            } else if (etype === "artifact" && evt.artifact) {
              const art = evt.artifact as NmCopilotArtifact;
              setMessages((prev) =>
                prev.map((m) => (m.id === optAiId ? { ...m, artifacts: [...(m.artifacts || []), art] } : m)),
              );
              setActiveArtifact(art);
            } else if (etype === "verified_links" && Array.isArray(evt.links)) {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === optAiId ? { ...m, verified_links: evt.links as NmCopilotMessage["verified_links"] } : m,
                ),
              );
            } else if (etype === "done" && evt.message) {
              const finalMsg = evt.message as NmCopilotMessage;
              setMessages((prev) => prev.map((m) => (m.id === optAiId ? { ...finalMsg, isStreaming: false } : m)));
              refreshStatus();
              refreshThreads();
            } else if (etype === "error") {
              setError(String(evt.message || "Copilot error"));
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === optAiId
                    ? { ...m, isStreaming: false, content_markdown: m.content_markdown || `⚠️ ${String(evt.message || "Error")}` }
                    : m,
                ),
              );
            }
          }
        }
      } catch (err) {
        if ((err as { name?: string })?.name !== "AbortError") {
          setError(err instanceof Error ? err.message : "Streaming failed.");
        }
        setMessages((prev) => prev.map((m) => (m.id === optAiId ? { ...m, isStreaming: false } : m)));
      } finally {
        setStreaming(false);
        abortRef.current = null;
      }
    },
    [activeThreadId, createNewThread, pageContext, refreshStatus, refreshThreads, streaming, webResearch],
  );

  const saveMemory = useCallback(
    async (title: string, content: string, category = "general") => {
      await api("/non-motor/copilot/memories", {
        method: "POST",
        body: JSON.stringify({ title, content, category, scope: "global" }),
      });
      await refreshBrain();
    },
    [refreshBrain],
  );

  const deleteMemory = useCallback(
    async (id: string) => {
      await api(`/non-motor/copilot/memories/${encodeURIComponent(id)}`, { method: "DELETE" });
      await refreshBrain();
    },
    [refreshBrain],
  );

  const saveSkill = useCallback(
    async (name: string, description: string, instructions_markdown: string) => {
      await api("/non-motor/copilot/skills", {
        method: "POST",
        body: JSON.stringify({ name, description, instructions_markdown, scope: "global" }),
      });
      await refreshBrain();
    },
    [refreshBrain],
  );

  const deleteSkill = useCallback(
    async (id: string) => {
      await api(`/non-motor/copilot/skills/${encodeURIComponent(id)}`, { method: "DELETE" });
      await refreshBrain();
    },
    [refreshBrain],
  );

  return (
    <NmCopilotContext.Provider
      value={{
        isOpen,
        setIsOpen,
        drawerMode,
        setDrawerMode,
        drawerWidth,
        setDrawerWidth,
        threads,
        activeThreadId,
        messages,
        loadingThreads,
        loadingMessages,
        streaming,
        error,
        clearError: () => setError(null),
        status,
        pageContext,
        setExplicitContext,
        openWithContext,
        activeArtifact,
        setActiveArtifact,
        webResearch,
        setWebResearch,
        memories,
        skills,
        refreshThreads,
        refreshBrain,
        selectThread,
        createNewThread,
        deleteThread,
        sendMessage,
        stopStreaming,
        saveMemory,
        deleteMemory,
        saveSkill,
        deleteSkill,
      }}
    >
      {children}
    </NmCopilotContext.Provider>
  );
}

export function useNonMotorCopilot() {
  const ctx = useContext(NmCopilotContext);
  if (!ctx) {
    throw new Error("useNonMotorCopilot must be used inside NonMotorCopilotProvider");
  }
  return ctx;
}
