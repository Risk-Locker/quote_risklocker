"use client";

import { useRef, useState } from "react";
import { CloudArrowUp, Lightning, X } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";

interface BulkUploadDropzoneProps {
  uploading: boolean;
  uploadDone: number;
  uploadTotal: number;
  onUploadBatch: (files: File[], label: string, archiveFastMode: boolean) => Promise<void>;
}

export function BulkUploadDropzone({
  uploading,
  uploadDone,
  uploadTotal,
  onUploadBatch,
}: BulkUploadDropzoneProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [label, setLabel] = useState("");
  const [archiveFastMode, setArchiveFastMode] = useState(true);
  const [queuedFiles, setQueuedFiles] = useState<File[]>([]);

  function acceptFiles(fileList: FileList | null) {
    if (!fileList || fileList.length === 0) return;
    const pdfs = Array.from(fileList).filter(
      (f) => f.type === "application/pdf" || f.name.toLowerCase().endsWith(".pdf"),
    );
    if (pdfs.length === 0) return;
    setQueuedFiles((prev) => {
      const seen = new Set(prev.map((p) => `${p.name}:${p.size}:${p.lastModified}`));
      const next = [...prev];
      for (const f of pdfs) {
        const key = `${f.name}:${f.size}:${f.lastModified}`;
        if (!seen.has(key)) {
          seen.add(key);
          next.push(f);
        }
      }
      return next;
    });
  }

  function removeQueuedFile(index: number) {
    setQueuedFiles((prev) => prev.filter((_, idx) => idx !== index));
  }

  async function handleStart() {
    if (queuedFiles.length === 0 || uploading) return;
    const toSend = [...queuedFiles];
    const cleanLabel = label.trim() || `Policy Upload (${toSend.length} PDF${toSend.length === 1 ? "" : "s"})`;
    setQueuedFiles([]);
    await onUploadBatch(toSend, cleanLabel, archiveFastMode);
    setLabel("");
  }

  const pct = uploadTotal > 0 ? Math.min(100, Math.round((uploadDone / uploadTotal) * 100)) : 0;

  return (
    <div className="rounded-[var(--rl-radius)] border border-[#d8dae0] bg-white p-4 space-y-3.5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="space-y-1 flex-1 min-w-[220px]">
          <label htmlFor="nm-intake-label" className="text-[11px] font-bold uppercase tracking-wider text-[#64748b]">
            Upload Name (Optional)
          </label>
          <Input
            id="nm-intake-label"
            value={label}
            onChange={(e) => setLabel(e.target.value)}
            placeholder="e.g. BCB Heights Policies 2022–2026"
            className="h-9 border-[#d8dae0] text-[12.5px]"
            disabled={uploading}
          />
        </div>

        <label className="flex items-start gap-2 rounded-[var(--rl-radius-sm)] border border-[#d8dae0] bg-[#f8f9fb] px-3 py-2 cursor-pointer max-w-md">
          <input
            type="checkbox"
            checked={archiveFastMode}
            onChange={(e) => setArchiveFastMode(e.target.checked)}
            disabled={uploading}
            className="mt-0.5 h-3.5 w-3.5 accent-[#111318] cursor-pointer"
          />
          <div className="text-[11.5px] leading-snug">
            <div className="font-bold text-[#111318] inline-flex items-center gap-1">
              <Lightning size={12} weight="fill" className="text-[#ed1c24]" />
              Fast Mode for Past-Year Policies
            </div>
            <div className="text-[#64748b]">
              Reads a quick summary for expired past policies to save time and AI quota. Active renewals always get the full check.
            </div>
          </div>
        </label>
      </div>

      <input
        ref={inputRef}
        type="file"
        multiple
        accept="application/pdf,.pdf"
        className="hidden"
        onChange={(e) => {
          acceptFiles(e.target.files);
          e.target.value = "";
        }}
      />

      <div
        onDragOver={(e) => {
          e.preventDefault();
          if (!uploading) setDragActive(true);
        }}
        onDragLeave={() => setDragActive(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragActive(false);
          if (!uploading) acceptFiles(e.dataTransfer.files);
        }}
        onClick={() => !uploading && inputRef.current?.click()}
        className={`rounded-[var(--rl-radius-sm)] border border-dashed px-5 py-6 text-center transition-colors cursor-pointer ${
          dragActive
            ? "border-[#ed1c24] bg-[var(--rl-red-light)]/60"
            : "border-[#cbd5e1] bg-[#f8f9fb] hover:border-[#111318]"
        }`}
      >
        <div className="flex flex-col items-center gap-2">
          {uploading ? (
            <Spinner size={24} className="text-[#ed1c24]" />
          ) : (
            <CloudArrowUp size={28} weight="bold" className="text-[#111318]" />
          )}
          <div className="text-[14px] font-bold text-[#111318]">
            {uploading
              ? `Uploaded ${uploadDone} of ${uploadTotal} PDFs (${pct}%)…`
              : "Drop policy PDFs here — or click to pick files"}
          </div>
          <p className="text-[12px] text-[#64748b] max-w-xl">
            Upload 1 policy or a whole folder of mixed PDFs. We read every file, skip duplicates, and show you the proposed ledger entries to review and confirm before saving.
          </p>
        </div>

        {uploading && uploadTotal > 0 && (
          <div className="mt-4 max-w-md mx-auto h-2 rounded-full bg-[#e2e4ea] overflow-hidden">
            <div className="h-full bg-[#111318] transition-all duration-200" style={{ width: `${pct}%` }} />
          </div>
        )}
      </div>

      {queuedFiles.length > 0 && !uploading && (
        <div className="rounded-[var(--rl-radius-sm)] border border-[#d8dae0] bg-[#f4f5f7] p-3 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-[12.5px] font-semibold text-[#111318]">
              {queuedFiles.length} PDF{queuedFiles.length === 1 ? "" : "s"} selected and ready to read.
            </div>
            <div className="flex items-center gap-2">
              <Button type="button" variant="secondary" size="sm" onClick={() => setQueuedFiles([])}>
                Clear All
              </Button>
              <Button type="button" variant="primary" size="sm" onClick={() => void handleStart()}>
                Upload &amp; Read PDFs
              </Button>
            </div>
          </div>
          <div className="flex flex-wrap gap-1.5 max-h-32 overflow-y-auto">
            {queuedFiles.map((f, idx) => (
              <span
                key={`${f.name}:${f.size}:${f.lastModified}`}
                className="inline-flex items-center gap-1.5 rounded-[4px] border border-[#d8dae0] bg-white px-2 py-1 text-[11px] font-medium text-[#111318]"
              >
                <span className="max-w-[220px] truncate" title={f.name}>{f.name}</span>
                <button
                  type="button"
                  onClick={() => removeQueuedFile(idx)}
                  aria-label={`Remove ${f.name}`}
                  title={`Remove ${f.name}`}
                  className="text-[#64748b] hover:text-[#ed1c24] cursor-pointer"
                >
                  <X size={11} weight="bold" />
                </button>
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
