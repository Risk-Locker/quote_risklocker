"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { PaperPlaneTilt, Robot, Trash } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useToast } from "@/components/ui/toast";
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
};

const QUICK_PROMPTS = [
  "What changed between Existing & Quote?",
  "What is missing or not found?",
  "List all warranties & restrictions",
  "Check Quote vs Renewal Policy",
];

export function NonMotorChatPanel({
  sessionId,
  sampleMode,
  readyCount,
  onInspectPage,
}: NonMotorChatPanelProps) {
  const { toast } = useToast();
  const [messages, setMessages] = useState<NonMotorChatMessage[]>([]);
  const [loading, setLoading] = useState(false);
  const [sending, setSending] = useState(false);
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

  async function handleSend(textOverride?: string) {
    const q = (textOverride ?? input).trim();
    if (!q || sending) return;
    if (!sampleMode && readyCount < 1) {
      toast("Extract at least 1 PDF in this session before asking the AI assistant.", "info");
      return;
    }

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
      toast("Session chat cleared.", "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not clear chat.", "error");
    }
  }

  return (
    <div className="flex flex-col h-full min-h-[440px]">
      <div className="flex items-center justify-between gap-2 border-b border-[var(--rl-border)] px-3.5 py-2.5 bg-[var(--rl-bg)]/50">
        <div className="flex items-center gap-1.5">
          <Robot size={16} weight="bold" className="text-[var(--rl-red)]" />
          <span className="text-[12.5px] font-bold text-[var(--rl-text-strong)]">
            Session AI Assistant
          </span>
        </div>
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
      </div>

      {/* Messages */}
      <div ref={scrollRef} className="flex-1 overflow-y-auto p-3.5 space-y-3">
        {loading ? (
          <div className="grid place-items-center py-12">
            <Spinner size={20} />
          </div>
        ) : messages.length === 0 ? (
          <div className="space-y-3 py-4">
            <p className="text-[12.5px] text-[var(--rl-text-muted)] leading-relaxed">
              {readyCount > 0
                ? "Ask anything about the extracted PDFs in this session. Answers cite exact document slots & pages."
                : "Upload and extract at least 1 PDF in this session to start asking grounded questions."}
            </p>
            <div className="flex flex-wrap gap-1.5">
              {QUICK_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  disabled={!sampleMode && readyCount < 1}
                  onClick={() => handleSend(prompt)}
                  className="rounded-full border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2.5 py-1 text-[11px] font-medium text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed text-left"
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
                  : "mr-2 border border-[var(--rl-border)] bg-[var(--rl-bg)]/60 text-[var(--rl-text-strong)]"
              }`}
            >
              <div className="whitespace-pre-wrap break-words">{msg.content}</div>
              {msg.role === "assistant" && Array.isArray(msg.citations) && msg.citations.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-1 border-t border-[var(--rl-border)]/70">
                  {msg.citations.map((cit, idx) => (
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
              )}
            </div>
          ))
        )}
        {sending && (
          <div className="mr-2 flex items-center gap-2 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/60 p-3 text-[12px] text-[var(--rl-text-muted)]">
            <Spinner size={14} />
            Reading extracted schedules &amp; checking citations…
          </div>
        )}
      </div>

      {/* Input */}
      <div className="border-t border-[var(--rl-border)] p-3 bg-[var(--rl-surface)] space-y-2">
        {messages.length > 0 && (
          <div className="flex gap-1.5 overflow-x-auto pb-0.5">
            {QUICK_PROMPTS.slice(0, 3).map((prompt) => (
              <button
                key={prompt}
                type="button"
                disabled={sending || (!sampleMode && readyCount < 1)}
                onClick={() => handleSend(prompt)}
                className="shrink-0 rounded-full border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2 py-0.5 text-[10.5px] font-medium text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer"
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
            placeholder={
              sampleMode || readyCount > 0
                ? "Ask about limits, excess, warranties, or missing items…"
                : "Extract a PDF first to enable chat…"
            }
            disabled={sending || (!sampleMode && readyCount < 1)}
            className="flex-1 resize-none rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-2.5 py-2 text-[12.5px] text-[var(--rl-text-strong)] focus:border-[var(--rl-black)] focus:bg-white focus:outline-none disabled:opacity-50"
          />
          <Button
            type="submit"
            size="sm"
            variant="primary"
            loading={sending}
            disabled={!input.trim() || (!sampleMode && readyCount < 1)}
            icon={<PaperPlaneTilt size={14} weight="bold" />}
          >
            Send
          </Button>
        </form>
      </div>
    </div>
  );
}
