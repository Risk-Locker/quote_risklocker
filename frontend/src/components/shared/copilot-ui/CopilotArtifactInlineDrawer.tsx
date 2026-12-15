"use client";

import React, { useState } from "react";
import { ArrowSquareOut, DownloadSimple, X } from "@phosphor-icons/react";
import { artifactIcon } from "@/components/copilot/CopilotArtifactPane";
import { Button } from "@/components/ui/button";
import { formatArtifactBytes, triggerArtifactDownload } from "./CopilotArtifactCard";

export interface InlineDrawerArtifact {
  id: string;
  kind: string;
  filename: string;
  size_bytes: number;
  preview_url: string;
  download_url: string;
  preview?: {
    columns?: string[];
    rows?: Array<Record<string, unknown>>;
    text_preview?: string;
  };
}

export function CopilotArtifactInlineDrawer({
  artifact,
  onClose,
}: {
  artifact: InlineDrawerArtifact;
  onClose: () => void;
}) {
  const [downloading, setDownloading] = useState(false);
  const [dlErr, setDlErr] = useState<string | null>(null);
  const kind = (artifact.kind || "").toLowerCase();
  const preview = artifact.preview || {};

  async function handleDownload() {
    setDownloading(true);
    setDlErr(null);
    try {
      await triggerArtifactDownload(artifact.download_url, artifact.filename);
    } catch (err) {
      setDlErr(err instanceof Error ? err.message : "Download failed.");
    } finally {
      setDownloading(false);
    }
  }

  return (
    <div className="flex h-full flex-col border-l border-[var(--rl-border)] bg-white w-[460px] max-w-[50vw] shrink-0">
      <div className="p-3 border-b border-[var(--rl-border)] flex items-center justify-between gap-2 bg-[var(--rl-bg)]/60">
        <div className="flex items-center gap-2 min-w-0">
          <div className="size-7 rounded-[var(--rl-radius-sm)] bg-[var(--rl-black)] text-white grid place-items-center shrink-0">
            {artifactIcon(kind, 15)}
          </div>
          <div className="min-w-0">
            <div className="text-xs font-bold text-[var(--rl-text-strong)] truncate">{artifact.filename}</div>
            <div className="text-[10px] font-mono text-[var(--rl-text-muted)]">
              {kind.toUpperCase()} · {formatArtifactBytes(artifact.size_bytes)}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <a
            href={artifact.preview_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex h-7 items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-[11px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]"
          >
            <ArrowSquareOut size={12} weight="bold" />
            <span>Open New Tab ↗</span>
          </a>
          <Button size="sm" variant="primary" loading={downloading} icon={<DownloadSimple size={12} weight="bold" />} onClick={() => void handleDownload()}>
            Download
          </Button>
          <button type="button" onClick={onClose} aria-label="Close preview" className="p-1.5 rounded hover:bg-neutral-200 text-[var(--rl-text-muted)] cursor-pointer">
            <X size={14} weight="bold" />
          </button>
        </div>
      </div>

      {dlErr && (
        <div role="alert" className="mx-3 mt-2 rounded border border-[var(--rl-red)]/40 bg-[var(--rl-red-light)] px-2.5 py-1.5 text-[11px] text-[var(--rl-red)]">
          {dlErr}
        </div>
      )}

      <div className="flex-1 overflow-auto p-3">
        {["md", "pdf", "html"].includes(kind) ? (
          <iframe src={artifact.preview_url} title={artifact.filename} className="w-full h-full min-h-[420px] rounded border border-[var(--rl-border)] bg-white" />
        ) : typeof preview.text_preview === "string" ? (
          <pre className="rounded bg-neutral-900 p-3 font-mono text-[11px] text-neutral-100 overflow-x-auto whitespace-pre-wrap">
            {preview.text_preview}
          </pre>
        ) : Array.isArray(preview.columns) && Array.isArray(preview.rows) ? (
          <div className="overflow-x-auto border border-[var(--rl-border)] rounded">
            <table className="w-full text-left text-[11px] border-collapse">
              <thead className="bg-neutral-50 border-b border-[var(--rl-border)]">
                <tr>
                  {preview.columns.map((c) => (
                    <th key={c} className="px-2 py-1.5 font-semibold whitespace-nowrap">{c}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-neutral-100">
                {preview.rows.map((r, ri) => (
                  <tr key={ri}>
                    {preview.columns!.map((c) => (
                      <td key={c} className="px-2 py-1 whitespace-nowrap">{String(r[c] ?? "—")}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="text-xs text-[var(--rl-text-muted)]">Use Open New Tab or Download to view this file.</div>
        )}
      </div>
    </div>
  );
}
