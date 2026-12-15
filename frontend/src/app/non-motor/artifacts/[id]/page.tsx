"use client";

import { useParams } from "next/navigation";
import { AppShell } from "@/components/app-shell";
import { ArrowSquareOut, DownloadSimple } from "@phosphor-icons/react";
import { API_BASE } from "@/lib/api";

export default function NonMotorArtifactReaderPage() {
  const params = useParams();
  const artifactId = String(params?.id || "");
  const previewUrl = `${API_BASE}/non-motor/copilot/artifacts/${encodeURIComponent(artifactId)}/preview`;
  const downloadUrl = `${API_BASE}/non-motor/copilot/artifacts/${encodeURIComponent(artifactId)}/download`;

  return (
    <AppShell>
      <div className="space-y-3 h-[calc(100vh-104px)] flex flex-col">
        <div className="flex items-center justify-between gap-2 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] px-4 py-2.5">
          <span className="font-mono text-[12.5px] font-bold text-[var(--rl-text-strong)]">
            Document Viewer · {artifactId.slice(0, 8)}
          </span>
          <div className="flex items-center gap-2">
            <a
              href={previewUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-3 py-1.5 text-[12px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]"
            >
              <ArrowSquareOut size={14} weight="bold" />
              Open Raw View
            </a>
            <a
              href={downloadUrl}
              className="inline-flex items-center gap-1.5 rounded-[var(--rl-radius-sm)] bg-[var(--rl-black)] px-3 py-1.5 text-[12px] font-semibold text-white hover:opacity-90"
            >
              <DownloadSimple size={14} weight="bold" />
              Download
            </a>
          </div>
        </div>
        <iframe
          src={previewUrl}
          title={`Artifact ${artifactId}`}
          className="flex-1 w-full rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white"
        />
      </div>
    </AppShell>
  );
}
