"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Check, Copy, PaperPlaneTilt, Robot, Trash, X } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { CopilotMarkdown } from "@/components/copilot/CopilotMarkdown";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useToast } from "@/components/ui/toast";
import { formatClock } from "./NonMotorProgressBanner";
import { answerSampleChatQuestion, SAMPLE_INITIAL_CHAT } from "./sample-preview-data";
import {
  SLOT_META,
  type NonMotorChatMessage,
  type NonMotorSlotKey,
} from "./types";

type NonMotorChatPanelProps = {
  sessionId: string;
  sampleMode: boolean;
  readyCount: number;
  onInspectPage: (slot: NonMotorSlotKey, page?: number) => void;
  onClose?: () => void;
};

const QUICK_PROMPTS = [
  "Summarize key differences",
  "Draft client WhatsApp update",
  "Draft insurer pushback email",
  "What warranties or risks changed?",
  "What is missing?",
];

export function NonMotorChatPanel({
  sessionId,
  sampleMode,
  readyCount,
  onInspectPage,
  onClose,
}: NonMotorChatPanelProps) {
  const { toast } = useToast();
  const [messages, setMessages] = useState<NonMotorChatMessage[]>([]);
  const [loading, setLoading] = useState(false);
  const [sending, setSending] = useState(false);
  const [thinkingSecs, setThinkingSecs] = useState(0);
  const [copiedMsgId, setCopiedMsgId] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const loadMessages = useCallback(async () => {
    if (sampleMode) {
      setMessages(SAMPLE_INITIAL_CHAT);
      return;
    }
    setLoading(true);
    try {
      const res = await api<{ messages: NonMotorChatMessage[] }>(
        `/non-motor/sessions/${encodeURIComponent(sessionId)}/messages`,
      );
      setMessages(res.messages || []);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to load session chat.", "error");
    } finally {
      setLoading(false);
    }
  }, [sessionId, sampleMode, toast]);

  useEffect(() => {
    loadMessages();
  }, [loadMessages]);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, sending]);

  useEffect(() => {
    if (!sending) {
      setThinkingSecs(0);
      return;
    }
    setThinkingSecs(0);
    const id = setInterval(() => setThinkingSecs((s) => s + 1), 1000);
    return () => clearInterval(id);
  }, [sending]);

  async function handleCopyReply(id: string, content: string) {
    try {
      await navigator.clipboard.writeText(content);
      setCopiedMsgId(id);
      toast("Reply copied.", "success");
      setTimeout(() => setCopiedMsgId((prev) => (prev === id ? null : prev)), 1500);
    } catch {
      toast("Could not copy reply.", "error");
    }
  }

  async function handleSend(textOverride?: string) {
    const q = (textOverride ?? input).trim();
    if (!q || sending) return;

    setInput("");
    if (sampleMode) {
      const userMsg: NonMotorChatMessage = {
        id: `sample-u-${Date.now()}`,
        session_id: sessionId,
        role: "user",
        content: q,
        citations: [],
        created_at: new Date().toISOString(),
      };
      const ans = answerSampleChatQuestion(q);
      const aiMsg: NonMotorChatMessage = {
        id: `sample-a-${Date.now() + 1}`,
        session_id: sessionId,
        role: "assistant",
        content: ans.content,
        citations: ans.citations,
        created_at: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, userMsg, aiMsg]);
      return;
    }

    const optimisticUser: NonMotorChatMessage = {
      id: `opt-${Date.now()}`,
      session_id: sessionId,
      role: "user",
      content: q,
      citations: [],
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimisticUser]);
    setSending(true);
    try {
      const res = await api<{ messages: NonMotorChatMessage[] }>(
        `/non-motor/sessions/${encodeURIComponent(sessionId)}/chat`,
        {
          method: "POST",
          body: JSON.stringify({ question: q }),
        },
      );
      setMessages(res.messages || []);
    } catch (err) {
      setMessages((prev) => prev.filter((m) => m.id !== optimisticUser.id));
      toast(err instanceof Error ? err.message : "AI chat request failed.", "error");
    } finally {
      setSending(false);
    }
  }

  async function handleClear() {
    if (sampleMode) {
      setMessages(SAMPLE_INITIAL_CHAT);
      return;
    }
    try {
      await api(`/non-motor/sessions/${encodeURIComponent(sessionId)}/messages`, {
        method: "DELETE",
      });
      setMessages([]);
      toast("Chat cleared.", "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not clear chat.", "error");
    }
  }

  return (
    <div className="flex flex-col h-full bg-[var(--rl-surface)]">
      <div className="flex items-center justify-between gap-2 border-b border-[var(--rl-border)] px-3.5 py-2.5 bg-[var(--rl-bg)]/60 shrink-0">
        <div className="flex items-center gap-1.5 min-w-0">
          <Robot size={16} weight="bold" className="text-[var(--rl-red)] shrink-0" />
          <span className="text-[12.5px] font-bold text-[var(--rl-text-strong)] truncate">
            AI Chat
          </span>
          <span className="text-[10.5px] text-[var(--rl-text-muted)] font-mono shrink-0">
            {readyCount > 0 ? `· ${readyCount} doc${readyCount > 1 ? "s" : ""}` : "· Open mode"}
          </span>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {messages.length > 0 && (
            <button
              type="button"
              onClick={handleClear}
              title="Clear chat history"
              className="rounded p-1 text-[var(--rl-text-muted)] hover:bg-[var(--rl-bg)] hover:text-[var(--rl-red)] transition-colors cursor-pointer"
            >
              <Trash size={14} weight="bold" />
            </button>
          )}
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              title="Hide AI Chat"
              className="rounded p-1 text-[var(--rl-text-muted)] hover:bg-[var(--rl-bg)] hover:text-[var(--rl-text-strong)] transition-colors cursor-pointer"
            >
              <X size={14} weight="bold" />
            </button>
          )}
        </div>
      </div>

      {/* Messages */}
      <div ref={scrollRef} className="flex-1 overflow-y-auto p-3.5 space-y-3">
        {loading ? (
          <div className="grid place-items-center py-12">
            <Spinner size={20} />
          </div>
        ) : messages.length === 0 ? (
          <div className="space-y-3 py-3">
            <p className="text-[12.5px] text-[var(--rl-text-muted)] leading-relaxed">
              {readyCount > 0
                ? "Ask anything about your extracted PDFs, draft client/insurer emails, or ask general Non-Motor insurance questions."
                : "Ask any insurance question, draft a client message, or upload & extract PDFs for citation-backed comparison."}
            </p>
            <div className="flex flex-wrap gap-1.5">
              {QUICK_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  onClick={() => handleSend(prompt)}
                  className="rounded-full border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2.5 py-1 text-[11px] font-medium text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] transition-colors cursor-pointer text-left"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg) => (
            <div
              key={msg.id}
              className={`rounded-[var(--rl-radius-sm)] p-3 text-[12.5px] leading-relaxed space-y-2 ${
                msg.role === "user"
                  ? "ml-6 bg-[var(--rl-black)] text-white"
                  : "mr-1 border border-[var(--rl-border)] bg-[var(--rl-bg)]/55 text-[var(--rl-text-strong)]"
              }`}
            >
              {msg.role === "user" ? (
                <div className="whitespace-pre-wrap break-words">{msg.content}</div>
              ) : (
                <div className="space-y-2">
                  <CopilotMarkdown content={msg.content} />
                  <div className="flex flex-wrap items-center justify-between gap-2 pt-1.5 border-t border-[var(--rl-border)]/70">
                    <div className="flex flex-wrap gap-1.5">
                      {Array.isArray(msg.citations) &&
                        msg.citations.map((cit, idx) => (
                          <button
                            key={`${cit.slot}-${cit.page_number}-${idx}`}
                            type="button"
                            onClick={() => {
                              if (!sampleMode) onInspectPage(cit.slot, cit.page_number);
                              else toast(`Sample citation: ${SLOT_META[cit.slot]?.label || cit.slot} p.${cit.page_number}`, "info");
                            }}
                            className="inline-flex items-center gap-1 rounded bg-white border border-[var(--rl-border)] px-2 py-0.5 font-mono text-[10.5px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer"
                          >
                            {cit.label || `${SLOT_META[cit.slot]?.shortLabel || cit.slot} p.${cit.page_number}`}
                          </button>
                        ))}
                    </div>
                    <button
                      type="button"
                      onClick={() => handleCopyReply(msg.id, msg.content)}
                      className="inline-flex items-center gap-1 rounded border border-[var(--rl-border)] bg-white px-2 py-0.5 text-[10.5px] font-semibold text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer"
                    >
                      {copiedMsgId === msg.id ? <Check size={11} weight="bold" /> : <Copy size={11} weight="bold" />}
                      {copiedMsgId === msg.id ? "Copied" : "Copy"}
                    </button>
                  </div>
                </div>
              )}
            </div>
          ))
        )}
        {sending && (
          <div className="mr-2 flex items-center justify-between gap-2 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/60 p-3 text-[12px] text-[var(--rl-text-muted)]">
            <div className="flex items-center gap-2">
              <Spinner size={14} />
              <span>Thinking…</span>
            </div>
            <span className="font-mono text-[11px] font-semibold text-[var(--rl-text-strong)]">
              {formatClock(thinkingSecs)}
            </span>
          </div>
        )}
      </div>

      {/* Input */}
      <div className="border-t border-[var(--rl-border)] p-3 bg-[var(--rl-surface)] space-y-2 shrink-0">
        {messages.length > 0 && (
          <div className="flex gap-1.5 overflow-x-auto pb-0.5">
            {QUICK_PROMPTS.slice(0, 4).map((prompt) => (
              <button
                key={prompt}
                type="button"
                disabled={sending}
                onClick={() => handleSend(prompt)}
                className="shrink-0 rounded-full border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2 py-0.5 text-[10.5px] font-medium text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer disabled:opacity-50"
              >
                {prompt}
              </button>
            ))}
          </div>
        )}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleSend();
          }}
          className="flex items-end gap-2"
        >
          <textarea
            rows={2}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                handleSend();
              }
            }}
            placeholder="Ask anything — compare clauses, draft client WhatsApp, or ask general questions…"
            disabled={sending}
            className="flex-1 resize-none rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2.5 py-2 text-[12.5px] text-[var(--rl-text-strong)] focus:border-[var(--rl-black)] focus:bg-white focus:outline-none disabled:opacity-50"
          />
          <Button
            type="submit"
            size="sm"
            variant="primary"
            loading={sending}
            disabled={!input.trim()}
            icon={<PaperPlaneTilt size={14} weight="bold" />}
          >
            Send
          </Button>
        </form>
      </div>
    </div>
  );
}
