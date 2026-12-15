"use client";

import React, { useState } from "react";
import { ArrowSquareOut, Check, Copy, DownloadSimple, FilePdf } from "@phosphor-icons/react";
import { triggerArtifactDownload } from "./CopilotArtifactCard";

export interface SharedVerifiedPdfLink {
  label: string;
  href: string;
  download_href?: string;
  slot?: string;
}

export function CopilotVerifiedLinkList({ links }: { links: SharedVerifiedPdfLink[] }) {
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  if (!links || links.length === 0) return null;

  async function handleCopy(key: string, href: string) {
    setErrMsg(null);
    const abs = typeof window !== "undefined" && href.startsWith("/") ? `${window.location.origin}${href}` : href;
    try {
      await navigator.clipboard.writeText(abs);
      setCopiedKey(key);
      window.setTimeout(() => setCopiedKey((p) => (p === key ? null : p)), 1500);
    } catch {
      setErrMsg("Could not copy PDF link.");
    }
  }

  async function handleDownload(url: string, filename: string) {
    setErrMsg(null);
    try {
      await triggerArtifactDownload(url, filename);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Download failed.");
    }
  }

  return (
    <div className="pt-2 border-t border-[var(--rl-border)]/70 flex flex-col gap-1.5">
      {links.map((lnk, idx) => (
        <div
          key={`${lnk.href}-${idx}`}
          className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--rl-border)] bg-[var(--rl-bg)]/50 px-2.5 py-1.5 text-[11.5px]"
        >
          <div className="flex items-center gap-1.5 min-w-0">
            <FilePdf size={15} weight="fill" className="text-[var(--rl-red)] shrink-0" />
            <span className="font-semibold truncate">{lnk.label}</span>
          </div>
          <div className="flex items-center gap-1 shrink-0">
            <a
              href={lnk.href}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 rounded border border-[var(--rl-border)] bg-white px-2 py-0.5 text-[10.5px] font-semibold hover:border-[var(--rl-black)]"
            >
              <ArrowSquareOut size={11} weight="bold" /> Open Tab
            </a>
            <button
              type="button"
              onClick={() => void handleDownload(lnk.download_href || lnk.href, `${lnk.slot || "policy"}.pdf`)}
              className="inline-flex items-center gap-1 rounded border border-[var(--rl-border)] bg-white px-2 py-0.5 text-[10.5px] font-semibold hover:border-[var(--rl-black)] cursor-pointer"
            >
              <DownloadSimple size={11} weight="bold" /> Download
            </button>
            <button
              type="button"
              aria-label="Copy PDF link"
              onClick={() => void handleCopy(`lnk-${idx}`, lnk.href)}
              className="inline-flex items-center gap-1 rounded border border-[var(--rl-border)] bg-white px-2 py-0.5 text-[10.5px] font-semibold cursor-pointer"
            >
              {copiedKey === `lnk-${idx}` ? <Check size={11} className="text-[var(--rl-green)]" /> : <Copy size={11} />}
            </button>
          </div>
        </div>
      ))}
      {errMsg && (
        <div role="alert" className="text-[11px] text-[var(--rl-red)]">
          {errMsg}
        </div>
      )}
    </div>
  );
}
