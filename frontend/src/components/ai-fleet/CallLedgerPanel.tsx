"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import type { Route } from "next";
import { MagnifyingGlass } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import type { SelectedTimeWindow } from "./MountainTelemetryChart";

export interface CallLogItem {
  id: string;
  timestamp: string;
  iso_timestamp?: string | null;
  account_id: string;
  account_label: string;
  api_key_masked: string;
  model: string;
  endpoint_slot?: string | null;
  purpose: string;
  purpose_raw: string;
  status_code: number;
  is_success: boolean;
  prompt_tokens: number;
  candidate_tokens: number;
  total_tokens: number;
  latency_ms: number;
  error_message?: string | null;
  local_date: string;
  job_id?: string | null;
  upload_run_id?: string | null;
  filename?: string | null;
  session_id?: string | null;
}

interface CallLogsResponse {
  items: CallLogItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  status_counts: {
    all: number;
    errors: number;
    code_503: number;
    code_504: number;
    code_429: number;
    code_200: number;
  };
}

type StatusFilter = "all" | "errors" | "503" | "504" | "429" | "200";

function buildPageNumbers(current: number, totalPages: number): Array<number | "..."> {
  if (totalPages <= 7) {
    return Array.from({ length: totalPages }, (_, i) => i + 1);
  }
  const pages: Array<number | "..."> = [1];
  if (current > 3) pages.push("...");
  const start = Math.max(2, current - 1);
  const end = Math.min(totalPages - 1, current + 1);
  for (let p = start; p <= end; p++) pages.push(p);
  if (current < totalPages - 2) pages.push("...");
  pages.push(totalPages);
  return pages;
}

