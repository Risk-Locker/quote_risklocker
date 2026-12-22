"use client";

import { useState } from "react";
import { ArrowDown, ArrowUp, Plus, Trash } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  COMPARE_MODE_OPTIONS,
  getSectionKindLabel,
  VALUE_TYPE_OPTIONS,
} from "./studio-labels";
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
          <Badge variant="default">{getSectionKindLabel(section.section_kind)}</Badge>
          <span className="text-[11px] text-[var(--rl-text-muted)]">{section.rows.length} {section.rows.length === 1 ? "field" : "fields"}</span>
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
            Add Field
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
        <div className="border-b border-[var(--rl-border)] bg-[#fcfcfd] px-3.5 py-3 space-y-2.5">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <label className="space-y-1">
              <span className="text-[10.5px] font-semibold text-[var(--rl-text-muted)]">Field Name</span>
              <Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="e.g. Retroactive Date" className="h-8 text-[12px]" />
            </label>
            <label className="space-y-1">
              <span className="text-[10.5px] font-semibold text-[var(--rl-text-muted)]">Kind of Info</span>
              <select value={valueType} onChange={(e) => setValueType(e.target.value as StudioValueType)} className="h-8 w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-[12px]">
                {VALUE_TYPE_OPTIONS.map((vt) => <option key={vt.value} value={vt.value}>{vt.label}</option>)}
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-[10.5px] font-semibold text-[var(--rl-text-muted)]">How to Check</span>
              <select value={compareMode} onChange={(e) => setCompareMode(e.target.value as StudioCompareMode)} className="h-8 w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-[12px]">
                {COMPARE_MODE_OPTIONS.map((cm) => <option key={cm.value} value={cm.value}>{cm.label}</option>)}
              </select>
            </label>
          </div>
          <p className="text-[11px] text-[var(--rl-text-muted)]">
            {COMPARE_MODE_OPTIONS.find((cm) => cm.value === compareMode)?.helper}
          </p>
          <label className="block space-y-1">
            <span className="text-[10.5px] font-semibold text-[var(--rl-text-muted)]">Note for AI</span>
            <Input value={aiHint} onChange={(e) => setAiHint(e.target.value)} placeholder="Tell the AI where to look on the PDF or what to ignore" className="h-8 text-[12px]" />
          </label>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-4 text-[11.5px]">
              <label className="inline-flex items-center gap-1.5 cursor-pointer">
                <input type="checkbox" checked={mustCheck} onChange={(e) => setMustCheck(e.target.checked)} />
                Required for Green Light
              </label>
              <label className="inline-flex items-center gap-1.5 cursor-pointer">
                <input type="checkbox" checked={hideEmpty} onChange={(e) => setHideEmpty(e.target.checked)} />
                Hide When Blank
              </label>
            </div>
            <div className="flex items-center gap-1.5">
              <Button size="sm" variant="ghost" onClick={() => setAddingRow(false)}>Cancel</Button>
              <Button size="sm" variant="primary" loading={busy} disabled={!label.trim()} onClick={() => void submitNewRow()}>
                Save Field
              </Button>
            </div>
          </div>
        </div>
      )}

      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse text-[12px]">
          <thead>
            <tr className="border-b border-[var(--rl-border)]/70 bg-white text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              <th className="py-2 px-2" title="What you see on the comparison table">Field Name</th>
              <th className="py-2 px-1.5" title="Helps format and compare this info properly">Kind of Info</th>
              <th className="py-2 px-1.5" title="How strictly to compare last year vs renewal">How to Check</th>
              <th className="py-2 px-1.5 text-center" title="Must pass before policy gets a Green Light">Required for Green Light</th>
              <th className="py-2 px-1.5 text-center" title="Auto-hide when not printed on the PDF">Hide When Blank</th>
              <th className="py-2 px-1.5" title="Tell the AI where to look or what to ignore">Note for AI</th>
              <th className="py-2 px-2 text-right">Move / Remove</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--rl-border)]/60">
            {section.rows.map((r, rIdx) => (
              <tr key={r.id} className={!r.is_active ? "opacity-50 bg-[#f8f9fa]" : ""}>
                <td className="py-2 px-2 font-medium text-[var(--rl-text-strong)]" title={`Field Name: ${r.label}`}>
                  <div>{r.label}</div>
                </td>
                <td className="py-2 px-1.5">
                  <select
                    aria-label={`Kind of Info for ${r.label}`}
                    value={r.value_type}
                    onChange={(e) => void onUpdateRow(r.id, { value_type: e.target.value as StudioValueType })}
                    className="w-full max-w-[96px] rounded border border-[var(--rl-border)] bg-white px-1 py-0.5 text-[11px]"
                  >
                    {VALUE_TYPE_OPTIONS.map((vt) => <option key={vt.value} value={vt.value} title={vt.helper}>{vt.label}</option>)}
                  </select>
                </td>
                <td className="py-2 px-1.5">
                  <select
                    aria-label={`How to Check for ${r.label}`}
                    value={r.compare_mode}
                    onChange={(e) => void onUpdateRow(r.id, { compare_mode: e.target.value as StudioCompareMode })}
                    className="w-full max-w-[200px] rounded border border-[var(--rl-border)] bg-white px-1 py-0.5 text-[11px]"
                  >
                    {COMPARE_MODE_OPTIONS.map((cm) => <option key={cm.value} value={cm.value} title={cm.helper}>{cm.label}</option>)}
                  </select>
                </td>
                <td className="py-2 px-1.5 text-center">
                  <input type="checkbox" aria-label={`Required for Green Light: ${r.label}`} checked={r.is_must_check} onChange={() => void onUpdateRow(r.id, { is_must_check: !r.is_must_check })} />
                </td>
                <td className="py-2 px-1.5 text-center">
                  <input type="checkbox" aria-label={`Hide When Blank: ${r.label}`} checked={r.hide_when_empty} onChange={() => void onUpdateRow(r.id, { hide_when_empty: !r.hide_when_empty })} />
                </td>
                <td className="py-2 px-1.5 max-w-[140px]">
                  <span className="text-[11px] text-[var(--rl-text-muted)] line-clamp-2" title={r.ai_extraction_hint}>
                    {r.ai_extraction_hint || "—"}
                  </span>
                </td>
                <td className="py-2 px-2 text-right whitespace-nowrap">
                  <div className="inline-flex items-center gap-1">
                    <button type="button" title="Move up" aria-label={`Move ${r.label} up`} disabled={busy || rIdx === 0} onClick={() => moveRow(rIdx, -1)} className="rounded border border-[var(--rl-border)] p-0.5 disabled:opacity-35 cursor-pointer"><ArrowUp size={10} weight="bold" /></button>
                    <button type="button" title="Move down" aria-label={`Move ${r.label} down`} disabled={busy || rIdx === section.rows.length - 1} onClick={() => moveRow(rIdx, 1)} className="rounded border border-[var(--rl-border)] p-0.5 disabled:opacity-35 cursor-pointer"><ArrowDown size={10} weight="bold" /></button>
                    <button type="button" title="Remove field" disabled={busy} onClick={() => onRequestDeleteRow(r)} aria-label={`Remove ${r.label}`} className="p-0.5 text-[var(--rl-text-muted)] hover:text-[var(--rl-red)] cursor-pointer"><Trash size={12} weight="bold" /></button>
                  </div>
                </td>
              </tr>
            ))}
            {section.rows.length === 0 && (
              <tr>
                <td colSpan={7} className="py-4 px-3 text-center text-[11.5px] text-[var(--rl-text-muted)]">
                  No fields yet — click <strong>Add Field</strong> to add one.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
