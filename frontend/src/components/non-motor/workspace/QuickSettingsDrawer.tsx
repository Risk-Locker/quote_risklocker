"use client";

import { useEffect, useState } from "react";
import { Eye, EyeSlash, FloppyDisk, Plus, X } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api";
import { hasPortalAdmin, useAuth } from "@/lib/auth";
import { COMPARE_MODE_OPTIONS, VALUE_TYPE_OPTIONS } from "../studio/studio-labels";
import type { StudioCompareMode, StudioValueType } from "../studio/types";
import type { NonMotorBlueprintRow, NonMotorSessionDetail, NonMotorSlotKey } from "../types";
import { ClassBlueprintPicker } from "./ClassBlueprintPicker";

interface QuickSettingsDrawerProps {
  open: boolean;
  onClose: () => void;
  session: NonMotorSessionDetail;
  sampleMode: boolean;
  busy: boolean;
  onUpdateSessionClasses?: (classIds: string[]) => Promise<boolean>;
  onPatchRowOverride?: (payload: {
    row_key: string;
    hidden?: boolean;
    note?: string | null;
    fixed_values?: Partial<Record<NonMotorSlotKey, string | null>>;
  }) => Promise<boolean>;
  onRefreshSession: () => Promise<void>;
}

export function QuickSettingsDrawer({
  open,
  onClose,
  session,
  sampleMode,
  busy,
  onUpdateSessionClasses,
  onPatchRowOverride,
  onRefreshSession,
}: QuickSettingsDrawerProps) {
  const { user } = useAuth();
  const { toast } = useToast();
  const isAdmin = hasPortalAdmin(user, "non_motor");
  const locked = Boolean(session.final_locked_at);
  const sections = (session.comparison_summary?.blueprint_sections || []).filter((s) => s.rows.length > 0);

  const [savingId, setSavingId] = useState<string | null>(null);
  const [hintDrafts, setHintDrafts] = useState<Record<string, string>>({});
  const [addingOpen, setAddingOpen] = useState(false);
  const [newSecId, setNewSecId] = useState("");
  const [newLabel, setNewLabel] = useState("");
  const [newType, setNewType] = useState<StudioValueType>("text");
  const [newCompare, setNewCompare] = useState<StudioCompareMode>("semantic");
  const [newMust, setNewMust] = useState(true);
  const [newHint, setNewHint] = useState("");

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const editableSections = sections.filter((s) => Boolean(s.section_id));
  const activeSecId = newSecId || editableSections[0]?.section_id || "";

  if (!open) return null;

  async function toggleRequired(row: NonMotorBlueprintRow) {
    if (!isAdmin || !row.row_id || locked || sampleMode) return;
    setSavingId(row.row_id);
    try {
      await api(`/non-motor/studio/rows/${encodeURIComponent(row.row_id)}`, {
        method: "PATCH",
        body: JSON.stringify({ is_must_check: !row.is_must_check }),
      });
      await onRefreshSession();
      toast(`"${row.label}" ${row.is_must_check ? "removed from" : "added to"} Required for Green Light.`, "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not update required setting.", "error");
    } finally {
      setSavingId(null);
    }
  }

  async function saveNote(row: NonMotorBlueprintRow) {
    const draft = (hintDrafts[row.field_key] ?? row.ai_extraction_hint ?? row.override_note ?? "").trim();
    setSavingId(row.field_key);
    try {
      if (isAdmin && row.row_id && !sampleMode) {
        await api(`/non-motor/studio/rows/${encodeURIComponent(row.row_id)}`, {
          method: "PATCH",
          body: JSON.stringify({ ai_extraction_hint: draft }),
        });
        await onRefreshSession();
        toast(`Saved Note for AI on "${row.label}".`, "success");
      } else if (onPatchRowOverride && !locked && !sampleMode) {
        await onPatchRowOverride({ row_key: row.field_key, note: draft || null });
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not save Note for AI.", "error");
    } finally {
      setSavingId(null);
    }
  }

  async function addCustomField() {
    if (!isAdmin || !activeSecId || !newLabel.trim() || sampleMode) return;
    setSavingId("new-row");
    try {
      await api(`/non-motor/studio/sections/${encodeURIComponent(activeSecId)}/rows`, {
        method: "POST",
        body: JSON.stringify({
          label: newLabel.trim(),
          value_type: newType,
          compare_mode: newCompare,
          is_must_check: newMust,
          hide_when_empty: true,
          ai_extraction_hint: newHint.trim(),
        }),
      });
      setNewLabel("");
      setNewHint("");
      setAddingOpen(false);
      await onRefreshSession();
      toast("Custom field added and ready to check.", "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not add custom field.", "error");
    } finally {
      setSavingId(null);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label="Customize Checks">
      <div className="absolute inset-0 bg-black/25" onClick={onClose} />
      <aside className="relative z-10 flex h-dvh w-[min(94vw,460px)] flex-col border-l border-[var(--rl-border)] bg-white shadow-[var(--rl-shadow-lift)]">
        <div className="flex items-start justify-between gap-3 border-b border-[var(--rl-border)] px-4 py-3 shrink-0">
          <div>
            <h2 className="text-[15px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
              Customize Checks &amp; Rules
            </h2>
            <p className="text-[11.5px] text-[var(--rl-text-muted)]">
              Turn rows on/off, update Green Light requirements, or leave a Note for AI without leaving this policy.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close Customize Checks"
            className="rounded-[4px] p-1 text-[var(--rl-text-muted)] hover:bg-[var(--rl-bg)] hover:text-[var(--rl-text-strong)] cursor-pointer"
          >
            <X size={16} weight="bold" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto overscroll-contain px-4 py-3 space-y-4">
          {!sampleMode && onUpdateSessionClasses && (session.available_classes?.length || 0) > 0 && (
            <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[#f8f9fa] p-3 flex items-center justify-between gap-2">
              <span className="text-[12px] font-bold text-[var(--rl-text-strong)]">Insurance Type</span>
              <ClassBlueprintPicker
                availableClasses={session.available_classes || []}
                selectedClassIds={session.class_ids || []}
                locked={locked}
                busy={busy}
                onSave={onUpdateSessionClasses}
              />
            </div>
          )}

          {locked && (
            <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[#f8f9fa] px-3 py-2 text-[11.5px] text-[var(--rl-text-muted)]">
              This policy is locked as final. Unlock it first to change rows or settings.
            </div>
          )}

          {isAdmin && editableSections.length > 0 && !locked && !sampleMode && (
            <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[#fafafa] p-3 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[12px] font-bold text-[var(--rl-text-strong)]">Add a Custom Field</span>
                <Button size="sm" variant="secondary" icon={<Plus size={11} weight="bold" />} onClick={() => setAddingOpen((v) => !v)}>
                  {addingOpen ? "Close" : "New Field"}
                </Button>
              </div>
              {addingOpen && (
                <div className="space-y-2 pt-1">
                  <select
                    value={activeSecId}
                    onChange={(e) => setNewSecId(e.target.value)}
                    aria-label="Section"
                    className="h-8 w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-[12px]"
                  >
                    {editableSections.map((s) => (
                      <option key={s.section_id} value={s.section_id || ""}>{s.title}</option>
                    ))}
                  </select>
                  <Input value={newLabel} onChange={(e) => setNewLabel(e.target.value)} placeholder="Field Name (e.g. Retroactive Date)" className="h-8 text-[12px]" />
                  <div className="grid grid-cols-2 gap-2">
                    <select value={newType} onChange={(e) => setNewType(e.target.value as StudioValueType)} className="h-8 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-[11.5px]">
                      {VALUE_TYPE_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                    </select>
                    <select value={newCompare} onChange={(e) => setNewCompare(e.target.value as StudioCompareMode)} className="h-8 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-[11.5px]">
                      {COMPARE_MODE_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                    </select>
                  </div>
                  <Input value={newHint} onChange={(e) => setNewHint(e.target.value)} placeholder="Note for AI (where to look on the PDF)" className="h-8 text-[12px]" />
                  <label className="flex items-center gap-2 text-[11.5px] text-[var(--rl-text)] cursor-pointer">
                    <input type="checkbox" checked={newMust} onChange={(e) => setNewMust(e.target.checked)} />
                    Required for Green Light
                  </label>
                  <Button size="sm" variant="primary" loading={savingId === "new-row"} disabled={!newLabel.trim()} onClick={() => void addCustomField()}>
                    Save Field
                  </Button>
                </div>
              )}
            </div>
          )}

          {sections.length === 0 ? (
            <div className="rounded-[var(--rl-radius-sm)] border border-dashed border-[var(--rl-border)] p-4 text-[12px] text-[var(--rl-text-muted)]">
              Pick an Insurance Type above first to customize its checklist rows.
            </div>
          ) : (
            sections.map((sec) => (
              <div key={sec.slug} className="space-y-1.5">
                <div className="text-[11px] font-bold uppercase tracking-[0.06em] text-[var(--rl-text-muted)] border-b border-[var(--rl-border)] pb-1">
                  {sec.title}
                </div>
                {sec.rows.map((row) => {
                  const draft = hintDrafts[row.field_key] ?? row.ai_extraction_hint ?? row.override_note ?? "";
                  const dirty = draft.trim() !== (row.ai_extraction_hint ?? row.override_note ?? "").trim();
                  const rowBusy = busy || savingId === row.row_id || savingId === row.field_key;
                  return (
                    <div key={`${sec.slug}:${row.field_key}`} className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)]/80 p-2.5 space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className={`text-[12.5px] font-semibold truncate ${row.is_hidden ? "text-[var(--rl-text-muted)] line-through" : "text-[var(--rl-text-strong)]"}`}>
                          {row.label}
                        </span>
                        <div className="flex items-center gap-1.5 shrink-0">
                          <button
                            type="button"
                            disabled={rowBusy || locked || sampleMode || !onPatchRowOverride}
                            onClick={() => void onPatchRowOverride?.({ row_key: row.field_key, hidden: !row.user_hidden })}
                            title={row.user_hidden ? "Show row on this deal" : "Hide row on this deal"}
                            className="inline-flex items-center gap-1 rounded-[4px] border border-[var(--rl-border)] px-1.5 py-0.5 text-[10.5px] font-semibold text-[var(--rl-text-strong)] hover:border-[var(--rl-black)] disabled:opacity-45 cursor-pointer"
                          >
                            {row.user_hidden ? <Eye size={11} weight="bold" /> : <EyeSlash size={11} weight="bold" />}
                            {row.user_hidden ? "Show" : "Hide"}
                          </button>
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                        {isAdmin && row.row_id ? (
                          <label className="inline-flex items-center gap-1.5 cursor-pointer text-[var(--rl-text)]">
                            <input
                              type="checkbox"
                              checked={Boolean(row.is_must_check)}
                              disabled={rowBusy || locked || sampleMode}
                              onChange={() => void toggleRequired(row)}
                            />
                            Required for Green Light
                          </label>
                        ) : (
                          <span className="text-[10.5px] text-[var(--rl-text-muted)]">
                            {row.is_must_check ? "Required for Green Light" : "Optional check"}
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-1.5">
                        <Input
                          value={draft}
                          disabled={rowBusy || locked || sampleMode}
                          onChange={(e) => setHintDrafts((prev) => ({ ...prev, [row.field_key]: e.target.value }))}
                          placeholder="Note for AI (e.g. Check invoice on last page)…"
                          className="h-7 text-[11.5px]"
                        />
                        <Button
                          size="sm"
                          variant={dirty ? "primary" : "secondary"}
                          disabled={rowBusy || locked || sampleMode || !dirty}
                          icon={<FloppyDisk size={11} weight="bold" />}
                          onClick={() => void saveNote(row)}
                        >
                          Save
                        </Button>
                      </div>
                    </div>
                  );
                })}
              </div>
            ))
          )}
        </div>
      </aside>
    </div>
  );
}