export function CallLedgerPanel({
  refreshNonce = 0,
  activeWindow,
  onClearWindow,
  modelOptions,
}: {
  refreshNonce?: number;
  activeWindow: SelectedTimeWindow | null;
  onClearWindow: () => void;
  modelOptions: string[];
}) {
  const [status, setStatus] = useState<StatusFilter>("all");
  const [modelFilter, setModelFilter] = useState<string>("all");
  const [searchInput, setSearchInput] = useState<string>("");
  const [debouncedQuery, setDebouncedQuery] = useState<string>("");
  const [page, setPage] = useState<number>(1);
  const [pageSize, setPageSize] = useState<number>(50);
  const [data, setData] = useState<CallLogsResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string>("");
  const [selectedLog, setSelectedLog] = useState<CallLogItem | null>(null);

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedQuery(searchInput.trim());
      setPage(1);
    }, 250);
    return () => clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    if (activeWindow) {
      if (
        activeWindow.status &&
        ["all", "errors", "503", "504", "429", "200"].includes(activeWindow.status)
      ) {
        setStatus(activeWindow.status as StatusFilter);
      }
      setPage(1);
    }
  }, [activeWindow]);

  const fetchLogs = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams({
        page: String(page),
        page_size: String(pageSize),
        status,
      });
      if (modelFilter !== "all") params.set("model", modelFilter);
      if (debouncedQuery) params.set("q", debouncedQuery);
      if (activeWindow?.fromIso) params.set("from_iso", activeWindow.fromIso);
      if (activeWindow?.toIso) params.set("to_iso", activeWindow.toIso);

      const res = await api<CallLogsResponse>(`/settings/gemini/call-logs?${params.toString()}`);
      if (res) {
        setData(res);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load call logs.");
    } finally {
      setLoading(false);
    }
  }, [page, pageSize, status, modelFilter, debouncedQuery, activeWindow]);

  useEffect(() => {
    fetchLogs();
  }, [fetchLogs, refreshNonce]);

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const totalPages = data?.total_pages ?? 1;
  const counts = data?.status_counts;

  const pageNumbers = useMemo(() => buildPageNumbers(page, totalPages), [page, totalPages]);

  const startRow = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const endRow = Math.min(page * pageSize, total);

  const statusTabs: Array<{ id: StatusFilter; label: string; count?: number; mono?: boolean }> = [
    { id: "all", label: "All", count: counts?.all },
    { id: "errors", label: "Errors", count: counts?.errors },
    { id: "503", label: "503", count: counts?.code_503, mono: true },
    { id: "504", label: "504", count: counts?.code_504, mono: true },
    { id: "429", label: "429", count: counts?.code_429, mono: true },
    { id: "200", label: "200", count: counts?.code_200, mono: true },
  ];

  return (
    <div className={selectedLog ? "grid grid-cols-1 xl:grid-cols-12 gap-5 items-start" : "grid grid-cols-1 gap-5"}>
      {/* Ledger Table */}
      <div className={`${selectedLog ? "xl:col-span-8" : ""} rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] min-w-0`}>
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 border-b border-[var(--rl-border)]">
          <div className="flex flex-wrap items-center gap-3">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--rl-text-strong)]">
              Call &amp; Extraction Ledger
            </h2>
            <span className="font-mono tabular-nums text-xs text-[var(--rl-text-muted)]">
              {total.toLocaleString()} matched
            </span>
            {activeWindow ? (
              <button
                type="button"
                onClick={onClearWindow}
                className="font-mono text-xs px-2 py-0.5 border border-[var(--rl-black)] rounded-[4px] cursor-pointer"
              >
                Window: {activeWindow.label} ×
              </button>
            ) : null}
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <div className="flex items-center border border-[var(--rl-border)] rounded-[var(--rl-radius-sm)] p-0.5 overflow-x-auto">
              {statusTabs.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => {
                    setStatus(t.id);
                    setPage(1);
                  }}
                  className={`px-2 py-0.5 rounded-[4px] cursor-pointer whitespace-nowrap transition-colors ${
                    t.mono ? "font-mono tabular-nums" : ""
                  } ${
                    status === t.id
                      ? "bg-[var(--rl-black)] text-white"
                      : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                  }`}
                >
                  {t.label}
                  {typeof t.count === "number" ? ` (${t.count})` : ""}
                </button>
              ))}
            </div>

            <select
              value={modelFilter}
              onChange={(e) => {
                setModelFilter(e.target.value);
                setPage(1);
              }}
              aria-label="Filter by model"
              className="border border-[var(--rl-border)] bg-[var(--rl-surface)] text-[var(--rl-text-strong)] rounded-[var(--rl-radius-sm)] px-2 py-1 text-xs font-mono cursor-pointer"
            >
              <option value="all">All models</option>
              {modelOptions.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>

            <div className="relative">
              <MagnifyingGlass
                size={13}
                className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]"
              />
              <input
                type="text"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="Filter file, key, error..."
                className="border border-[var(--rl-border)] bg-[var(--rl-surface)] text-[var(--rl-text-strong)] placeholder-[var(--rl-text-muted)] rounded-[var(--rl-radius-sm)] pl-7 pr-2.5 py-1 text-xs w-44 focus:outline-none focus:border-[var(--rl-black)]"
              />
            </div>
          </div>
        </div>

        {error ? (
          <div className="m-4 rounded-[var(--rl-radius-sm)] border border-[var(--rl-red)] px-3 py-2 text-xs text-[var(--rl-red)]">
            {error}
          </div>
        ) : null}

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-muted)] uppercase tracking-wider">
                <th className="py-2 px-3 font-medium">Time (MYT)</th>
                <th className="py-2 px-3 font-medium">Status</th>
                <th className="py-2 px-3 font-medium">Workload &amp; Document / Error</th>
                <th className="py-2 px-3 font-medium">Model</th>
                <th className="py-2 px-3 font-medium">Account</th>
                <th className="py-2 px-3 font-medium text-right">Tokens</th>
                <th className="py-2 px-3 font-medium text-right">Latency</th>
                <th className="py-2 px-3 font-medium text-right">Inspect</th>
              </tr>
            </thead>
            <tbody className={`divide-y divide-[var(--rl-border)] transition-opacity ${loading && items.length > 0 ? "opacity-60" : "opacity-100"}`}>
              {loading && items.length === 0 ? (
                <tr>
                  <td colSpan={8} className="py-8 text-center text-[var(--rl-text-muted)]">
                    Loading call logs...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={8} className="py-8 text-center text-[var(--rl-text-muted)]">
                    No API calls match the active filter.
                  </td>
                </tr>
              ) : (
                items.map((log) => {
                  const isErr = !log.is_success;
                  const isSelected = selectedLog?.id === log.id;
                  return (
                    <tr
                      key={log.id}
                      onClick={() => setSelectedLog(log)}
                      className={`cursor-pointer transition-colors hover:bg-[var(--rl-bg)] ${
                        isSelected ? "bg-[var(--rl-bg)]" : ""
                      }`}
                    >
                      <td className="py-2.5 px-3 font-mono tabular-nums whitespace-nowrap text-[var(--rl-text-muted)]">
                        {log.timestamp}
                      </td>
                      <td className="py-2.5 px-3 font-mono tabular-nums whitespace-nowrap">
                        <span
                          className={`inline-flex items-center gap-1.5 ${
                            isErr ? "text-[var(--rl-red)] font-semibold" : "text-[var(--rl-text-strong)]"
                          }`}
                        >
                          <span
                            className={`w-1.5 h-1.5 rounded-full ${
                              isErr ? "bg-[var(--rl-red)]" : "bg-[var(--rl-black)] opacity-45"
                            }`}
                          />
                          {log.status_code || "ERR"}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 min-w-[220px]">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="font-medium text-[var(--rl-text-strong)]">{log.purpose}</span>
                          {log.filename ? (
                            <span className="font-mono text-[var(--rl-text-muted)] truncate max-w-[220px]">
                              · {log.filename}
                            </span>
                          ) : null}
                        </div>
                        {isErr && log.error_message ? (
                          <div className="font-mono text-[var(--rl-red)] text-xs mt-0.5 truncate max-w-md">
                            {log.error_message}
                          </div>
                        ) : null}
                      </td>
                      <td className="py-2.5 px-3 font-mono whitespace-nowrap text-[var(--rl-text-muted)]">
                        {log.model.replace("gemini-", "")}
                      </td>
                      <td className="py-2.5 px-3 font-mono whitespace-nowrap text-[var(--rl-text-strong)]">
                        {log.account_label || log.account_id}
                      </td>
                      <td className="py-2.5 px-3 font-mono tabular-nums text-right whitespace-nowrap text-[var(--rl-text-strong)]">
                        {log.total_tokens.toLocaleString()}
                      </td>
                      <td className="py-2.5 px-3 font-mono tabular-nums text-right whitespace-nowrap text-[var(--rl-text-muted)]">
                        {log.latency_ms.toLocaleString()}ms
                      </td>
                      <td className="py-2.5 px-3 text-right whitespace-nowrap">
                        <span className="underline text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]">
                          {log.session_id ? "Open →" : "Detail"}
                        </span>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        {/* Server Pagination Footer */}
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 border-t border-[var(--rl-border)] bg-[var(--rl-bg)] text-xs">
          <div className="flex flex-wrap items-center gap-3">
            <span className="font-mono tabular-nums text-[var(--rl-text-muted)]">
              {total === 0
                ? "Showing 0 of 0"
                : `Showing ${startRow.toLocaleString()}–${endRow.toLocaleString()} of ${total.toLocaleString()}`}
            </span>
            <label className="flex items-center gap-1.5 text-[var(--rl-text-muted)]">
              <span>Rows:</span>
              <select
                value={pageSize}
                onChange={(e) => {
                  setPageSize(Number(e.target.value));
                  setPage(1);
                }}
                aria-label="Rows per page"
                className="border border-[var(--rl-border)] bg-[var(--rl-surface)] text-[var(--rl-text-strong)] rounded-[4px] px-1.5 py-0.5 font-mono text-xs cursor-pointer"
              >
                <option value={25}>25</option>
                <option value={50}>50</option>
                <option value={100}>100</option>
                <option value={200}>200</option>
              </select>
            </label>
          </div>

          <div className="flex items-center gap-1 font-mono tabular-nums">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="px-2 py-1 border border-[var(--rl-border)] bg-[var(--rl-surface)] rounded-[4px] disabled:opacity-40 hover:border-[var(--rl-black)] cursor-pointer disabled:cursor-not-allowed"
            >
              Prev
            </button>
            {pageNumbers.map((pn, idx) =>
              pn === "..." ? (
                <span key={`el-${idx}`} className="px-1.5 text-[var(--rl-text-muted)]">
                  ...
                </span>
              ) : (
                <button
                  key={pn}
                  type="button"
                  onClick={() => setPage(pn)}
                  className={`px-2.5 py-1 border rounded-[4px] cursor-pointer ${
                    pn === page
                      ? "bg-[var(--rl-black)] text-white border-[var(--rl-black)]"
                      : "bg-[var(--rl-surface)] border-[var(--rl-border)] hover:border-[var(--rl-black)]"
                  }`}
                >
                  {pn}
                </button>
              )
            )}
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="px-2 py-1 border border-[var(--rl-border)] bg-[var(--rl-surface)] rounded-[4px] disabled:opacity-40 hover:border-[var(--rl-black)] cursor-pointer disabled:cursor-not-allowed"
            >
              Next
            </button>
          </div>
        </div>
      </div>

      {/* Right-Hand Call & Extraction Inspector */}
      {selectedLog ? (
        <div className="xl:col-span-4 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] min-w-0">
          <div className="flex items-center justify-between px-4 py-3 border-b border-[var(--rl-border)]">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--rl-text-strong)]">
              Call &amp; Extraction Inspector
            </h3>
            <button
              type="button"
              onClick={() => setSelectedLog(null)}
              className="text-xs text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer"
            >
              Close ×
            </button>
          </div>

          <div className="p-4 text-xs space-y-4">
            <div className="flex items-start justify-between gap-3 pb-3 border-b border-[var(--rl-border)]">
              <div>
                <div className="font-semibold text-sm text-[var(--rl-text-strong)]">{selectedLog.purpose}</div>
                <div className="font-mono text-[var(--rl-text-muted)] mt-0.5">{selectedLog.timestamp} MYT</div>
              </div>
              <span
                className={`font-mono font-semibold shrink-0 ${
                  selectedLog.is_success ? "text-[var(--rl-text-strong)]" : "text-[var(--rl-red)]"
                }`}
              >
                HTTP {selectedLog.status_code || "ERR"}
              </span>
            </div>

            {!selectedLog.is_success ? (
              <div className="border border-[var(--rl-red)] rounded-[var(--rl-radius-sm)] p-3">
                <div className="font-mono text-xs font-semibold text-[var(--rl-red)] uppercase mb-1">
                  Upstream Diagnostic
                </div>
                <div className="font-mono text-xs text-[var(--rl-text-strong)] leading-relaxed break-words">
                  {selectedLog.error_message || `HTTP ${selectedLog.status_code || "ERR"} (no error body recorded)`}
                </div>
              </div>
            ) : null}

            <dl className="grid grid-cols-2 gap-y-3 gap-x-4 font-mono tabular-nums text-xs">
              <div>
                <dt className="text-[var(--rl-text-muted)] font-sans">Account / Key</dt>
                <dd className="mt-0.5 text-[var(--rl-text-strong)] break-all">
                  {selectedLog.account_label} ({selectedLog.api_key_masked})
                </dd>
              </div>
              <div>
                <dt className="text-[var(--rl-text-muted)] font-sans">Model</dt>
                <dd className="mt-0.5 text-[var(--rl-text-strong)] break-all">{selectedLog.model}</dd>
              </div>
              <div>
                <dt className="text-[var(--rl-text-muted)] font-sans">Tokens (In / Out)</dt>
                <dd className="mt-0.5 text-[var(--rl-text-strong)]">
                  {selectedLog.prompt_tokens.toLocaleString()} / {selectedLog.candidate_tokens.toLocaleString()}
                </dd>
              </div>
              <div>
                <dt className="text-[var(--rl-text-muted)] font-sans">Latency</dt>
                <dd className="mt-0.5 text-[var(--rl-text-strong)]">
                  {selectedLog.latency_ms.toLocaleString()} ms
                </dd>
              </div>
              <div>
                <dt className="text-[var(--rl-text-muted)] font-sans">PT Cycle Date</dt>
                <dd className="mt-0.5 text-[var(--rl-text-strong)]">{selectedLog.local_date}</dd>
              </div>
              <div>
                <dt className="text-[var(--rl-text-muted)] font-sans">Slot</dt>
                <dd className="mt-0.5 text-[var(--rl-text-strong)] break-all">
                  {selectedLog.endpoint_slot || "—"}
                </dd>
              </div>
            </dl>

            {(selectedLog.filename || selectedLog.session_id || selectedLog.upload_run_id) ? (
              <div className="pt-3 border-t border-[var(--rl-border)] space-y-2.5">
                <div className="text-[var(--rl-text-muted)]">Linked Extraction</div>
                {selectedLog.filename ? (
                  <div className="font-mono text-xs text-[var(--rl-text-strong)] break-all">
                    {selectedLog.filename}
                  </div>
                ) : null}
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  {selectedLog.session_id ? (
                    <Link
                      href={`/sessions/${selectedLog.session_id}` as Route}
                      className="inline-flex items-center px-3 py-1.5 text-xs font-semibold bg-[var(--rl-black)] text-white rounded-[var(--rl-radius-sm)] hover:opacity-90"
                    >
                      Open Session →
                    </Link>
                  ) : null}
                  {selectedLog.upload_run_id ? (
                    <Link
                      href={"/upload/fleet" as Route}
                      className="inline-flex items-center px-3 py-1.5 text-xs font-medium border border-[var(--rl-border)] text-[var(--rl-text-strong)] rounded-[var(--rl-radius-sm)] hover:border-[var(--rl-black)]"
                    >
                      View Fleet Queue
                    </Link>
                  ) : null}
                </div>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}
    </div>
  );
}
