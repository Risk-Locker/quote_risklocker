"use client";

import React, { useState } from "react";
import {
  Check,
  Code,
  Copy,
  DownloadSimple,
  FileArchive,
  FileDoc,
  FilePdf,
  FilePpt,
  FileText,
  FileXls,
  Image as ImageIcon,
  PresentationChart,
  X,
} from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { API_BASE } from "@/lib/api";
import type { CopilotArtifact } from "./types";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function artifactIcon(kind: string, size = 16) {
  switch ((kind || "").toLowerCase()) {
    case "xlsx":
    case "csv":
      return <FileXls size={size} weight="fill" />;
    case "docx":
      return <FileDoc size={size} weight="fill" />;
    case "pptx":
      return <FilePpt size={size} weight="fill" />;
    case "pdf":
      return <FilePdf size={size} weight="fill" />;
    case "zip":
      return <FileArchive size={size} weight="fill" />;
    case "png":
    case "svg":
      return <ImageIcon size={size} weight="fill" />;
    case "html":
      return <PresentationChart size={size} weight="fill" />;
    case "json":
      return <Code size={size} weight="bold" />;
    default:
      return <FileText size={size} weight="fill" />;
  }
}

export function CopilotArtifactPane({
  artifact,
  onClose,
}: {
  artifact: CopilotArtifact;
  onClose: () => void;
}) {
  const [downloading, setDownloading] = useState(false);
  const [dlError, setDlError] = useState<string | null>(null);
  const [copiedText, setCopiedText] = useState(false);

  const kind = (artifact.kind || "xlsx").toLowerCase();
  const preview = artifact.preview || {};
  const columns = preview.columns || [];
  const rows = preview.rows || [];
  const totals = preview.totals || {};
  const previewUrl =
    preview.preview_url || `/api/copilot/artifacts/${artifact.id}/preview`;

  async function handleDownload() {
    setDownloading(true);
    setDlError(null);
    try {
      const url = artifact.download_url.startsWith("/api/")
        ? artifact.download_url
        : `${API_BASE}${artifact.download_url}`;
      const res = await fetch(url, { credentials: "include" });
      if (!res.ok) {
        throw new Error(`Download failed (${res.status})`);
      }
      const blob = await res.blob();
      const objUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = objUrl;
      a.download = artifact.filename || `risklocker_artifact.${kind}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(objUrl);
    } catch (err) {
      setDlError(err instanceof Error ? err.message : "Could not download file.");
    } finally {
      setDownloading(false);
    }
  }

  return (
    <div className="flex h-full flex-col border-l border-[var(--rl-border)] bg-white">
      <div className="p-3 border-b border-[var(--rl-border)] flex items-center justify-between gap-2 bg-neutral-50/70">
        <div className="flex items-center gap-2 min-w-0">
          <div className="size-7 rounded-[var(--rl-radius-sm)] bg-[var(--rl-black)] text-white grid place-items-center shrink-0">
            {artifactIcon(kind, 16)}
          </div>
          <div className="min-w-0">
            <div className="text-xs font-bold text-[var(--rl-text-strong)] truncate">{artifact.filename}</div>
            <div className="text-[10px] text-[var(--rl-text-muted)] font-mono">
              {kind.toUpperCase()}
              {artifact.row_count > 0 ? ` · ${artifact.row_count.toLocaleString()} items` : ""} ·{" "}
              {formatBytes(artifact.size_bytes)}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          <Button
            type="button"
            size="sm"
            onClick={handleDownload}
            loading={downloading}
            icon={<DownloadSimple size={13} weight="bold" />}
            className="h-7 text-[11px]"
          >
            Download .{kind}
          </Button>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded hover:bg-neutral-200 text-[var(--rl-text-muted)] cursor-pointer"
            aria-label="Close artifact preview"
          >
            <X size={14} weight="bold" />
          </button>
        </div>
      </div>

      {dlError && (
        <div role="alert" className="m-2 rounded bg-rose-50 border border-rose-200 px-2.5 py-1.5 text-[11px] text-rose-700">
          {dlError}
        </div>
      )}

      {Object.keys(totals).length > 0 && (
        <div className="px-3 py-2 border-b border-[var(--rl-border)] bg-emerald-50/50 flex flex-wrap gap-2">
          {Object.entries(totals).map(([col, sumVal]) => (
            <Badge key={col} variant="success" className="text-[10px] font-mono">
              SUM {col}: RM{" "}
              {Number(sumVal).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
            </Badge>
          ))}
        </div>
      )}

      <div className="flex-1 overflow-auto p-3">
        {(kind === "png" || kind === "svg") && (
          <div className="flex flex-col items-center justify-center rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-neutral-50 p-3">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={previewUrl} alt={artifact.filename} className="max-w-full h-auto rounded" />
          </div>
        )}

        {kind === "html" && (
          <iframe
            src={previewUrl}
            title={artifact.filename}
            sandbox="allow-scripts"
            className="w-full h-full min-h-[420px] rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white"
          />
        )}

        {kind === "pdf" && (
          <iframe
            src={previewUrl}
            title={artifact.filename}
            className="w-full h-full min-h-[460px] rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white"
          />
        )}

        {(kind === "xlsx" || kind === "csv") && columns.length > 0 && (
          <>
            <div className="text-[10px] text-[var(--rl-text-muted)] mb-2">
              Showing first {rows.length} of {artifact.row_count.toLocaleString()} rows (full dataset in download).
            </div>
            <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] overflow-x-auto">
              <table className="w-full text-left text-[11px] border-collapse">
                <thead className="bg-neutral-50 border-b border-[var(--rl-border)]">
                  <tr>
                    {columns.map((c) => (
                      <th key={c} className="px-2.5 py-1.5 font-semibold text-[var(--rl-text-strong)] whitespace-nowrap">
                        {c.replace(/_/g, " ")}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-neutral-100">
                  {rows.map((r, rIdx) => (
                    <tr key={rIdx} className="hover:bg-neutral-50/70">
                      {columns.map((c) => (
                        <td key={c} className="px-2.5 py-1.5 text-[var(--rl-text)] whitespace-nowrap">
                          {r[c] === null || r[c] === undefined ? "—" : String(r[c])}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}

        {typeof preview.text_preview === "string" && (
          <div className="flex flex-col gap-2">
            <div className="flex items-center justify-between">
              <span className="text-[10px] text-[var(--rl-text-muted)]">
                {preview.truncated ? "Preview truncated — download for full file." : "Full content preview"}
              </span>
              <button
                type="button"
                onClick={() => {
                  navigator.clipboard.writeText(preview.text_preview || "");
                  setCopiedText(true);
                  setTimeout(() => setCopiedText(false), 1500);
                }}
                className="inline-flex items-center gap-1 text-[11px] font-semibold text-[var(--rl-text-strong)] hover:underline cursor-pointer"
              >
                {copiedText ? <Check size={12} className="text-emerald-600" /> : <Copy size={12} />}
                {copiedText ? "Copied" : "Copy"}
              </button>
            </div>
            <pre className="rounded-[var(--rl-radius-sm)] bg-neutral-900 p-3 font-mono text-[11px] text-neutral-100 overflow-x-auto whitespace-pre-wrap">
              {preview.text_preview}
            </pre>
          </div>
        )}

        {kind === "zip" && Array.isArray(preview.entries) && (
          <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] overflow-hidden">
            <table className="w-full text-left text-[11px] border-collapse">
              <thead className="bg-neutral-50 border-b border-[var(--rl-border)]">
                <tr>
                  <th className="px-2.5 py-1.5 font-semibold text-[var(--rl-text-strong)]">Archived File</th>
                  <th className="px-2.5 py-1.5 font-semibold text-[var(--rl-text-strong)] text-right">Size</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-neutral-100">
                {preview.entries.map((ent, idx) => (
                  <tr key={idx}>
                    <td className="px-2.5 py-1.5 font-mono text-[var(--rl-text)] break-all">{ent.name}</td>
                    <td className="px-2.5 py-1.5 font-mono text-right text-[var(--rl-text-muted)]">
                      {formatBytes(ent.size)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {kind === "docx" && Array.isArray(preview.paragraphs) && (
          <div className="flex flex-col gap-2 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] p-3 bg-neutral-50/40">
            <div className="text-[10px] font-mono text-[var(--rl-text-muted)]">
              Word Document Outline ({preview.table_count ?? 0} table(s))
            </div>
            {preview.paragraphs.map((p, idx) => (
              <p key={idx} className="text-xs text-[var(--rl-text)] leading-relaxed">
                {p}
              </p>
            ))}
          </div>
        )}

        {kind === "pptx" && Array.isArray(preview.slides) && (
          <div className="flex flex-col gap-2.5">
            {preview.slides.map((sl) => (
              <div
                key={sl.index}
                className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-neutral-50/60 p-3"
              >
                <div className="text-[10px] font-mono text-[var(--rl-text-muted)]">Slide {sl.index}</div>
                <div className="text-xs font-bold text-[var(--rl-text-strong)] mt-0.5">{sl.title}</div>
                {sl.lines.length > 0 && (
                  <ul className="mt-1.5 ml-4 list-disc text-[11px] text-[var(--rl-text)] space-y-0.5">
                    {sl.lines.map((ln, lIdx) => (
                      <li key={lIdx}>{ln}</li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
