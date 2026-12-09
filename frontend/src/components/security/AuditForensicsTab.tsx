"use client";

import { useState } from "react";
import { CaretDown, CaretRight, MagnifyingGlass } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { formatMalaysiaDateTime } from "@/lib/date-format";
import type { SecurityAuditEventItem } from "./types";

type AuditCategory = "all" | "auth" | "mutations" | "admin";

type AuditForensicsTabProps = {
  events: SecurityAuditEventItem[];
  total: number;
  category: AuditCategory;
  onCategoryChange: (cat: AuditCategory) => void;
  searchQuery: string;
  onSearchQueryChange: (q: string) => void;
  offset: number;
  limit: number;
  onPageChange: (nextOffset: number) => void;
  loading: boolean;
};

function actionBadgeVariant(action: string): "success" | "warning" | "danger" | "info" | "default" {
  if (
    action === "login_failed" ||
    action.includes("blocked") ||
    action.includes("otp_failed") ||
    action.includes("otp_expired") ||
    action.includes("delete") ||
    action.includes("revoke") ||
    action.includes("ban")
  ) {
    return "danger";
  }
  if (action.includes("ip_drift") || action.includes("lapse") || action.includes("change_password")) {
    return "warning";
  }
  if (action === "login" || action === "login_google_otp_verified") {
    return "success";
  }
  return "info";
}

function formatDateTime(iso: string | null): string {
  return formatMalaysiaDateTime(iso);
}

export function AuditForensicsTab({
  events,
  total,
  category,
  onCategoryChange,
  searchQuery,
  onSearchQueryChange,
  offset,
  limit,
  onPageChange,
  loading,
}: AuditForensicsTabProps) {
  const [expandedIds, setExpandedIds] = useState<Set<string>>(new Set());

  function toggleExpand(id: string) {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  const tabs: Array<{ key: AuditCategory; label: string }> = [
    { key: "all", label: "All Events" },
    { key: "auth", label: "Auth & Logins" },
    { key: "mutations", label: "Value Changes" },
    { key: "admin", label: "Admin & Security" },
  ];

  return (
    <Card className="p-5 grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          {tabs.map((t) => (
            <Button
              key={t.key}
              variant={category === t.key ? "primary" : "secondary"}
              size="sm"
              onClick={() => onCategoryChange(t.key)}
            >
              {t.label}
            </Button>
          ))}
        </div>
        <div className="relative w-full sm:w-72">
          <MagnifyingGlass
            size={16}
            className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]"
          />
          <Input
            value={searchQuery}
            onChange={(e) => onSearchQueryChange(e.target.value)}
            placeholder="Search actor, IP, city, action..."
            className="pl-9"
          />
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[860px]">
          <thead>
            <tr className="border-b border-[var(--rl-border)]">
              <th className="px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Timestamp</th>
              <th className="px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Actor</th>
              <th className="px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Action</th>
              <th className="px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Entity</th>
              <th className="px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Origin IP & City</th>
              <th className="px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Details / Diff</th>
            </tr>
          </thead>
          <tbody>
            {loading && events.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-3 py-8 text-center text-[13px] text-[var(--rl-text-muted)]">
                  Loading audit trail...
                </td>
              </tr>
            ) : events.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-3 py-8 text-center text-[13px] text-[var(--rl-text-muted)]">
                  No matching audit events found.
                </td>
              </tr>
            ) : (
              events.map((ev) => {
                const isOpen = expandedIds.has(ev.id);
                const hasDetails = ev.details && Object.keys(ev.details).length > 0;
                const changesObj =
                  ev.details && typeof ev.details.changes === "object" && ev.details.changes !== null
                    ? (ev.details.changes as Record<string, { from?: unknown; to?: unknown }>)
                    : null;

                return (
                  <tr key={ev.id} className="border-b border-[var(--rl-border)]/70 align-top hover:bg-[var(--rl-bg)]/40">
                    <td className="px-3 py-3 text-[12px] text-[var(--rl-text-muted)] whitespace-nowrap">
                      {formatDateTime(ev.created_at)}
                    </td>
                    <td className="px-3 py-3 text-[13px]">
                      <div className="font-semibold text-[var(--rl-text-strong)]">
                        {ev.actor_name || (ev.details?.attempted_email as string) || "Anonymous / System"}
                      </div>
                      {ev.actor_email && <div className="text-[11px] text-[var(--rl-text-muted)]">{ev.actor_email}</div>}
                    </td>
                    <td className="px-3 py-3 text-[12px]">
                      <Badge variant={actionBadgeVariant(ev.action)}>{ev.action}</Badge>
                    </td>
                    <td className="px-3 py-3 text-[12px]">
                      <div className="font-medium text-[var(--rl-text-strong)]">{ev.entity_type}</div>
                      {ev.entity_id && <div className="font-mono text-[11px] text-[var(--rl-text-muted)]">{ev.entity_id.slice(0, 12)}…</div>}
                    </td>
                    <td className="px-3 py-3 text-[12px]">
                      <div className="font-mono text-[var(--rl-text-strong)]">{ev.ip_address || "—"}</div>
                      <div className="text-[11px] text-[var(--rl-text-muted)]">
                        {[ev.geo_city, ev.geo_country].filter(Boolean).join(", ") || "—"}
                      </div>
                    </td>
                    <td className="px-3 py-3 text-[12px] max-w-md">
                      {changesObj && Object.keys(changesObj).length > 0 && (
                        <div className="grid gap-1 mb-1">
                          {Object.entries(changesObj)
                            .slice(0, isOpen ? undefined : 3)
                            .map(([field, val]) => (
                              <div key={field} className="rounded bg-[var(--rl-bg)] px-2 py-1 font-mono text-[11px]">
                                <span className="font-semibold text-[var(--rl-text-strong)]">{field}:</span>{" "}
                                <span className="text-[var(--rl-red)]">{String(val?.from ?? "∅")}</span>{" "}
                                → <span className="text-[var(--rl-success)]">{String(val?.to ?? "∅")}</span>
                              </div>
                            ))}
                        </div>
                      )}
                      {hasDetails && (
                        <button
                          type="button"
                          onClick={() => toggleExpand(ev.id)}
                          className="inline-flex items-center gap-1 text-[11px] font-semibold text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer"
                        >
                          {isOpen ? <CaretDown size={12} weight="bold" /> : <CaretRight size={12} weight="bold" />}
                          {isOpen ? "Hide raw payload" : "Inspect raw payload"}
                        </button>
                      )}
                      {isOpen && (
                        <pre className="mt-1.5 max-h-48 overflow-auto rounded bg-[var(--rl-bg)] p-2 font-mono text-[11px] text-[var(--rl-text)]">
                          {JSON.stringify(ev.details, null, 2)}
                        </pre>
                      )}
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      <div className="flex items-center justify-between pt-2 text-[12px] text-[var(--rl-text-muted)]">
        <span>
          Showing {total === 0 ? 0 : offset + 1}–{Math.min(offset + limit, total)} of {total} events
        </span>
        <div className="flex items-center gap-2">
          <Button
            variant="secondary"
            size="sm"
            disabled={offset === 0}
            onClick={() => onPageChange(Math.max(0, offset - limit))}
          >
            Previous
          </Button>
          <Button
            variant="secondary"
            size="sm"
            disabled={offset + limit >= total}
            onClick={() => onPageChange(offset + limit)}
          >
            Next
          </Button>
        </div>
      </div>
    </Card>
  );
}
