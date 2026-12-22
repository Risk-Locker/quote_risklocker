"use client";

import { useState } from "react";
import { Eye, Plus, SlidersHorizontal } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { TemplatePreviewTable } from "./TemplatePreviewTable";
import { TemplateSectionCard } from "./TemplateSectionCard";
import type {
  StudioCompareMode,
  StudioInsuranceClass,
  StudioSectionKind,
  StudioTemplateRow,
  StudioTemplateSection,
  StudioValueType,
} from "./types";

interface TemplateBuilderPaneProps {
  cls: StudioInsuranceClass | null;
  busy: boolean;
  onUpdateClass: (classId: string, patch: Partial<StudioInsuranceClass>) => Promise<void>;
  onCreateSection: (classId: string, payload: { title: string; section_kind: StudioSectionKind; default_collapsed: boolean }) => Promise<void>;
  onUpdateSection: (sectionId: string, patch: Partial<StudioTemplateSection>) => Promise<void>;
  onDeleteSection: (sectionId: string) => Promise<void>;
  onReorderSections: (classId: string, orderedIds: string[]) => Promise<void>;
  onCreateRow: (sectionId: string, payload: {
    label: string;
    value_type: StudioValueType;
    compare_mode: StudioCompareMode;
    is_must_check: boolean;
    hide_when_empty: boolean;
    ai_extraction_hint: string;
  }) => Promise<void>;
  onUpdateRow: (rowId: string, patch: Partial<StudioTemplateRow>) => Promise<void>;
  onDeleteRow: (rowId: string) => Promise<void>;
  onReorderRows: (sectionId: string, orderedIds: string[]) => Promise<void>;
}

