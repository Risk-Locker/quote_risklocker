"use client";

import { useState } from "react";
import { Plus, Trash } from "@phosphor-icons/react";
import type { NonMotorClauseRule, NonMotorSettingsPayload } from "@/components/non-motor/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api";

interface Props {
  rules: NonMotorClauseRule[];
  onUpdated: (payload: NonMotorSettingsPayload) => void;
}

export function ClauseRulesCatalogTab({ rules, onUpdated }: Props) {
  const { toast } = useToast();
  const [newCode, setNewCode] = useState("");
  const [newAliases, setNewAliases] = useState("");
  const [newTitle, setNewTitle] = useState("");
  const [newChargeType, setNewChargeType] = useState<NonMotorClauseRule["charge_type"]>("chargeable");
  const [newBasePrefix, setNewBasePrefix] = useState(false);
  const [savingRule, setSavingRule] = useState(false);
  const [busyRuleId, setBusyRuleId] = useState<string | null>(null);

  async function handleAddRule() {
    if (!newCode.trim()) return;
    setSavingRule(true);
    try {
      const updated = await api<NonMotorSettingsPayload>("/non-motor/settings/clause-rules", {
        method: "POST",
        body: JSON.stringify({
          code: newCode.trim().toUpperCase(),
          aliases: newAliases
            .split(",")
            .map((s) => s.trim().toUpperCase())
            .filter(Boolean),
          title: newTitle.trim(),
          charge_type: newChargeType,
          match_base_prefix: newBasePrefix,
          is_active: true,
        }),
      });
      onUpdated(updated);
      setNewCode("");
      setNewAliases("");
      setNewTitle("");
      toast("Peril/clause rule saved.", "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to save rule.", "error");
    } finally {
      setSavingRule(false);
    }
  }

  async function handleTogglePrefix(rule: NonMotorClauseRule) {
    setBusyRuleId(rule.id);
    try {
      const updated = await api<NonMotorSettingsPayload>(
        `/non-motor/settings/clause-rules/${encodeURIComponent(rule.id)}`,
        {
          method: "PUT",
          body: JSON.stringify({
            code: rule.code,
            aliases: rule.aliases || [],
            title: rule.title || "",
            charge_type: rule.charge_type,
            match_base_prefix: !rule.match_base_prefix,
            notes: rule.notes || "",
            is_active: rule.is_active,
          }),
        },
      );
      onUpdated(updated);
      toast(`${rule.code} family match ${!rule.match_base_prefix ? "enabled" : "set to exact only"}.`, "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to update rule.", "error");
    } finally {
      setBusyRuleId(null);
    }
  }

  async function handleDeleteRule(id: string) {
    setBusyRuleId(id);
    try {
      const updated = await api<NonMotorSettingsPayload>(
        `/non-motor/settings/clause-rules/${encodeURIComponent(id)}`,
        { method: "DELETE" },
      );
      onUpdated(updated);
      toast("Rule removed.", "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to delete rule.", "error");
    } finally {
      setBusyRuleId(null);
    }
  }

  return (
    <div className="space-y-4">
      <Card className="p-4 space-y-3">
        <div className="text-[13px] font-bold text-[var(--rl-text-strong)]">
          Add / Update Chargeable Peril or Clause Rule
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-4 gap-2.5">
          <Input value={newCode} onChange={(e) => setNewCode(e.target.value)} placeholder="Code (e.g. FP012B)" />
          <Input value={newAliases} onChange={(e) => setNewAliases(e.target.value)} placeholder="Aliases (e.g. FPO12B)" />
          <Input value={newTitle} onChange={(e) => setNewTitle(e.target.value)} placeholder="Description / Title" />
          <select
            value={newChargeType}
            onChange={(e) => setNewChargeType(e.target.value as NonMotorClauseRule["charge_type"])}
            className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2.5 py-1.5 text-[12.5px]"
          >
            <option value="chargeable">Chargeable Peril</option>
            <option value="warranty">Warranty</option>
            <option value="exclusion">Exclusion</option>
            <option value="free">Free / Standard</option>
          </select>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <label className="inline-flex items-center gap-2 text-[12px] text-[var(--rl-text)]">
            <input type="checkbox" checked={newBasePrefix} onChange={(e) => setNewBasePrefix(e.target.checked)} />
            Match base family variants automatically (e.g. FP006 ↔ FP006B, FP012 ↔ FP012B)
          </label>
          <Button size="sm" variant="primary" loading={savingRule} icon={<Plus size={13} weight="bold" />} onClick={() => void handleAddRule()}>
            Save Rule
          </Button>
        </div>
      </Card>

      <Card className="overflow-hidden">
        <table className="w-full text-left border-collapse text-[12px]">
          <thead>
            <tr className="border-b border-[var(--rl-border)] bg-[var(--rl-bg)]/70 text-[11px] font-bold uppercase text-[var(--rl-text-muted)]">
              <th className="py-2.5 px-3">Code</th>
              <th className="py-2.5 px-3">Aliases</th>
              <th className="py-2.5 px-3">Title</th>
              <th className="py-2.5 px-3">Type</th>
              <th className="py-2.5 px-3">Family Match</th>
              <th className="py-2.5 px-3 text-right">Remove</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--rl-border)]/70">
            {rules.map((r) => (
              <tr key={r.id}>
                <td className="py-2.5 px-3 font-mono font-bold text-[var(--rl-text-strong)]">{r.code}</td>
                <td className="py-2.5 px-3 font-mono text-[11px] text-[var(--rl-text-muted)]">
                  {r.aliases?.length ? r.aliases.join(", ") : "—"}
                </td>
                <td className="py-2.5 px-3">{r.title || "—"}</td>
                <td className="py-2.5 px-3">
                  <Badge variant={r.charge_type === "chargeable" ? "danger" : "default"}>{r.charge_type}</Badge>
                </td>
                <td className="py-2.5 px-3 font-mono text-[11px]">
                  <button
                    type="button"
                    disabled={busyRuleId === r.id}
                    onClick={() => void handleTogglePrefix(r)}
                    className="rounded border border-[var(--rl-border)] px-2 py-0.5 hover:border-[var(--rl-black)] cursor-pointer disabled:opacity-50"
                  >
                    {r.match_base_prefix ? "Yes" : "Exact only"}
                  </button>
                </td>
                <td className="py-2.5 px-3 text-right">
                  <button
                    type="button"
                    disabled={busyRuleId === r.id}
                    onClick={() => void handleDeleteRule(r.id)}
                    aria-label={`Remove rule ${r.code}`}
                    className="p-1 text-[var(--rl-text-muted)] hover:text-[var(--rl-red)] cursor-pointer disabled:opacity-50"
                  >
                    <Trash size={14} weight="bold" />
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
