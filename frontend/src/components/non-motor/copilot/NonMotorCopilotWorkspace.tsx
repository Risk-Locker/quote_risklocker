"use client";

import React, { useEffect, useRef, useState } from "react";
import { Brain, Globe, PaperPlaneTilt, Plus, Robot, Stop, Trash, X } from "@phosphor-icons/react";
import { CopilotMarkdown } from "@/components/copilot/CopilotMarkdown";
import { CopilotArtifactCard } from "@/components/shared/copilot-ui/CopilotArtifactCard";
import { CopilotArtifactInlineDrawer } from "@/components/shared/copilot-ui/CopilotArtifactInlineDrawer";
import { CopilotBrainPanel } from "@/components/shared/copilot-ui/CopilotBrainPanel";
import { CopilotReserveBadge } from "@/components/shared/copilot-ui/CopilotReserveBadge";
import { CopilotToolStepList } from "@/components/shared/copilot-ui/CopilotToolStepList";
import { CopilotVerifiedLinkList } from "@/components/shared/copilot-ui/CopilotVerifiedLinkList";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useNonMotorCopilot } from "./NonMotorCopilotProvider";

const STARTER_PROMPTS = [
  "Compare all 10 Must-Check points against Existing Policy and list every discrepancy",
  "Which Non-Motor policies expire within 60 days?",
  "Create a clean Markdown (.md) Policy Audit & Renewal Checklist for this deal",
  "Generate an Excel (.xlsx) summary of all Non-Motor Ledger policies",
];

