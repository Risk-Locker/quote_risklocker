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
  const mustCheckRows = session.comparison_summary?.must_check_rows || [];
  const perilDiffs = (session.comparison_summary?.peril_diffs || []).filter((p) => p.status !== "match" && p.status !== "baseline");
  const propDiffs = (session.comparison_summary?.property_item_diffs || []).filter((p) => p.status === "changed");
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

      {/* 10 Must-Check Verification Matrix */}
      {mustCheckRows.length > 0 && (
        <div className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 shadow-card space-y-2.5">
          <div className="text-[12px] font-bold uppercase tracking-wider text-[var(--rl-text-strong)]">
            10 Must-Check Verification Summary (Baseline: Existing Policy)
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[12px] border-collapse">
              <thead>
                <tr className="border-b border-[var(--rl-border)] bg-[var(--rl-bg)]/60">
                  <th className="py-2 px-2.5 font-bold text-[var(--rl-text-strong)]">Key Point</th>
                  <th className="py-2 px-2.5 font-bold text-[var(--rl-text-strong)]">01 Existing</th>
                  <th className="py-2 px-2.5 font-bold text-[var(--rl-text-strong)]">02 Quote</th>
                  <th className="py-2 px-2.5 font-bold text-[var(--rl-text-strong)]">03 Renewal</th>
                  <th className="py-2 px-2.5 font-bold text-[var(--rl-text-strong)]">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--rl-border)]/70">
                {mustCheckRows.map((row) => {
                  const isDangerRow =
                    row.status === "critical" ||
                    (row.status === "mismatch" && (row.key === "chargeable_perils" || row.key === "policy_period"));
                  const isWarnRow = !isDangerRow && (row.status === "mismatch" || row.status === "changed");
                  return (
                    <tr key={row.key} className={isDangerRow ? "bg-[var(--rl-red-light)]/40" : isWarnRow ? "bg-amber-50/50" : ""}>
                      <td className="py-2 px-2.5 font-semibold text-[var(--rl-text-strong)] whitespace-nowrap">{row.label}</td>
                      <td className="py-2 px-2.5 text-[var(--rl-text)]">{row.values.existing_policy || "—"}</td>
                      <td className="py-2 px-2.5 text-[var(--rl-text)]">{row.values.renewal_quotation || "—"}</td>
                      <td className="py-2 px-2.5 text-[var(--rl-text)]">{row.values.renewal_policy || "—"}</td>
                      <td className="py-2 px-2.5 whitespace-nowrap">
                        <Badge variant={isDangerRow ? "danger" : isWarnRow ? "warning" : row.status === "match" ? "success" : "default"}>
                          {row.delta_text || row.status}
                        </Badge>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Chargeable Peril & Property Item Differences */}
      {(perilDiffs.length > 0 || propDiffs.length > 0) && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {perilDiffs.length > 0 && (
            <div className="rounded-[var(--rl-radius)] border border-[var(--rl-red)]/30 bg-[var(--rl-surface)] p-4 shadow-card space-y-2">
              <div className="text-[12px] font-bold uppercase tracking-wider text-[var(--rl-red)]">
                Peril Coverage Differences ({perilDiffs.length})
              </div>
              {perilDiffs.map((p) => (
                <div key={p.key} className="rounded border border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-2.5 text-[12px] space-y-1">
                  <div className="flex items-center justify-between gap-2 font-bold">
                    <span>{p.canonical_code ? `${p.canonical_code} · ` : ""}{p.title}</span>
                    <Badge variant={p.charge_type === "chargeable" ? "danger" : "warning"}>{p.charge_type}</Badge>
                  </div>
                  <div className="text-[11px] text-[var(--rl-text-muted)]">
                    Existing: {p.values.existing_policy || "Not included"} · Quote: {p.values.renewal_quotation || "Not included"} · Policy: {p.values.renewal_policy || "Not included"}
                  </div>
                </div>
              ))}
            </div>
          )}
          {propDiffs.length > 0 && (
            <div className="rounded-[var(--rl-radius)] border border-amber-300 bg-[var(--rl-surface)] p-4 shadow-card space-y-2">
              <div className="text-[12px] font-bold uppercase tracking-wider text-amber-900">
                Property Item Sum Insured Differences ({propDiffs.length})
              </div>
              {propDiffs.map((p) => (
                <div key={p.key} className="rounded border border-[var(--rl-border)] bg-amber-50/40 p-2.5 text-[12px] space-y-1">
                  <div className="font-bold">{p.item_no} {p.title}</div>
                  <div className="font-mono text-[11px] text-[var(--rl-text-muted)]">
                    Existing: {p.values.existing_policy || "—"} · Quote: {p.values.renewal_quotation || "—"} · Policy: {p.values.renewal_policy || "—"}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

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
