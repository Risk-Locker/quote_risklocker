"use client";

import { ArrowRight, Sparkle, WarningCircle } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { SLOT_META, type WorkspaceLayoutProps } from "../types";

export function ViewChangesOnly({
  session,
  sampleMode,
  runningCompare,
  onRunCompare,
  onInspectPage,
}: WorkspaceLayoutProps) {
  const aiComp = session.comparison_summary?.ai_comparison || null;
  const fieldDiffs = (session.comparison_summary?.field_diffs || []).filter((r) => r.changed);

  if (session.ready_count < 2) {
    return (
      <div className="rounded-[var(--rl-radius)] border border-dashed border-[var(--rl-border)] bg-[var(--rl-surface)] p-8 text-center space-y-2">
        <div className="text-[14px] font-bold text-[var(--rl-text-strong)]">Changes Only needs 2+ extracted PDFs</div>
        <p className="text-[12.5px] text-[var(--rl-text-muted)] max-w-md mx-auto">
          Switch to <strong>Side-by-Side</strong> to upload and extract at least two documents, then switch back here to see every change in one clean list.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] px-4 py-3 shadow-card">
        <div>
          <h2 className="text-[14.5px] font-bold text-[var(--rl-text-strong)]">What Changed Across Documents</h2>
          <p className="text-[12px] text-[var(--rl-text-muted)]">
            Showing only modified fields, added/removed clauses, and missing items.
          </p>
        </div>
        {!sampleMode && (
          <Button
            size="sm"
            variant="primary"
            loading={runningCompare || session.comparison_status === "running"}
            icon={<Sparkle size={13} weight="bold" />}
            onClick={onRunCompare}
          >
            {aiComp ? "Refresh Changes" : "Run AI Review"}
          </Button>
        )}
      </div>

      {/* Changed Fields */}
      {fieldDiffs.length > 0 && (
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 shadow-card space-y-2.5">
          <div className="text-[12px] font-bold uppercase tracking-wider text-[var(--rl-text-strong)]">
            Changed Policy &amp; Risk Fields ({fieldDiffs.length})
          </div>
          <div className="space-y-2">
            {fieldDiffs.map((row) => (
              <div key={row.label} className="rounded-[var(--rl-radius-sm)] border border-amber-200 bg-amber-50/50 p-3 space-y-1.5">
                <div className="text-[12.5px] font-bold text-[var(--rl-text-strong)]">{row.label}</div>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-2 text-[12px]">
                  {(["existing_policy", "renewal_quotation", "renewal_policy"] as const).map((slot) => (
                    <div key={slot} className="rounded bg-white border border-[var(--rl-border)] px-2.5 py-1.5">
                      <div className="text-[10px] font-bold uppercase text-[var(--rl-text-muted)]">
                        {SLOT_META[slot].label}
                      </div>
                      <div className="text-[var(--rl-text-strong)] mt-0.5 break-words">
                        {row.values[slot] || "—"}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Clause & Peril Diffs */}
      {aiComp && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 shadow-card space-y-2.5">
            <div className="text-[12px] font-bold uppercase tracking-wider text-emerald-800">
              Added Clauses &amp; Perils ({aiComp.clause_and_peril_diff.added.length})
            </div>
            {aiComp.clause_and_peril_diff.added.length === 0 ? (
              <p className="text-[12px] text-[var(--rl-text-muted)]">None added.</p>
            ) : (
              aiComp.clause_and_peril_diff.added.map((c, idx) => (
                <div key={idx} className="rounded-[var(--rl-radius-sm)] border border-emerald-200 bg-emerald-50/50 p-2.5 text-[12px] space-y-1">
                  <div className="flex items-center justify-between gap-2 font-semibold text-emerald-950">
                    <span>
                      {c.code ? <span className="font-mono mr-1.5">{c.code}</span> : null}
                      {c.title}
                    </span>
                    {c.slot && c.page_number && !sampleMode ? (
                      <button
                        type="button"
                        onClick={() => onInspectPage(c.slot!, c.page_number!)}
                        className="rounded border border-emerald-300 bg-white px-1.5 py-0.5 font-mono text-[10px] cursor-pointer"
                      >
                        p.{c.page_number}
                      </button>
                    ) : null}
                  </div>
                  {c.impact && <p className="text-[11.5px] text-emerald-900">{c.impact}</p>}
                </div>
              ))
            )}
          </div>

          <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 shadow-card space-y-2.5">
            <div className="text-[12px] font-bold uppercase tracking-wider text-[var(--rl-red)]">
              Removed / Omitted Clauses ({aiComp.clause_and_peril_diff.omitted.length})
            </div>
            {aiComp.clause_and_peril_diff.omitted.length === 0 ? (
              <p className="text-[12px] text-[var(--rl-text-muted)]">No coverages or clauses were dropped.</p>
            ) : (
              aiComp.clause_and_peril_diff.omitted.map((c, idx) => (
                <div key={idx} className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-red)]/30 bg-[var(--rl-red-light)]/50 p-2.5 text-[12px] space-y-1">
                  <div className="font-semibold text-[var(--rl-text-strong)]">
                    {c.code ? <span className="font-mono mr-1.5">{c.code}</span> : null}
                    {c.title}
                  </div>
                  {c.impact && <p className="text-[11.5px] text-[var(--rl-text)]">{c.impact}</p>}
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* Modified Clauses */}
      {aiComp && aiComp.clause_and_peril_diff.modified.length > 0 && (
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 shadow-card space-y-2.5">
          <div className="text-[12px] font-bold uppercase tracking-wider text-[var(--rl-text-strong)]">
            Modified Terms ({aiComp.clause_and_peril_diff.modified.length})
          </div>
          {aiComp.clause_and_peril_diff.modified.map((m, idx) => (
            <div key={idx} className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-3 space-y-1.5 text-[12px]">
              <div className="flex items-center justify-between gap-2 font-bold text-[var(--rl-text-strong)]">
                <span>{m.title}</span>
                {m.pair && <Badge variant="warning">{m.pair}</Badge>}
              </div>
              <div className="flex flex-wrap items-center gap-2 text-[11.5px]">
                <span className="rounded bg-white border border-[var(--rl-border)] px-2 py-1 text-[var(--rl-text-muted)] line-through">{m.before}</span>
                <ArrowRight size={13} weight="bold" />
                <span className="rounded bg-amber-50 border border-amber-300 px-2 py-1 font-medium text-[var(--rl-text-strong)]">{m.after}</span>
              </div>
              {m.impact && <p className="text-[11.5px] text-[var(--rl-text)]">{m.impact}</p>}
            </div>
          ))}
        </div>
      )}

      {/* Missing / Not Printed */}
      {aiComp && aiComp.missing_or_not_found.length > 0 && (
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 shadow-card space-y-2">
          <div className="flex items-center gap-1.5 text-[12px] font-bold uppercase tracking-wider text-[var(--rl-text-strong)]">
            <WarningCircle size={14} weight="fill" className="text-[var(--rl-warning)]" />
            Missing / Not Printed ({aiComp.missing_or_not_found.length})
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
            {aiComp.missing_or_not_found.map((m, i) => (
              <div key={i} className="rounded border border-dashed border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-2.5 text-[12px]">
                <div className="font-semibold text-[var(--rl-text-strong)]">{m.item}</div>
                <div className="text-[11.5px] text-[var(--rl-text-muted)] mt-0.5">{m.note}</div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
