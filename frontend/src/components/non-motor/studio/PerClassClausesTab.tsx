"use client";

import { useMemo, useState } from "react";
import { Plus, Trash } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import type { StudioClauseRule, StudioInsuranceClass } from "./types";

interface PerClassClausesTabProps {
  classes: StudioInsuranceClass[];
  rules: StudioClauseRule[];
  busy: boolean;
  onSaveRule: (payload: {
    class_id: string | null;
    insurer_slug: string | null;
    code: string;
    aliases: string[];
    title: string;
    charge_type: StudioClauseRule["charge_type"];
    match_base_prefix: boolean;
  }) => Promise<void>;
  onTogglePrefix: (rule: StudioClauseRule) => Promise<void>;
  onDeleteRule: (ruleId: string) => Promise<void>;
}

export function PerClassClausesTab({
  classes,
  rules,
  busy,
  onSaveRule,
  onTogglePrefix,
  onDeleteRule,
}: PerClassClausesTabProps) {
  const [scopeFilter, setScopeFilter] = useState<string>("all");
  const [classId, setClassId] = useState<string>("");
  const [insurerSlug, setInsurerSlug] = useState<string>("");
  const [code, setCode] = useState("");
  const [aliases, setAliases] = useState("");
  const [title, setTitle] = useState("");
  const [chargeType, setChargeType] = useState<StudioClauseRule["charge_type"]>("chargeable");
  const [matchPrefix, setMatchPrefix] = useState(false);

  const filtered = useMemo(() => {
    if (scopeFilter === "all") return rules;
    if (scopeFilter === "global") return rules.filter((r) => !r.class_id);
    return rules.filter((r) => r.class_id === scopeFilter);
  }, [rules, scopeFilter]);

  async function submitRule() {
    if (!code.trim()) return;
    await onSaveRule({
      class_id: classId || null,
      insurer_slug: insurerSlug.trim().toLowerCase() || null,
      code: code.trim().toUpperCase(),
      aliases: aliases.split(",").map((s) => s.trim().toUpperCase()).filter(Boolean),
      title: title.trim(),
      charge_type: chargeType,
      match_base_prefix: matchPrefix,
    });
    setCode("");
    setAliases("");
    setTitle("");
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-1.5">
        {[
          { key: "all", label: `All (${rules.length})` },
          { key: "global", label: `Global (${rules.filter((r) => !r.class_id).length})` },
          ...classes.map((c) => ({
            key: c.id,
            label: `${c.name} (${rules.filter((r) => r.class_id === c.id).length})`,
          })),
        ].map((pill) => (
          <button
            key={pill.key}
            type="button"
            onClick={() => setScopeFilter(pill.key)}
            className={`rounded-[var(--rl-radius-sm)] border px-2.5 py-1 text-[11.5px] font-semibold transition-colors cursor-pointer ${
              scopeFilter === pill.key
                ? "border-[var(--rl-black)] bg-[var(--rl-black)] text-white"
                : "border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] hover:border-[var(--rl-black)]"
            }`}
          >
            {pill.label}
          </button>
        ))}
      </div>

      <Card className="p-4 space-y-3">
        <div className="text-[13px] font-bold text-[var(--rl-text-strong)]">Add Per-Class Peril / Clause Rule</div>
        <div className="grid grid-cols-1 sm:grid-cols-3 lg:grid-cols-6 gap-2">
          <select
            value={classId}
            onChange={(e) => setClassId(e.target.value)}
            className="h-9 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-[12px]"
          >
            <option value="">Global (All Classes)</option>
            {classes.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
          <Input value={code} onChange={(e) => setCode(e.target.value)} placeholder="Code (e.g. BG008, E001)" className="h-9 text-[12px]" />
          <Input value={aliases} onChange={(e) => setAliases(e.target.value)} placeholder="Other spellings (comma-separated)" className="h-9 text-[12px]" />
          <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Name / Description" className="h-9 text-[12px]" />
          <Input value={insurerSlug} onChange={(e) => setInsurerSlug(e.target.value)} placeholder="Insurer Name (optional)" className="h-9 text-[12px]" />
          <select
            value={chargeType}
            onChange={(e) => setChargeType(e.target.value as StudioClauseRule["charge_type"])}
            className="h-9 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-[12px]"
          >
            <option value="chargeable">Chargeable Peril</option>
            <option value="warranty">Warranty</option>
            <option value="exclusion">Exclusion</option>
            <option value="free">Free / Standard</option>
          </select>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <label className="inline-flex items-center gap-2 text-[12px] text-[var(--rl-text)] cursor-pointer">
            <input type="checkbox" checked={matchPrefix} onChange={(e) => setMatchPrefix(e.target.checked)} />
            Match similar code endings (e.g. FP006 = FP006B)
          </label>
          <Button size="sm" variant="primary" loading={busy} disabled={!code.trim()} icon={<Plus size={12} weight="bold" />} onClick={() => void submitRule()}>
            Save Rule
          </Button>
        </div>
      </Card>

      <Card className="overflow-x-auto">
        <table className="w-full text-left border-collapse text-[12px]">
          <thead>
            <tr className="border-b border-[var(--rl-border)] bg-[#f8f9fa] text-[10.5px] font-bold uppercase text-[var(--rl-text-muted)]">
              <th className="py-2.5 px-3">Insurance Type</th>
              <th className="py-2.5 px-3">Code</th>
              <th className="py-2.5 px-3">Other Spellings</th>
              <th className="py-2.5 px-3">Name</th>
              <th className="py-2.5 px-3">Paid or Free</th>
              <th className="py-2.5 px-3">Match Endings</th>
              <th className="py-2.5 px-3 text-right">Remove</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--rl-border)]/70">
            {filtered.map((r) => (
              <tr key={r.id}>
                <td className="py-2 px-3 text-[11px] font-semibold text-[var(--rl-text-muted)] whitespace-nowrap">{r.class_name}</td>
                <td className="py-2 px-3 font-mono font-bold text-[var(--rl-text-strong)]">{r.code}</td>
                <td className="py-2 px-3 font-mono text-[11px] text-[var(--rl-text-muted)]">{r.aliases.length ? r.aliases.join(", ") : "—"}</td>
                <td className="py-2 px-3">{r.title || "—"}</td>
                <td className="py-2 px-3"><Badge variant={r.charge_type === "chargeable" ? "danger" : "default"}>{r.charge_type}</Badge></td>
                <td className="py-2 px-3">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void onTogglePrefix(r)}
                    className="rounded border border-[var(--rl-border)] px-2 py-0.5 font-mono text-[10.5px] hover:border-[var(--rl-black)] cursor-pointer disabled:opacity-40"
                  >
                    {r.match_base_prefix ? "Yes" : "Exact"}
                  </button>
                </td>
                <td className="py-2 px-3 text-right">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void onDeleteRule(r.id)}
                    aria-label={`Delete rule ${r.code}`}
                    className="p-1 text-[var(--rl-text-muted)] hover:text-[var(--rl-red)] cursor-pointer disabled:opacity-40"
                  >
                    <Trash size={13} weight="bold" />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}
