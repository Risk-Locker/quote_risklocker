"use client";

import React, { useState } from "react";
import Link from "next/link";
import type { Route } from "next";
import { ArrowSquareOut, Check, Copy, DownloadSimple, Eye } from "@phosphor-icons/react";
import { artifactIcon } from "./artifact-icon";
import { Button } from "@/components/ui/button";

export interface SharedCopilotArtifact {
  id: string;
  kind: string;
  filename: string;
  size_bytes: number;
  row_count?: number;
  preview_url: string;
  download_url: string;
}

export function formatArtifactBytes(bytes: number): string {
  if (!bytes || bytes < 1024) return `${bytes || 0} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export async function triggerArtifactDownload(url: string, filename: string): Promise<void> {
  const res = await fetch(url, { credentials: "include" });
  if (!res.ok) {
    throw new Error(`Download failed (${res.status})`);
  }
  const blob = await res.blob();
  const objUrl = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = objUrl;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(objUrl), 1000);
}

export function CopilotArtifactCard({
  artifact,
  viewerHref,
  onPreview,
}: {
  artifact: SharedCopilotArtifact;
  viewerHref?: string;
  onPreview?: () => void;
}) {
  const [downloading, setDownloading] = useState(false);
  const [copied, setCopied] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const kind = (artifact.kind || "file").toLowerCase();

  async function handleDownload() {
    setDownloading(true);
    setActionError(null);
    try {
      await triggerArtifactDownload(artifact.download_url, artifact.filename);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Download failed.");
    } finally {
      setDownloading(false);
    }
  }

  async function handleCopy() {
    setActionError(null);
    const abs =
      typeof window !== "undefined" && artifact.preview_url.startsWith("/")
        ? `${window.location.origin}${artifact.preview_url}`
        : artifact.preview_url;
    try {
      await navigator.clipboard.writeText(abs);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setActionError("Could not copy link.");
    }
  }

  return (
    <div className="flex flex-col gap-1.5 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)] px-3 py-2 text-[11.5px]">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <div className="size-7 rounded-[var(--rl-radius-sm)] bg-[var(--rl-black)] text-white grid place-items-center shrink-0">
            {artifactIcon(kind, 14)}
          </div>
          <div className="min-w-0">
            <div className="font-mono font-bold text-[var(--rl-text-strong)] truncate">{artifact.filename}</div>
            <div className="font-mono text-[10px] text-[var(--rl-text-muted)] tabular-nums">
              {kind.toUpperCase()}
              {artifact.row_count && artifact.row_count > 0 ? ` · ${artifact.row_count.toLocaleString()} items` : ""} ·{" "}
              {formatArtifactBytes(artifact.size_bytes)}
            </div>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 shrink-0">
          <a
            href={artifact.preview_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex h-7 items-center gap-1 rounded-[var(--rl-radius-sm)] bg-[var(--rl-black)] px-2.5 text-[10.5px] font-semibold text-white hover:opacity-90"
          >
            <ArrowSquareOut size={11} weight="bold" />
            <span>Open New Tab ↗</span>
          </a>
          {viewerHref && (
            <Link
              href={viewerHref as Route}
              className="inline-flex h-7 items-center gap-1 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-[10.5px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]"
            >
              <Eye size={11} weight="bold" />
              <span>Viewer</span>
            </Link>
          )}
          {onPreview && (
            <button
              type="button"
              onClick={onPreview}
              className="inline-flex h-7 items-center rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-[10.5px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer"
            >
              Preview
            </button>
          )}
          <Button
            type="button"
            size="sm"
            variant="secondary"
            loading={downloading}
            onClick={() => void handleDownload()}
            icon={<DownloadSimple size={11} weight="bold" />}
            className="h-7 px-2 text-[10.5px]"
          >
            Download
          </Button>
          <button
            type="button"
            onClick={() => void handleCopy()}
            aria-label="Copy artifact link"
            className="inline-flex h-7 items-center rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-[10.5px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] cursor-pointer"
          >
            {copied ? <Check size={11} className="text-[var(--rl-green)]" /> : <Copy size={11} />}
          </button>
        </div>
      </div>
      {actionError && (
        <div role="alert" className="text-[11px] font-medium text-[var(--rl-red)]">
          {actionError}
        </div>
      )}
    </div>
  );
}
