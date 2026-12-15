"use client";

import React, { useState } from "react";
import { CaretDown, CaretRight, CheckCircle, Spinner as SpinnerIcon, WarningCircle } from "@phosphor-icons/react";

export interface SharedCopilotToolStep {
  step_id: string;
  status: "running" | "done" | "error";
  tool: string;
  label: string;
  elapsed_ms?: number | null;
  row_count?: number | null;
  sql?: string | null;
}

export function CopilotToolStepList({
  steps,
  isStreaming = false,
  showSql = false,
}: {
  steps: SharedCopilotToolStep[];
  isStreaming?: boolean;
  showSql?: boolean;
}) {
  const [open, setOpen] = useState<boolean>(isStreaming);
  const [sqlOpen, setSqlOpen] = useState<Record<string, boolean>>({});

  if (!steps || steps.length === 0) return null;

  return (
    <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/60 px-2.5 py-1.5 text-[11px]">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center justify-between gap-2 font-semibold text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer"
      >
        <span className="flex items-center gap-1.5">
          {isStreaming ? (
            <SpinnerIcon size={12} className="animate-spin text-[var(--rl-black)]" />
          ) : (
            <CheckCircle size={12} weight="fill" className="text-[var(--rl-green)]" />
          )}
          <span>
            {isStreaming
              ? `Running ${steps.length} live step${steps.length === 1 ? "" : "s"}…`
              : `${steps.length} tool step${steps.length === 1 ? "" : "s"}`}
          </span>
        </span>
        {open ? <CaretDown size={12} /> : <CaretRight size={12} />}
      </button>

      {open && (
        <div className="mt-1.5 flex flex-col gap-1 border-t border-[var(--rl-border)] pt-1.5">
          {steps.map((st) => {
            const isSqlShown = Boolean(sqlOpen[st.step_id]);
            return (
              <div key={st.step_id} className="flex flex-col gap-1">
                <div className="flex items-center justify-between gap-2 font-mono text-[10.5px]">
                  <span className="flex items-center gap-1.5 min-w-0 truncate text-[var(--rl-text-strong)]">
                    {st.status === "running" ? (
                      <SpinnerIcon size={11} className="animate-spin shrink-0 text-[var(--rl-text-muted)]" />
                    ) : st.status === "error" ? (
                      <WarningCircle size={11} weight="fill" className="shrink-0 text-[var(--rl-red)]" />
                    ) : (
                      <CheckCircle size={11} weight="fill" className="shrink-0 text-[var(--rl-green)]" />
                    )}
                    <span className="truncate">{st.label}</span>
                  </span>
                  <span className="flex items-center gap-2 shrink-0 text-[var(--rl-text-muted)] tabular-nums">
                    {typeof st.row_count === "number" && <span>{st.row_count} rows</span>}
                    {typeof st.elapsed_ms === "number" && <span>{st.elapsed_ms}ms</span>}
                    {showSql && st.sql && (
                      <button
                        type="button"
                        onClick={() => setSqlOpen((p) => ({ ...p, [st.step_id]: !isSqlShown }))}
                        className="underline text-[var(--rl-text-strong)] cursor-pointer"
                      >
                        {isSqlShown ? "Hide SQL" : "SQL"}
                      </button>
                    )}
                  </span>
                </div>
                {showSql && isSqlShown && st.sql && (
                  <pre className="overflow-x-auto rounded bg-neutral-900 p-2 font-mono text-[10.5px] text-neutral-100">
                    {st.sql}
                  </pre>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
