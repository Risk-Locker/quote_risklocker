"use client";

import { useState } from "react";
import { ArrowDown, ArrowUp, Plus, Trash } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import type {
  StudioCompareMode,
  StudioTemplateRow,
  StudioTemplateSection,
  StudioValueType,
} from "./types";

interface TemplateSectionCardProps {
  section: StudioTemplateSection;
  index: number;
  totalSections: number;
  busy: boolean;
  onMoveSection: (dir: -1 | 1) => Promise<void>;
  onUpdateSection: (patch: Partial<StudioTemplateSection>) => Promise<void>;
  onRequestDeleteSection: () => void;
  onCreateRow: (payload: {
    label: string;
    value_type: StudioValueType;
    compare_mode: StudioCompareMode;
    is_must_check: boolean;
    hide_when_empty: boolean;
    ai_extraction_hint: string;
  }) => Promise<void>;
  onUpdateRow: (rowId: string, patch: Partial<StudioTemplateRow>) => Promise<void>;
  onRequestDeleteRow: (row: StudioTemplateRow) => void;
  onReorderRows: (orderedIds: string[]) => Promise<void>;
}

const VALUE_TYPES: StudioValueType[] = ["text", "money", "date_period", "percentage", "list"];
const COMPARE_MODES: Array<{ value: StudioCompareMode; label: string }> = [
  { value: "semantic", label: "Semantic" },
  { value: "money_delta", label: "Money ±RM" },
  { value: "period_continuity", label: "Period (+1d)" },
  { value: "address", label: "Address" },
  { value: "party", label: "Party/Name" },
  { value: "expected_diff", label: "Expected Diff" },
  { value: "exact", label: "Exact" },
];