export function TemplateBuilderPane(props: TemplateBuilderPaneProps) {
  const { cls, busy } = props;
  const [previewMode, setPreviewMode] = useState(false);
  const [addingSection, setAddingSection] = useState(false);
  const [secTitle, setSecTitle] = useState("");
  const [secKind, setSecKind] = useState<StudioSectionKind>("scalar_fields");
  const [pendingDeleteSec, setPendingDeleteSec] = useState<StudioTemplateSection | null>(null);
  const [pendingDeleteRow, setPendingDeleteRow] = useState<StudioTemplateRow | null>(null);

  if (!cls) {
    return (
      <Card className="p-8 text-center text-[13px] text-[var(--rl-text-muted)]">
        Select an insurance class on the left to configure its sections and rows.
      </Card>
    );
  }

  async function handleAddSection() {
    if (!cls || !secTitle.trim()) return;
    await props.onCreateSection(cls.id, { title: secTitle.trim(), section_kind: secKind, default_collapsed: false });
    setSecTitle("");
    setAddingSection(false);
  }

  async function moveSection(idx: number, dir: -1 | 1) {
    if (!cls) return;
    const targetIdx = idx + dir;
    if (targetIdx < 0 || targetIdx >= cls.sections.length) return;
    const ids = cls.sections.map((s) => s.id);
    const [moved] = ids.splice(idx, 1);
    ids.splice(targetIdx, 0, moved);
    await props.onReorderSections(cls.id, ids);
  }

  const activeRowsCount = cls.sections.reduce((acc, s) => acc + s.rows.filter((r) => r.is_active).length, 0);

  return (
    <div className="space-y-3.5 min-w-0">
      <Card className="p-4 flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1 min-w-0">
          <div className="flex items-center gap-2">
            <h2 className="text-[18px] font-semibold text-[var(--rl-text-strong)]">{cls.name}</h2>
            <span className="font-mono text-[11px] rounded border border-[var(--rl-border)] bg-[#f8f9fa] px-1.5 py-0.5 text-[var(--rl-text-muted)]">
              {cls.slug}
            </span>
          </div>
          <p className="text-[12.5px] text-[var(--rl-text-muted)]">{cls.description || "Custom Non-Motor insurance class template."}</p>
          <div className="text-[11px] text-[var(--rl-text-muted)] pt-0.5">
            {cls.sections.length} section{cls.sections.length === 1 ? "" : "s"} · {activeRowsCount} active row{activeRowsCount === 1 ? "" : "s"}
            {cls.detection_hints.length > 0 && ` · Hints: ${cls.detection_hints.slice(0, 4).join(", ")}`}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 shrink-0">
          <Button
            size="sm"
            variant={previewMode ? "primary" : "secondary"}
            icon={previewMode ? <SlidersHorizontal size={12} weight="bold" /> : <Eye size={12} weight="bold" />}
            onClick={() => setPreviewMode((v) => !v)}
          >
            {previewMode ? "Back to Builder" : "Preview Table"}
          </Button>
          {!previewMode && (
            <Button size="sm" variant="primary" icon={<Plus size={12} weight="bold" />} onClick={() => setAddingSection((v) => !v)}>
              Add Section
            </Button>
          )}
        </div>
      </Card>

      {addingSection && !previewMode && (
        <Card className="p-3.5 bg-[#f8f9fa] space-y-2.5">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <Input value={secTitle} onChange={(e) => setSecTitle(e.target.value)} placeholder="Section title (e.g. Voyage & Transit Route)" className="h-8 text-[12px]" />
            <select value={secKind} onChange={(e) => setSecKind(e.target.value as StudioSectionKind)} className="h-8 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-[12px]">
              <option value="scalar_fields">Scalar Fields</option>
              <option value="itemized_table">Itemized Schedule Table</option>
              <option value="perils_clauses">Perils & Clauses</option>
              <option value="excesses">Excesses & Deductibles</option>
              <option value="financials">Financial Breakdown</option>
              <option value="endorsements">Endorsements</option>
            </select>
          </div>
          <div className="flex justify-end gap-1.5">
            <Button size="sm" variant="ghost" onClick={() => setAddingSection(false)}>Cancel</Button>
            <Button size="sm" variant="primary" loading={busy} disabled={!secTitle.trim()} onClick={() => void handleAddSection()}>
              Save Section
            </Button>
          </div>
        </Card>
      )}

      {previewMode ? (
        <TemplatePreviewTable cls={cls} />
      ) : (
        <div className="space-y-3">
          {cls.sections.map((sec, idx) => (
            <TemplateSectionCard
              key={sec.id}
              section={sec}
              index={idx}
              totalSections={cls.sections.length}
              busy={busy}
              onMoveSection={(dir) => moveSection(idx, dir)}
              onUpdateSection={(patch) => props.onUpdateSection(sec.id, patch)}
              onRequestDeleteSection={() => setPendingDeleteSec(sec)}
              onCreateRow={(payload) => props.onCreateRow(sec.id, payload)}
              onUpdateRow={props.onUpdateRow}
              onRequestDeleteRow={setPendingDeleteRow}
              onReorderRows={(ids) => props.onReorderRows(sec.id, ids)}
            />
          ))}
        </div>
      )}

      <ConfirmDialog
        open={Boolean(pendingDeleteSec)}
        onOpenChange={(o) => { if (!o) setPendingDeleteSec(null); }}
        title="Delete template section?"
        message={`Remove "${pendingDeleteSec?.title || ""}" and all ${pendingDeleteSec?.rows.length || 0} row(s) inside it?`}
        confirmLabel="Delete Section"
        loading={busy}
        onConfirm={() => {
          const id = pendingDeleteSec?.id;
          setPendingDeleteSec(null);
          if (id) void props.onDeleteSection(id);
        }}
      />

      <ConfirmDialog
        open={Boolean(pendingDeleteRow)}
        onOpenChange={(o) => { if (!o) setPendingDeleteRow(null); }}
        title="Delete template row?"
        message={`Remove "${pendingDeleteRow?.label || ""}" (${pendingDeleteRow?.field_key || ""}) from this insurance template?`}
        confirmLabel="Delete Row"
        loading={busy}
        onConfirm={() => {
          const id = pendingDeleteRow?.id;
          setPendingDeleteRow(null);
          if (id) void props.onDeleteRow(id);
        }}
      />
    </div>
  );
}