export function NonMotorCopilotWorkspace({ variant = "page", onCloseDrawer }: { variant?: "page" | "sidecar"; onCloseDrawer?: () => void }) {
  const {
    threads, activeThreadId, messages, loadingMessages, streaming, error, clearError, status, pageContext,
    activeArtifact, setActiveArtifact, webResearch, setWebResearch, memories, skills, refreshBrain,
    selectThread, createNewThread, deleteThread, sendMessage, stopStreaming, saveMemory, deleteMemory, saveSkill, deleteSkill,
  } = useNonMotorCopilot();

  const [tab, setTab] = useState<"chat" | "brain">("chat");
  const [input, setInput] = useState("");
  const [threadsOpen, setThreadsOpen] = useState(variant === "page");
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (tab === "brain") refreshBrain();
  }, [tab, refreshBrain]);

  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
  }, [messages, streaming]);

  function submitDraft() {
    if (!input.trim() || streaming) return;
    void sendMessage(input);
    setInput("");
  }

  return (
    <div className="flex h-full bg-[var(--rl-surface)] overflow-hidden">
      {threadsOpen && (
        <aside className="w-60 border-r border-[var(--rl-border)] bg-[var(--rl-bg)]/50 flex flex-col shrink-0">
          <div className="p-2.5 border-b border-[var(--rl-border)] flex items-center justify-between gap-2">
            <span className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">Non-Motor Chats</span>
            <Button size="sm" variant="primary" icon={<Plus size={12} weight="bold" />} onClick={() => void createNewThread(pageContext.session_id)}>New</Button>
          </div>
          <div className="flex-1 overflow-y-auto p-1.5 flex flex-col gap-1">
            {threads.map((t) => (
              <div
                key={t.id}
                onClick={() => void selectThread(t.id)}
                className={`group flex items-center justify-between gap-1.5 rounded-[var(--rl-radius-sm)] px-2.5 py-2 text-[12px] cursor-pointer ${
                  activeThreadId === t.id ? "bg-[var(--rl-black)] text-white font-semibold" : "text-[var(--rl-text-strong)] hover:bg-[var(--rl-surface)]"
                }`}
              >
                <span className="truncate">{t.title}</span>
                <button type="button" aria-label="Delete chat" onClick={(e) => { e.stopPropagation(); void deleteThread(t.id); }} className="opacity-0 group-hover:opacity-100 p-0.5 hover:text-[var(--rl-red)] cursor-pointer">
                  <Trash size={12} weight="bold" />
                </button>
              </div>
            ))}
          </div>
        </aside>
      )}

      <div className="flex-1 flex flex-col min-w-0 h-full">
        <div className="px-3.5 py-2.5 border-b border-[var(--rl-border)] bg-[var(--rl-bg)]/60 flex flex-wrap items-center justify-between gap-2 shrink-0">
          <div className="flex items-center gap-2 min-w-0">
            <button type="button" onClick={() => setThreadsOpen((v) => !v)} className="rounded border border-[var(--rl-border)] bg-white px-2 py-1 text-[11px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer">
              {threadsOpen ? "Hide Chats" : "Chats"}
            </button>
            <Robot size={17} weight="fill" className="text-[var(--rl-red)] shrink-0" />
            <span className="text-[13px] font-bold text-[var(--rl-text-strong)] truncate">Non-Motor AI Copilot</span>
            <CopilotReserveBadge status={status} />
            {pageContext.policy_no && (
              <span className="rounded bg-white border border-[var(--rl-border)] px-2 py-0.5 font-mono text-[10.5px] font-bold">{pageContext.policy_no}</span>
            )}
          </div>
          <div className="flex items-center gap-1.5">
            <div className="inline-flex rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-0.5 text-[11px]">
              <button type="button" onClick={() => setTab("chat")} className={`px-2.5 py-1 rounded-[4px] font-semibold cursor-pointer ${tab === "chat" ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)]"}`}>Chat</button>
              <button type="button" onClick={() => setTab("brain")} className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-[4px] font-semibold cursor-pointer ${tab === "brain" ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)]"}`}>
                <Brain size={12} weight="bold" /> Brain ({memories.length + skills.length})
              </button>
            </div>
            {onCloseDrawer && (
              <button type="button" onClick={onCloseDrawer} aria-label="Close Copilot" className="p-1.5 rounded hover:bg-neutral-200 text-[var(--rl-text-muted)] cursor-pointer">
                <X size={15} weight="bold" />
              </button>
            )}
          </div>
        </div>

        {tab === "brain" ? (
          <CopilotBrainPanel
            portalLabel="Non-Motor"
            memories={memories}
            skills={skills}
            onSaveMemory={saveMemory}
            onDeleteMemory={deleteMemory}
            onSaveSkill={saveSkill}
            onDeleteSkill={deleteSkill}
          />
        ) : (
          <>
            <div ref={scrollRef} className="flex-1 overflow-y-auto p-4 flex flex-col gap-4">
              {error && (
                <div role="alert" className="rounded border border-[var(--rl-red)]/40 bg-[var(--rl-red-light)] px-3 py-2 text-[12px] text-[var(--rl-red)] flex items-center justify-between">
                  <span>{error}</span>
                  <button type="button" onClick={clearError} className="font-bold cursor-pointer">×</button>
                </div>
              )}

              {loadingMessages ? (
                <div className="grid place-items-center py-12"><Spinner size={22} /></div>
              ) : messages.length === 0 ? (
                <div className="max-w-xl mx-auto py-8 flex flex-col gap-4">
                  <div className="flex flex-col gap-1">
                    <h2 className="text-[16px] font-bold text-[var(--rl-text-strong)]">Autonomous Non-Motor Insurance Copilot</h2>
                    <p className="text-[12.5px] text-[var(--rl-text-muted)] leading-relaxed">
                      Query the isolated <code>rl_nonmotor</code> Renewal Ledger, inspect PDFs visually, audit the 10 Must-Check points, or generate browser-openable <code>.md</code>, <code>.pdf</code>, and <code>.xlsx</code> reports.
                    </p>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    {STARTER_PROMPTS.map((p) => (
                      <button key={p} type="button" onClick={() => void sendMessage(p)} className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/60 p-2.5 text-left text-[12px] font-medium text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] hover:bg-white transition-colors cursor-pointer">
                        {p}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                messages.map((m) => (
                  <div key={m.id} className={`rounded-[var(--rl-radius)] p-3.5 text-[13px] flex flex-col gap-2.5 ${m.role === "user" ? "ml-10 bg-[var(--rl-black)] text-white" : "mr-4 border border-[var(--rl-border)] bg-[var(--rl-surface)] shadow-xs"}`}>
                    {m.role === "user" ? (
                      <div className="whitespace-pre-wrap break-words">{m.content_markdown}</div>
                    ) : (
                      <>
                        {m.tool_trace && m.tool_trace.length > 0 && <CopilotToolStepList steps={m.tool_trace} isStreaming={Boolean(m.isStreaming)} />}
                        {m.content_markdown ? (
                          <CopilotMarkdown content={m.content_markdown} />
                        ) : m.isStreaming ? (
                          <div className="flex items-center gap-2 text-xs text-[var(--rl-text-muted)]"><Spinner size={14} /> Investigating &amp; thinking…</div>
                        ) : null}
                        {m.verified_links && m.verified_links.length > 0 && <CopilotVerifiedLinkList links={m.verified_links} />}
                        {m.artifacts && m.artifacts.length > 0 && (
                          <div className="pt-2 border-t border-[var(--rl-border)]/70 flex flex-col gap-1.5">
                            {m.artifacts.map((art) => (
                              <CopilotArtifactCard key={art.id} artifact={art} viewerHref={`/non-motor/artifacts/${art.id}`} onPreview={() => setActiveArtifact(art)} />
                            ))}
                          </div>
                        )}
                      </>
                    )}
                  </div>
                ))
              )}
            </div>

            <div className="border-t border-[var(--rl-border)] p-3 bg-[var(--rl-surface)] flex flex-col gap-2 shrink-0">
              <div className="flex items-center justify-between gap-2">
                <button type="button" onClick={() => setWebResearch(!webResearch)} className={`inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border px-2.5 py-0.5 text-[11px] font-semibold cursor-pointer ${webResearch ? "border-[var(--rl-black)] bg-[var(--rl-black)] text-white" : "border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-muted)]"}`}>
                  <Globe size={12} weight="bold" /> Web Search {webResearch ? "ON" : "OFF"}
                </button>
                {streaming && <Button size="sm" variant="danger" icon={<Stop size={12} weight="fill" />} onClick={() => void stopStreaming()}>Stop</Button>}
              </div>
              <form onSubmit={(e) => { e.preventDefault(); submitDraft(); }} className="flex items-end gap-2">
                <textarea rows={2} value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submitDraft(); } }} placeholder="Ask about any Non-Motor policy, run SQL across the Ledger, inspect PDF pages, or generate .md / .pdf / .xlsx reports…" disabled={streaming} className="flex-1 resize-none rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-3 py-2 text-[12.5px] text-[var(--rl-text-strong)] focus:border-[var(--rl-black)] focus:bg-white focus:outline-none disabled:opacity-50" />
                <Button type="submit" size="sm" variant="primary" loading={streaming} disabled={!input.trim()} icon={<PaperPlaneTilt size={14} weight="bold" />}>Send</Button>
              </form>
            </div>
          </>
        )}
      </div>

      {activeArtifact && <CopilotArtifactInlineDrawer artifact={activeArtifact} onClose={() => setActiveArtifact(null)} />}
    </div>
  );
}