export function TemplateSectionCard({
  section,
  index,
  totalSections,
  busy,
  onMoveSection,
  onUpdateSection,
  onRequestDeleteSection,
  onCreateRow,
  onUpdateRow,
  onRequestDeleteRow,
  onReorderRows,
}: TemplateSectionCardProps) {
  const [addingRow, setAddingRow] = useState(false);
  const [label, setLabel] = useState("");
  const [valueType, setValueType] = useState<StudioValueType>("text");
  const [compareMode, setCompareMode] = useState<StudioCompareMode>("semantic");
  const [mustCheck, setMustCheck] = useState(false);
  const [hideEmpty, setHideEmpty] = useState(true);
  const [aiHint, setAiHint] = useState("");

  async function submitNewRow() {
    if (!label.trim()) return;
    await onCreateRow({
      label: label.trim(),
      value_type: valueType,
      compare_mode: compareMode,
      is_must_check: mustCheck,
      hide_when_empty: hideEmpty,
      ai_extraction_hint: aiHint.trim(),
    });
    setLabel("");
    setAiHint("");
    setMustCheck(false);
    setAddingRow(false);
  }

  function moveRow(rowIdx: number, dir: -1 | 1) {
    const nextIdx = rowIdx + dir;
    if (nextIdx < 0 || nextIdx >= section.rows.length) return;
    const ids = section.rows.map((r) => r.id);
    const [moved] = ids.splice(rowIdx, 1);
    ids.splice(nextIdx, 0, moved);
    void onReorderRows(ids);
  }

  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--rl-border)] bg-[#f8f9fa] px-3.5 py-2.5">
        <div className="flex items-center gap-2 min-w-0">
          <span className="text-[13px] font-bold text-[var(--rl-text-strong)] truncate">{section.title}</span>
          <Badge variant="default">{section.section_kind.replace("_", " ")}</Badge>
          <span className="font-mono text-[10.5px] text-[var(--rl-text-muted)]">{section.rows.length} rows</span>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <label className="inline-flex items-center gap-1 text-[11px] text-[var(--rl-text-muted)] mr-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={section.default_collapsed}
              onChange={() => void onUpdateSection({ default_collapsed: !section.default_collapsed })}
            />
            Collapsed
          </label>
          <button
            type="button"
            disabled={busy || index === 0}
            onClick={() => void onMoveSection(-1)}
            aria-label={`Move ${section.title} up`}
            className="rounded border border-[var(--rl-border)] bg-white p-1 disabled:opacity-40 cursor-pointer hover:border-[var(--rl-black)]"
          >
            <ArrowUp size={11} weight="bold" />
          </button>
          <button
            type="button"
            disabled={busy || index === totalSections - 1}
            onClick={() => void onMoveSection(1)}
            aria-label={`Move ${section.title} down`}
            className="rounded border border-[var(--rl-border)] bg-white p-1 disabled:opacity-40 cursor-pointer hover:border-[var(--rl-black)]"
          >
            <ArrowDown size={11} weight="bold" />
          </button>
          <Button size="sm" variant="secondary" icon={<Plus size={11} weight="bold" />} onClick={() => setAddingRow((v) => !v)}>
            Add Row
          </Button>
          <button
            type="button"
            disabled={busy}
            onClick={onRequestDeleteSection}
            aria-label={`Delete section ${section.title}`}
            className="rounded p-1 text-[var(--rl-text-muted)] hover:text-[var(--rl-red)] cursor-pointer disabled:opacity-40"
          >
            <Trash size={13} weight="bold" />
          </button>
        </div>
      </div>

      {addingRow && (
        <div className="border-b border-[var(--rl-border)] bg-[#fcfcfd] px-3.5 py-3 space-y-2">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Row label (e.g. Retroactive Date)" className="h-8 text-[12px]" />
            <select value={valueType} onChange={(e) => setValueType(e.target.value as StudioValueType)} className="h-8 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-[12px]">
              {VALUE_TYPES.map((vt) => <option key={vt} value={vt}>{vt}</option>)}
            </select>
            <select value={compareMode} onChange={(e) => setCompareMode(e.target.value as StudioCompareMode)} className="h-8 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-[12px]">
              {COMPARE_MODES.map((cm) => <option key={cm.value} value={cm.value}>{cm.label}</option>)}
            </select>
          </div>
          <Input value={aiHint} onChange={(e) => setAiHint(e.target.value)} placeholder="AI reading hint (what to look for on the PDF & what to ignore)" className="h-8 text-[12px]" />
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-4 text-[11.5px]">
              <label className="inline-flex items-center gap-1.5 cursor-pointer">
                <input type="checkbox" checked={mustCheck} onChange={(e) => setMustCheck(e.target.checked)} />
                Must-Check row
              </label>
              <label className="inline-flex items-center gap-1.5 cursor-pointer">
                <input type="checkbox" checked={hideEmpty} onChange={(e) => setHideEmpty(e.target.checked)} />
                Hide when absent on PDF
              </label>
            </div>
            <div className="flex items-center gap-1.5">
              <Button size="sm" variant="ghost" onClick={() => setAddingRow(false)}>Cancel</Button>
              <Button size="sm" variant="primary" loading={busy} disabled={!label.trim()} onClick={() => void submitNewRow()}>
                Save Row
              </Button>
            </div>
          </div>
        </div>
      )}

      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse text-[12px]">
          <thead>
            <tr className="border-b border-[var(--rl-border)]/70 bg-white text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              <th className="py-2 px-3">Row Label</th>
              <th className="py-2 px-2">Type</th>
              <th className="py-2 px-2">Compare</th>
              <th className="py-2 px-2 text-center">Must</th>
              <th className="py-2 px-2 text-center">Hide Empty</th>
              <th className="py-2 px-2">AI Reading Hint</th>
              <th className="py-2 px-3 text-right">Order / Del</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--rl-border)]/60">
            {section.rows.map((r, rIdx) => (
              <tr key={r.id} className={!r.is_active ? "opacity-50 bg-[#f8f9fa]" : ""}>
                <td className="py-2 px-3 font-medium text-[var(--rl-text-strong)]">
                  <div>{r.label}</div>
                  <div className="font-mono text-[10px] text-[var(--rl-text-muted)]">{r.field_key}</div>
                </td>
                <td className="py-2 px-2">
                  <select
                    value={r.value_type}
                    onChange={(e) => void onUpdateRow(r.id, { value_type: e.target.value as StudioValueType })}
                    className="rounded border border-[var(--rl-border)] bg-white px-1.5 py-0.5 text-[11px]"
                  >
                    {VALUE_TYPES.map((vt) => <option key={vt} value={vt}>{vt}</option>)}
                  </select>
                </td>
                <td className="py-2 px-2">
                  <select
                    value={r.compare_mode}
                    onChange={(e) => void onUpdateRow(r.id, { compare_mode: e.target.value as StudioCompareMode })}
                    className="rounded border border-[var(--rl-border)] bg-white px-1.5 py-0.5 text-[11px]"
                  >
                    {COMPARE_MODES.map((cm) => <option key={cm.value} value={cm.value}>{cm.label}</option>)}
                  </select>
                </td>
                <td className="py-2 px-2 text-center">
                  <input type="checkbox" checked={r.is_must_check} onChange={() => void onUpdateRow(r.id, { is_must_check: !r.is_must_check })} />
                </td>
                <td className="py-2 px-2 text-center">
                  <input type="checkbox" checked={r.hide_when_empty} onChange={() => void onUpdateRow(r.id, { hide_when_empty: !r.hide_when_empty })} />
                </td>
                <td className="py-2 px-2 max-w-[260px]">
                  <span className="text-[11px] text-[var(--rl-text-muted)] line-clamp-2" title={r.ai_extraction_hint}>
                    {r.ai_extraction_hint || "—"}
                  </span>
                </td>
                <td className="py-2 px-3 text-right whitespace-nowrap">
                  <div className="inline-flex items-center gap-1">
                    <button type="button" disabled={busy || rIdx === 0} onClick={() => moveRow(rIdx, -1)} className="rounded border border-[var(--rl-border)] p-0.5 disabled:opacity-35 cursor-pointer"><ArrowUp size={10} weight="bold" /></button>
                    <button type="button" disabled={busy || rIdx === section.rows.length - 1} onClick={() => moveRow(rIdx, 1)} className="rounded border border-[var(--rl-border)] p-0.5 disabled:opacity-35 cursor-pointer"><ArrowDown size={10} weight="bold" /></button>
                    <button type="button" disabled={busy} onClick={() => onRequestDeleteRow(r)} aria-label={`Delete row ${r.label}`} className="p-0.5 text-[var(--rl-text-muted)] hover:text-[var(--rl-red)] cursor-pointer"><Trash size={12} weight="bold" /></button>
                  </div>
                </td>
              </tr>
            ))}
            {section.rows.length === 0 && (
              <tr>
                <td colSpan={7} className="py-4 px-3 text-center text-[11.5px] text-[var(--rl-text-muted)]">
                  No rows yet — click <strong>Add Row</strong> to add a custom field.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
