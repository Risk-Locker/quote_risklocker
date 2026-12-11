"use client";

import { Fragment, useMemo, useRef, useState } from "react";
import { CaretDown, CaretRight, CloudArrowUp, Eye, MagnifyingGlass, Sparkle } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  SLOT_META,
  SLOT_ORDER,
  type NonMotorSlotKey,
  type WorkspaceLayoutProps,
} from "../types";

type TableRowItem = {
  group: string;
  label: string;
  values: Record<NonMotorSlotKey, string | null>;
  changed: boolean;
  status?: string;
  note?: string | null;
};

export function ViewTableComparison({
  session,
  visibleSlots,
  sectionCollapsed,
  uploadingSlot,
  extractingSlot,
  onToggleSection,
  onUploadFile,
  onTriggerExtract,
  onInspectPage,
}: WorkspaceLayoutProps) {
  const [search, setSearch] = useState("");
  const [changesOnly, setChangesOnly] = useState(false);
  const fileRefs = useRef<Record<NonMotorSlotKey, HTMLInputElement | null>>({
    existing_policy: null,
    renewal_quotation: null,
    renewal_policy: null,
  });

  const shownSlots = visibleSlots.length > 0 ? visibleSlots : SLOT_ORDER;
  const aiComp = session.comparison_summary?.ai_comparison || null;
  const fieldDiffs = session.comparison_summary?.field_diffs || [];

  const allRows = useMemo<TableRowItem[]>(() => {
    const out: TableRowItem[] = [];
    const seenKeys = new Set<string>();

    const groupNameMap: Record<string, string> = {
      overview: "Policy Info",
      risk: "Risk & Location",
      coverage: "Coverage & Limits",
      pricing: "Pricing & Tax",
      terms: "Terms & Warranties",
    };

    if (aiComp && aiComp.aligned_rows.length > 0) {
      for (const r of aiComp.aligned_rows) {
        const g = groupNameMap[r.section] || "Policy Info";
        seenKeys.add(r.label.toLowerCase());
        out.push({
          group: g,
          label: r.label,
          values: r.values,
          changed: r.status !== "unchanged",
          status: r.status,
          note: r.note,
        });
      }
    }

    for (const fd of fieldDiffs) {
      if (seenKeys.has(fd.label.toLowerCase())) continue;
      const g = groupNameMap[fd.section] || "Policy Info";
      out.push({
        group: g,
        label: fd.label,
        values: fd.values,
        changed: fd.changed,
        status: fd.changed ? "changed" : "unchanged",
      });
    }

    // Also include Perils & Clauses summary rows from ready docs
    const perilTitles = new Map<string, Record<NonMotorSlotKey, string | null>>();
    const clauseTitles = new Map<string, Record<NonMotorSlotKey, string | null>>();

    for (const slot of SLOT_ORDER) {
      const doc = session.documents[slot];
      if (!doc || doc.extraction_status !== "ready") continue;
      for (const p of doc.extracted_payload?.perils_covered || []) {
        const key = `${p.code ? `${p.code} ` : ""}${p.title}`.trim();
        const row = perilTitles.get(key) || { existing_policy: null, renewal_quotation: null, renewal_policy: null };
        row[slot] = p.excess_note ? `Covered (${p.excess_note})` : "Covered";
        perilTitles.set(key, row);
      }
      for (const cl of doc.extracted_payload?.clauses_and_warranties || []) {
        const key = `${cl.code ? `${cl.code} ` : ""}${cl.title}`.trim();
        const row = clauseTitles.get(key) || { existing_policy: null, renewal_quotation: null, renewal_policy: null };
        row[slot] = cl.sub_limit_or_note ? `${cl.category || "Clause"} (${cl.sub_limit_or_note})` : (cl.category || "Included");
        clauseTitles.set(key, row);
      }
    }

    for (const [title, vals] of perilTitles.entries()) {
      const activeVals = shownSlots.filter((s) => session.documents[s]?.extraction_status === "ready").map((s) => vals[s] || "Not listed");
      out.push({
        group: "Perils Covered",
        label: title,
        values: vals,
        changed: new Set(activeVals).size > 1,
      });
    }

    for (const [title, vals] of clauseTitles.entries()) {
      const activeVals = shownSlots.filter((s) => session.documents[s]?.extraction_status === "ready").map((s) => vals[s] || "Not listed");
      out.push({
        group: "Clauses & Warranties",
        label: title,
        values: vals,
        changed: new Set(activeVals).size > 1,
      });
    }

    return out;
  }, [aiComp, fieldDiffs, session.documents, shownSlots]);

  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return allRows.filter((r) => {
      if (changesOnly && !r.changed) return false;
      if (!q) return true;
      return (
        r.label.toLowerCase().includes(q) ||
        r.group.toLowerCase().includes(q) ||
        shownSlots.some((s) => (r.values[s] || "").toLowerCase().includes(q))
      );
    });
  }, [allRows, search, changesOnly, shownSlots]);

  const grouped = useMemo(() => {
    const map = new Map<string, TableRowItem[]>();
    for (const r of filteredRows) {
      const list = map.get(r.group) || [];
      list.push(r);
      map.set(r.group, list);
    }
    return Array.from(map.entries());
  }, [filteredRows]);

  return (
    <div className="space-y-3">
      {/* Compact Upload / Extract Strip for Visible Slots */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
        {shownSlots.map((slot) => {
          const doc = session.documents[slot];
          const meta = SLOT_META[slot];
          const isExt = doc?.extraction_status === "extracting" || extractingSlot === slot;
          return (
            <div key={slot} className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-2.5 flex items-center justify-between gap-2">
              <input
                ref={(el) => {
                  fileRefs.current[slot] = el;
                }}
                type="file"
                accept="application/pdf,.pdf"
                className="hidden"
                onChange={(e) => {
                  if (e.target.files?.[0]) onUploadFile(slot, e.target.files[0]);
                  e.target.value = "";
                }}
              />
              <div className="min-w-0">
                <div className="text-[11px] font-bold text-[var(--rl-text-strong)] truncate">{meta.label}</div>
                <div className="text-[11px] text-[var(--rl-text-muted)] truncate">
                  {doc ? doc.original_filename : "No PDF uploaded"}
                </div>
              </div>
              <div className="flex items-center gap-1 shrink-0">
                {doc ? (
                  <>
                    <Button size="sm" variant="ghost" icon={<Eye size={12} weight="bold" />} onClick={() => onInspectPage(slot, 1)}>
                      PDF
                    </Button>
                    <Button
                      size="sm"
                      variant={doc.extraction_status === "ready" ? "secondary" : "primary"}
                      loading={isExt}
                      icon={<Sparkle size={12} weight="bold" />}
                      onClick={() => onTriggerExtract(slot)}
                    >
                      {doc.extraction_status === "ready" ? "Re-Read" : "Extract"}
                    </Button>
                  </>
                ) : (
                  <Button
                    size="sm"
                    variant="secondary"
                    loading={uploadingSlot === slot}
                    icon={<CloudArrowUp size={12} weight="bold" />}
                    onClick={() => fileRefs.current[slot]?.click()}
                  >
                    Upload
                  </Button>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {/* Table Filter Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface)] px-3 py-2">
        <div className="relative flex-1 min-w-[200px] max-w-sm">
          <MagnifyingGlass size={13} weight="bold" className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--rl-text-muted)]" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search any field, peril, or clause…"
            className="pl-7 h-8 text-[12px]"
          />
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setChangesOnly((v) => !v)}
            className={`rounded-[var(--rl-radius-sm)] border px-2.5 py-1 text-[11.5px] font-semibold cursor-pointer transition-colors ${
              changesOnly
                ? "border-[var(--rl-red)] bg-[var(--rl-red-light)] text-[var(--rl-red)]"
                : "border-[var(--rl-border)] bg-[var(--rl-bg)] text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]"
            }`}
          >
            {changesOnly ? "Showing Changes Only" : "Show Changes Only"}
          </button>
          <span className="font-mono text-[11px] text-[var(--rl-text-muted)]">{filteredRows.length} rows</span>
        </div>
      </div>

      {/* Table */}
      {grouped.length === 0 ? (
        <div className="rounded-[var(--rl-radius)] border border-dashed border-[var(--rl-border)] bg-[var(--rl-surface)] p-8 text-center text-[13px] text-[var(--rl-text-muted)]">
          {session.ready_count === 0
            ? "Upload and extract PDFs above to see the full comparison table."
            : "No rows match your current search or filter."}
        </div>
      ) : (
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] shadow-card overflow-x-auto">
          <table className="w-full border-collapse text-left text-[12px]">
            <thead className="sticky top-0 z-10 bg-[var(--rl-bg)] border-b border-[var(--rl-border)]">
              <tr>
                <th className="px-3 py-2.5 font-bold text-[var(--rl-text-strong)] w-[240px]">Field / Item</th>
                {shownSlots.map((slot) => (
                  <th key={slot} className="px-3 py-2.5 font-bold text-[var(--rl-text-strong)]">
                    {SLOT_META[slot].label}
                  </th>
                ))}
                <th className="px-3 py-2.5 font-bold text-[var(--rl-text-strong)] w-[95px] text-right">Status</th>
              </tr>
            </thead>
            <tbody>
              {grouped.map(([groupName, rows]) => {
                const secKey = `tbl:${groupName}`;
                const isCollapsed = Boolean(sectionCollapsed[secKey] ?? sectionCollapsed["summary"]);
                return (
                  <Fragment key={groupName}>
                    <tr
                      onClick={() => onToggleSection(secKey)}
                      className="bg-[var(--rl-bg)]/70 border-b border-[var(--rl-border)] cursor-pointer hover:bg-[var(--rl-bg)]"
                    >
                      <td colSpan={shownSlots.length + 2} className="px-3 py-2 font-bold text-[11px] uppercase tracking-wider text-[var(--rl-text-strong)]">
                        <span className="inline-flex items-center gap-1.5">
                          {isCollapsed ? <CaretRight size={12} weight="bold" /> : <CaretDown size={12} weight="bold" />}
                          {groupName} ({rows.length})
                        </span>
                      </td>
                    </tr>
                    {!isCollapsed &&
                      rows.map((r, idx) => (
                        <tr
                          key={`${groupName}-${r.label}-${idx}`}
                          className={`border-b border-[var(--rl-border)]/70 hover:bg-[var(--rl-bg)]/35 ${
                            r.status === "risk" ? "bg-[var(--rl-red-light)]/25" : r.changed ? "bg-amber-50/40" : ""
                          }`}
                        >
                          <td className="px-3 py-2 font-medium text-[var(--rl-text-strong)] align-top">
                            <div>{r.label}</div>
                            {r.note && <div className="text-[11px] text-[var(--rl-text-muted)] mt-0.5">{r.note}</div>}
                          </td>
                          {shownSlots.map((slot) => (
                            <td key={slot} className="px-3 py-2 text-[var(--rl-text)] align-top break-words">
                              {r.values[slot] || <span className="text-[var(--rl-text-muted)]">—</span>}
                            </td>
                          ))}
                          <td className="px-3 py-2 text-right align-top">
                            {r.status === "risk" ? (
                              <Badge variant="danger">Risk</Badge>
                            ) : r.changed ? (
                              <Badge variant="warning">Changed</Badge>
                            ) : (
                              <Badge variant="default">Same</Badge>
                            )}
                          </td>
                        </tr>
                      ))}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
