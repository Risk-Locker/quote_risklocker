"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowsClockwise,
  Buildings,
  CalendarBlank,
  Check,
  FloppyDisk,
  Info,
  ListChecks,
  Plus,
  Trash,
  UsersThree,
} from "@phosphor-icons/react";
import { AppShell } from "@/components/app-shell";
import { SettingsNav } from "@/components/settings-nav";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { PageLoading } from "@/components/ui/page-loading";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { formatMalaysiaDateTime } from "@/lib/date-format";

interface InsurerAssignmentRow {
  id: string;
  name: string;
  short_name: string;
  compact_name: string;
  assigned_user_id: string | null;
  assigned_user_name: string | null;
}

interface StaffOption {
  id: string;
  name: string;
  role: string;
}

interface TemplateMatrixSlot {
  scenario: "renewal" | "new";
  scenario_label: string;
  vehicle_bucket: "private_car" | "private_motor" | "commercial";
  bucket_label: string;
  company_ids: string[];
  effective_from: string | null;
  updated_at: string | null;
  updated_by_name: string | null;
}

interface QuoteTemplateWindow {
  id: string;
  name: string;
  policy_start_from: string;
  policy_start_to: string;
  is_active: boolean;
  notes: string | null;
  matching_open_count?: number;
  updated_at: string | null;
  updated_by_name: string | null;
  templates: TemplateMatrixSlot[];
}

interface QuoteSpecialRule {
  id: string;
  window_id: string | null;
  window_name?: string | null;
  customer_account_id: string | null;
  customer_name_pattern: string;
  scenario: "all" | "renewal" | "new";
  vehicle_bucket: "private_car" | "private_motor" | "commercial" | "all";
  company_ids: string[];
  is_active: boolean;
  notes: string | null;
  updated_at?: string | null;
  updated_by_name?: string | null;
}

interface CorporateAccountOption {
  id: string;
  name: string;
}

interface QuoteAssignmentsResponse {
  insurers: InsurerAssignmentRow[];
  staff: StaffOption[];
  windows: QuoteTemplateWindow[];
  special_rules: QuoteSpecialRule[];
  corporate_accounts: CorporateAccountOption[];
  templates: TemplateMatrixSlot[];
  can_edit: boolean;
  sync_summary?: {
    reassigned_tasks: number;
    removed_empty_tasks: number;
  };
}

function makeDefaultSlots(): TemplateMatrixSlot[] {
  const scenarios: Array<{ id: "renewal" | "new"; label: string }> = [
    { id: "renewal", label: "Renewal Quote" },
    { id: "new", label: "New Enquiry" },
  ];
  const buckets: Array<{ id: "private_car" | "private_motor" | "commercial"; label: string }> = [
    { id: "private_car", label: "Private Car" },
    { id: "private_motor", label: "Motorcycle" },
    { id: "commercial", label: "Commercial Vehicle" },
  ];
  const slots: TemplateMatrixSlot[] = [];
  for (const s of scenarios) {
    for (const b of buckets) {
      slots.push({
        scenario: s.id,
        scenario_label: s.label,
        vehicle_bucket: b.id,
        bucket_label: b.label,
        company_ids: [],
        effective_from: null,
        updated_at: null,
        updated_by_name: null,
      });
    }
  }
  return slots;
}

function stableWindowsSignature(windows: QuoteTemplateWindow[]): string {
  return JSON.stringify(
    windows.map((w) => ({
      id: w.id,
      name: w.name,
      policy_start_from: w.policy_start_from,
      policy_start_to: w.policy_start_to,
      is_active: w.is_active,
      notes: w.notes || "",
      templates: (w.templates || []).map((t) => ({
        scenario: t.scenario,
        vehicle_bucket: t.vehicle_bucket,
        company_ids: t.company_ids || [],
      })),
    })),
  );
}

function stableSpecialSignature(rules: QuoteSpecialRule[]): string {
  return JSON.stringify(
    rules.map((r) => ({
      id: r.id,
      window_id: r.window_id || null,
      customer_account_id: r.customer_account_id || null,
      customer_name_pattern: r.customer_name_pattern,
      scenario: r.scenario,
      vehicle_bucket: r.vehicle_bucket,
      company_ids: r.company_ids || [],
      is_active: r.is_active,
      notes: r.notes || "",
    })),
  );
}

export default function SettingsQuoteAssignmentsPage() {
  const { toast } = useToast();
  const [data, setData] = useState<QuoteAssignmentsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [staffMap, setStaffMap] = useState<Record<string, string | null>>({});
  const [windowsDraft, setWindowsDraft] = useState<QuoteTemplateWindow[]>([]);
  const [selectedWindowId, setSelectedWindowId] = useState<string>("");
  const [activeScenario, setActiveScenario] = useState<"renewal" | "new">("renewal");
  const [specialRulesDraft, setSpecialRulesDraft] = useState<QuoteSpecialRule[]>([]);

  const hydrateDraftState = useCallback((res: QuoteAssignmentsResponse) => {
    const nextStaff: Record<string, string | null> = {};
    for (const ins of res.insurers) {
      nextStaff[ins.id] = ins.assigned_user_id ?? null;
    }
    const nextWindows = (res.windows || []).map((w) => ({
      ...w,
      templates: (w.templates || makeDefaultSlots()).map((slot) => ({
        ...slot,
        company_ids: [...(slot.company_ids || [])],
      })),
    }));
    const nextRules = (res.special_rules || []).map((r) => ({
      ...r,
      company_ids: [...(r.company_ids || [])],
    }));
    setStaffMap(nextStaff);
    setWindowsDraft(nextWindows);
    setSelectedWindowId((prev) =>
      nextWindows.some((w) => w.id === prev) ? prev : nextWindows[0]?.id || "",
    );
    setSpecialRulesDraft(nextRules);
  }, []);

  const loadSettings = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api<QuoteAssignmentsResponse>("/settings/quote-assignments");
      setData(res);
      hydrateDraftState(res);
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [hydrateDraftState]);

  useEffect(() => {
    void loadSettings();
  }, [loadSettings]);

  const isDirty = useMemo(() => {
    if (!data) return false;
    for (const ins of data.insurers) {
      if ((staffMap[ins.id] ?? null) !== (ins.assigned_user_id ?? null)) {
        return true;
      }
    }
    if (stableWindowsSignature(windowsDraft) !== stableWindowsSignature(data.windows || [])) {
      return true;
    }
    if (
      stableSpecialSignature(specialRulesDraft) !==
      stableSpecialSignature(data.special_rules || [])
    ) {
      return true;
    }
    return false;
  }, [data, staffMap, windowsDraft, specialRulesDraft]);

  const selectedWindow = useMemo(
    () => windowsDraft.find((w) => w.id === selectedWindowId) || windowsDraft[0] || null,
    [windowsDraft, selectedWindowId],
  );

  const overlapError = useMemo(() => {
    const active = windowsDraft.filter((w) => w.is_active);
    for (let i = 0; i < active.length; i += 1) {
      const a = active[i];
      if (!a.policy_start_from || !a.policy_start_to || a.policy_start_to < a.policy_start_from) {
        return `Window "${a.name || "Untitled"}" must have an End date on or after its Start date.`;
      }
      for (let j = i + 1; j < active.length; j += 1) {
        const b = active[j];
        if (!b.policy_start_from || !b.policy_start_to) continue;
        if (a.policy_start_from <= b.policy_start_to && b.policy_start_from <= a.policy_start_to) {
          return `Active windows "${a.name}" (${a.policy_start_from} → ${a.policy_start_to}) and "${b.name}" (${b.policy_start_from} → ${b.policy_start_to}) overlap.`;
        }
      }
    }
    return null;
  }, [windowsDraft]);

  const canEdit = Boolean(data?.can_edit);

  const handleAddWindow = () => {
    if (!canEdit) return;
    // Suggest starting the day after the latest window end date (defaulting to a 3-month block)
    const sorted = [...windowsDraft].sort((a, b) =>
      a.policy_start_to.localeCompare(b.policy_start_to),
    );
    const lastEnd = sorted[sorted.length - 1]?.policy_start_to;
    let startStr = "2027-03-15";
    let endStr = "2027-06-14";
    if (lastEnd) {
      const d = new Date(`${lastEnd}T00:00:00Z`);
      if (!Number.isNaN(d.getTime())) {
        d.setUTCDate(d.getUTCDate() + 1);
        startStr = d.toISOString().slice(0, 10);
        const dEnd = new Date(d.getTime());
        dEnd.setUTCMonth(dEnd.getUTCMonth() + 3);
        dEnd.setUTCDate(dEnd.getUTCDate() - 1);
        endStr = dEnd.toISOString().slice(0, 10);
      }
    }
    const tmpId = `new-win-${Date.now()}`;
    const nextWin: QuoteTemplateWindow = {
      id: tmpId,
      name: `Window ${windowsDraft.length + 1}`,
      policy_start_from: startStr,
      policy_start_to: endStr,
      is_active: true,
      notes: null,
      templates: makeDefaultSlots(),
      updated_at: null,
      updated_by_name: null,
    };
    setWindowsDraft((prev) => [...prev, nextWin]);
    setSelectedWindowId(tmpId);
  };

  const handleDeleteWindow = (winId: string) => {
    if (!canEdit) return;
    setWindowsDraft((prev) => {
      const next = prev.filter((w) => w.id !== winId);
      if (selectedWindowId === winId) {
        setSelectedWindowId(next[0]?.id || "");
      }
      return next;
    });
    setSpecialRulesDraft((prev) =>
      prev.map((r) => (r.window_id === winId ? { ...r, window_id: null } : r)),
    );
  };

  const updateSelectedWindowField = (
    patch: Partial<Pick<QuoteTemplateWindow, "name" | "policy_start_from" | "policy_start_to" | "is_active">>,
  ) => {
    if (!canEdit || !selectedWindow) return;
    setWindowsDraft((prev) =>
      prev.map((w) => (w.id === selectedWindow.id ? { ...w, ...patch } : w)),
    );
  };

  const toggleCompanyInWindowSlot = (
    scenario: "renewal" | "new",
    bucket: "private_car" | "private_motor" | "commercial",
    companyId: string,
  ) => {
    if (!canEdit || !selectedWindow) return;
    setWindowsDraft((prev) =>
      prev.map((w) => {
        if (w.id !== selectedWindow.id) return w;
        return {
          ...w,
          templates: w.templates.map((slot) => {
            if (slot.scenario !== scenario || slot.vehicle_bucket !== bucket) return slot;
            const exists = slot.company_ids.includes(companyId);
            return {
              ...slot,
              company_ids: exists
                ? slot.company_ids.filter((id) => id !== companyId)
                : [...slot.company_ids, companyId],
            };
          }),
        };
      }),
    );
  };

  const handleAddSpecialRule = () => {
    if (!canEdit) return;
    const tmpId = `new-rule-${Date.now()}`;
    setSpecialRulesDraft((prev) => [
      ...prev,
      {
        id: tmpId,
        window_id: null,
        customer_account_id: null,
        customer_name_pattern: "",
        scenario: "all",
        vehicle_bucket: "commercial",
        company_ids: [],
        is_active: true,
        notes: null,
      },
    ]);
  };

  const updateSpecialRule = (ruleId: string, patch: Partial<QuoteSpecialRule>) => {
    if (!canEdit) return;
    setSpecialRulesDraft((prev) =>
      prev.map((r) => (r.id === ruleId ? { ...r, ...patch } : r)),
    );
  };

  const toggleCompanyInSpecialRule = (ruleId: string, companyId: string) => {
    if (!canEdit) return;
    setSpecialRulesDraft((prev) =>
      prev.map((r) => {
        if (r.id !== ruleId) return r;
        const exists = r.company_ids.includes(companyId);
        return {
          ...r,
          company_ids: exists
            ? r.company_ids.filter((id) => id !== companyId)
            : [...r.company_ids, companyId],
        };
      }),
    );
  };

  const handleSave = async () => {
    if (!data || !data.can_edit || saving) return;
    if (overlapError) {
      setError(overlapError);
      toast(overlapError, "error");
      return;
    }
    for (const r of specialRulesDraft) {
      if (!r.customer_account_id && !r.customer_name_pattern.trim()) {
        const msg = "Every Special Client Rule needs either a selected company or a name pattern.";
        setError(msg);
        toast(msg, "error");
        return;
      }
    }

    setSaving(true);
    setError(null);
    try {
      const insurer_assignments = data.insurers.map((ins) => ({
        insurance_company_id: ins.id,
        assigned_user_id: staffMap[ins.id] || null,
      }));
      const windows = windowsDraft.map((w) => ({
        id: w.id,
        name: w.name.trim(),
        policy_start_from: w.policy_start_from,
        policy_start_to: w.policy_start_to,
        is_active: w.is_active,
        notes: w.notes || null,
        templates: w.templates.map((slot) => ({
          scenario: slot.scenario,
          vehicle_bucket: slot.vehicle_bucket,
          company_ids: slot.company_ids,
        })),
      }));
      const special_rules = specialRulesDraft.map((r) => ({
        id: r.id.startsWith("new-rule-") ? null : r.id,
        window_id: r.window_id || null,
        customer_account_id: r.customer_account_id || null,
        customer_name_pattern: r.customer_name_pattern.trim(),
        scenario: r.scenario,
        vehicle_bucket: r.vehicle_bucket,
        company_ids: r.company_ids,
        is_active: r.is_active,
        notes: r.notes || null,
      }));

      const updated = await api<QuoteAssignmentsResponse>("/settings/quote-assignments", {
        method: "PUT",
        body: JSON.stringify({ insurer_assignments, windows, special_rules }),
      });
      setData(updated);
      hydrateDraftState(updated);
      const reassignedCnt = updated.sync_summary?.reassigned_tasks ?? 0;
      const removedCnt = updated.sync_summary?.removed_empty_tasks ?? 0;
      if (reassignedCnt > 0 || removedCnt > 0) {
        const summaryParts: string[] = [];
        if (reassignedCnt > 0) summaryParts.push(`reassigned ${reassignedCnt} open task(s)`);
        if (removedCnt > 0) summaryParts.push(`removed ${removedCnt} empty unticked slot(s)`);
        toast(
          `Saved (${summaryParts.join(", ")}; Policy Issued & manual overrides untouched).`,
          "success",
        );
      } else {
        toast("Quote windows, special client rules, and staff assignments saved.", "success");
      }
    } catch (err) {
      const msg = apiErrorMessage(err);
      setError(msg);
      toast(msg, "error");
    } finally {
      setSaving(false);
    }
  };

  const scenarioSlots = useMemo(
    () =>
      (selectedWindow?.templates || []).filter((slot) => slot.scenario === activeScenario),
    [selectedWindow, activeScenario],
  );

  return (
    <AppShell>
      <section className="grid gap-6 pb-12">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="text-[30px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
              Quote Assignments
            </h1>
            <p className="text-[14px] text-[var(--rl-text-muted)]">
              Assign staff ownership per insurer, define policy start-date quote windows, and configure special client rules.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => void loadSettings()}
              disabled={loading || saving}
            >
              <ArrowsClockwise size={14} weight="bold" className={loading ? "animate-spin" : ""} />
              Refresh
            </Button>
            {canEdit && (
              <Button
                variant="primary"
                size="sm"
                onClick={() => void handleSave()}
                disabled={!isDirty || saving || Boolean(overlapError)}
                loading={saving}
              >
                <FloppyDisk size={14} weight="bold" />
                Save Changes
              </Button>
            )}
          </div>
        </div>

        <SettingsNav />

        {(error || overlapError) && (
          <div
            role="alert"
            className="rounded-[var(--rl-radius-sm)] bg-[var(--rl-red-light)] px-3 py-2.5 text-[13px] font-semibold text-[var(--rl-red)]"
          >
            {error || overlapError}
          </div>
        )}

        <div className="flex items-start gap-2.5 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] px-4 py-3 text-[12.5px] text-[var(--rl-text)]">
          <Info size={16} weight="bold" className="mt-0.5 shrink-0 text-[var(--rl-text-muted)]" />
          <div className="leading-relaxed">
            <span className="font-semibold text-[var(--rl-text-strong)]">How To Quote automation works:</span>{" "}
            Historical &amp; already-quoted policies keep markers strictly from their uploaded quotations / Cover Notes. Open deals whose{" "}
            <span className="font-semibold">Policy Start Date</span> falls inside an active date window below automatically populate their required insurers (or matching Special Client Rule) and highlight pending staff tasks without blocking any teammate. Deals starting outside active windows remain blank until a new window is enabled or assigned manually.
          </div>
        </div>

        {loading && !data ? (
          <PageLoading />
        ) : data ? (
          <div className="grid gap-6 lg:grid-cols-12 items-start">
            {/* Left: Default Insurer -> Staff Ownership */}
            <Card className="lg:col-span-4 overflow-hidden">
              <div className="border-b border-[var(--rl-border)] px-4 py-3 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <UsersThree size={16} weight="bold" className="text-[var(--rl-text-strong)]" />
                  <div>
                    <h2 className="text-[13.5px] font-bold text-[var(--rl-text-strong)]">
                      Default Insurer Ownership
                    </h2>
                    <p className="text-[11px] text-[var(--rl-text-muted)]">
                      Uploading a quote auto-assigns that insurer on that ledger to the uploader; staff changes here update open non-overridden tasks
                    </p>
                  </div>
                </div>
                <span className="text-[11px] font-mono text-[var(--rl-text-muted)]">
                  {data.insurers.length} insurers
                </span>
              </div>

              <div className="divide-y divide-[var(--rl-border)]">
                {data.insurers.map((ins) => {
                  const selectedUid = staffMap[ins.id] || "";
                  return (
                    <div
                      key={ins.id}
                      className="flex items-center justify-between gap-2 px-4 py-2.5 hover:bg-[var(--rl-surface-subtle)] transition-colors"
                    >
                      <div className="min-w-0">
                        <div className="text-[12.5px] font-bold text-[var(--rl-text-strong)] truncate">
                          {ins.compact_name}
                        </div>
                        <div className="text-[11px] text-[var(--rl-text-muted)] truncate">
                          {ins.name}
                        </div>
                      </div>
                      <select
                        value={selectedUid}
                        disabled={!canEdit}
                        onChange={(e) =>
                          setStaffMap((prev) => ({
                            ...prev,
                            [ins.id]: e.target.value || null,
                          }))
                        }
                        aria-label={`Assign staff for ${ins.name}`}
                        className="h-8 min-w-[132px] max-w-[158px] rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-[12px] font-semibold text-[var(--rl-text-strong)] disabled:opacity-60 cursor-pointer"
                      >
                        <option value="">Unassigned</option>
                        {data.staff.map((st) => (
                          <option key={st.id} value={st.id}>
                            {st.name}
                          </option>
                        ))}
                      </select>
                    </div>
                  );
                })}
              </div>
            </Card>

            {/* Right: Policy Start-Date Windows + Special Client Rules */}
            <div className="lg:col-span-8 grid gap-6">
              {/* Policy Start-Date Quote Windows */}
              <Card className="overflow-hidden">
                <div className="border-b border-[var(--rl-border)] px-4 py-3 flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2">
                    <CalendarBlank size={16} weight="bold" className="text-[var(--rl-text-strong)]" />
                    <div>
                      <h2 className="text-[13.5px] font-bold text-[var(--rl-text-strong)]">
                        Policy Start-Date Quote Windows
                      </h2>
                      <p className="text-[11px] text-[var(--rl-text-muted)]">
                        Only open tenures starting within an active window receive automatic To Quote checklists
                      </p>
                    </div>
                  </div>
                  {canEdit && (
                    <Button size="sm" variant="secondary" onClick={handleAddWindow}>
                      <Plus size={13} weight="bold" />
                      Add Date Window
                    </Button>
                  )}
                </div>

                {/* Window Selector Pills */}
                <div className="border-b border-[var(--rl-border)] bg-[var(--rl-surface-subtle)] px-4 py-2.5 flex flex-wrap items-center gap-2">
                  {windowsDraft.length === 0 ? (
                    <span className="text-xs text-[var(--rl-text-muted)]">
                      No date windows configured. Click &ldquo;Add Date Window&rdquo; to begin.
                    </span>
                  ) : (
                    windowsDraft.map((w) => {
                      const isSel = selectedWindow?.id === w.id;
                      return (
                        <button
                          key={w.id}
                          type="button"
                          onClick={() => setSelectedWindowId(w.id)}
                          className={`inline-flex items-center gap-2 rounded-[var(--rl-radius-sm)] border px-2.5 py-1.5 text-left text-[11.5px] transition-colors cursor-pointer ${
                            isSel
                              ? "border-[#1b1717] bg-[#1b1717] text-white font-bold"
                              : "border-[var(--rl-border)] bg-white text-[var(--rl-text-strong)] hover:border-neutral-400 font-semibold"
                          }`}
                        >
                          <span>{w.name}</span>
                          <span
                            className={`text-[10px] font-mono ${
                              isSel ? "text-neutral-300" : "text-[var(--rl-text-muted)]"
                            }`}
                          >
                            {w.policy_start_from} → {w.policy_start_to}
                          </span>
                          {typeof w.matching_open_count === "number" && (
                            <span
                              className={`rounded-full px-1.5 py-0.2 text-[9.5px] font-mono ${
                                isSel ? "bg-white/15 text-white" : "bg-neutral-100 text-neutral-700"
                              }`}
                            >
                              {w.matching_open_count} open
                            </span>
                          )}
                          {!w.is_active && (
                            <span className="rounded bg-amber-100 px-1 text-[9.5px] font-bold text-amber-900">
                              Paused
                            </span>
                          )}
                        </button>
                      );
                    })
                  )}
                </div>

                {selectedWindow && (
                  <div className="divide-y divide-[var(--rl-border)]">
                    {/* Selected Window Properties */}
                    <div className="p-4 bg-white grid gap-3 sm:grid-cols-12 items-end">
                      <div className="sm:col-span-4 space-y-1">
                        <label className="block text-[10.5px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                          Window Name
                        </label>
                        <input
                          type="text"
                          disabled={!canEdit}
                          value={selectedWindow.name}
                          onChange={(e) => updateSelectedWindowField({ name: e.target.value })}
                          className="h-8 w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2.5 text-xs font-semibold text-[var(--rl-text-strong)]"
                        />
                      </div>
                      <div className="sm:col-span-3 space-y-1">
                        <label className="block text-[10.5px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                          Policy Start From
                        </label>
                        <input
                          type="date"
                          disabled={!canEdit}
                          value={selectedWindow.policy_start_from}
                          onChange={(e) =>
                            updateSelectedWindowField({ policy_start_from: e.target.value })
                          }
                          className="h-8 w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-xs font-mono text-[var(--rl-text-strong)]"
                        />
                      </div>
                      <div className="sm:col-span-3 space-y-1">
                        <label className="block text-[10.5px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                          Policy Start To
                        </label>
                        <input
                          type="date"
                          disabled={!canEdit}
                          value={selectedWindow.policy_start_to}
                          onChange={(e) =>
                            updateSelectedWindowField({ policy_start_to: e.target.value })
                          }
                          className="h-8 w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-xs font-mono text-[var(--rl-text-strong)]"
                        />
                      </div>
                      <div className="sm:col-span-2 flex items-center justify-between gap-2 h-8">
                        <label className="inline-flex items-center gap-1.5 text-xs font-semibold text-[var(--rl-text-strong)] cursor-pointer">
                          <input
                            type="checkbox"
                            disabled={!canEdit}
                            checked={selectedWindow.is_active}
                            onChange={(e) =>
                              updateSelectedWindowField({ is_active: e.target.checked })
                            }
                            className="size-3.5 accent-[#1b1717]"
                          />
                          <span>Active</span>
                        </label>
                        {canEdit && (
                          <button
                            type="button"
                            onClick={() => handleDeleteWindow(selectedWindow.id)}
                            className="p-1.5 rounded text-neutral-400 hover:text-rose-600 hover:bg-rose-50 cursor-pointer"
                            title="Delete date window"
                          >
                            <Trash size={14} weight="bold" />
                          </button>
                        )}
                      </div>
                    </div>

                    {/* Renewal Quote vs New Enquiry Scenario Matrix */}
                    <div className="px-4 py-2.5 flex flex-wrap items-center justify-between gap-3 bg-[#fafafa]">
                      <div className="flex items-center gap-2 text-xs font-bold text-[var(--rl-text-strong)]">
                        <ListChecks size={15} weight="bold" />
                        <span>Insurer Matrix for &ldquo;{selectedWindow.name}&rdquo;</span>
                      </div>

                      <div className="inline-flex bg-[var(--rl-surface-subtle)] p-0.5 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)]">
                        {(
                          [
                            { id: "renewal", label: "Renewal Quote" },
                            { id: "new", label: "New Enquiry" },
                          ] as const
                        ).map((tab) => {
                          const active = activeScenario === tab.id;
                          return (
                            <button
                              key={tab.id}
                              type="button"
                              onClick={() => setActiveScenario(tab.id)}
                              className={`px-3 py-1 rounded-[var(--rl-radius-sm)] text-[12px] font-semibold transition-colors cursor-pointer ${
                                active
                                  ? "bg-[#1b1717] text-white font-bold"
                                  : "text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
                              }`}
                            >
                              {tab.label}
                            </button>
                          );
                        })}
                      </div>
                    </div>

                    {scenarioSlots.map((slot) => {
                      const selectedIds = slot.company_ids || [];
                      return (
                        <div key={`${slot.scenario}:${slot.vehicle_bucket}`} className="p-4 space-y-2.5">
                          <div className="flex flex-wrap items-baseline justify-between gap-2">
                            <div>
                              <div className="text-[13px] font-bold text-[var(--rl-text-strong)]">
                                {slot.bucket_label}
                              </div>
                              <div className="text-[11px] text-[var(--rl-text-muted)]">
                                {selectedIds.length === 0
                                  ? "No required template insurers set"
                                  : `${selectedIds.length} required insurer${selectedIds.length === 1 ? "" : "s"}`}
                              </div>
                            </div>
                            {slot.updated_at && (
                              <div className="text-[10.5px] text-[var(--rl-text-muted)] font-mono">
                                Updated {formatMalaysiaDateTime(slot.updated_at)}
                                {slot.updated_by_name ? ` · ${slot.updated_by_name}` : ""}
                              </div>
                            )}
                          </div>

                          <div className="flex flex-wrap gap-1.5">
                            {data.insurers.map((ins) => {
                              const isSelected = selectedIds.includes(ins.id);
                              const ownerName =
                                data.staff.find((s) => s.id === staffMap[ins.id])?.name || null;
                              return (
                                <button
                                  key={ins.id}
                                  type="button"
                                  disabled={!canEdit}
                                  onClick={() =>
                                    toggleCompanyInWindowSlot(
                                      slot.scenario,
                                      slot.vehicle_bucket,
                                      ins.id,
                                    )
                                  }
                                  className={`inline-flex items-center gap-1.5 rounded-[var(--rl-radius-sm)] border px-2.5 py-1 text-[12px] font-semibold transition-all cursor-pointer disabled:opacity-60 ${
                                    isSelected
                                      ? "border-[#1b1717] bg-[#1b1717] text-white shadow-2xs"
                                      : "border-[var(--rl-border)] bg-white text-[var(--rl-text)] hover:border-neutral-400"
                                  }`}
                                  title={`${ins.name}${ownerName ? ` · Default PIC: ${ownerName}` : ""}`}
                                >
                                  {isSelected && <Check size={11} weight="bold" className="shrink-0" />}
                                  <span>{ins.compact_name}</span>
                                  {ownerName && (
                                    <span
                                      className={`text-[10px] ${
                                        isSelected ? "text-neutral-300" : "text-neutral-400"
                                      }`}
                                    >
                                      · {ownerName}
                                    </span>
                                  )}
                                </button>
                              );
                            })}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </Card>

              {/* Special Client / Company Override Rules */}
              <Card className="overflow-hidden">
                <div className="border-b border-[var(--rl-border)] px-4 py-3 flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2">
                    <Buildings size={16} weight="bold" className="text-[var(--rl-text-strong)]" />
                    <div>
                      <h2 className="text-[13.5px] font-bold text-[var(--rl-text-strong)]">
                        Special Client &amp; Fleet Rules
                      </h2>
                      <p className="text-[11px] text-[var(--rl-text-muted)]">
                        Override insurers for specific corporate fleets or clients within active date windows (e.g., CSH Bakery Commercial → QBE &amp; Kurnia)
                      </p>
                    </div>
                  </div>
                  {canEdit && (
                    <Button size="sm" variant="secondary" onClick={handleAddSpecialRule}>
                      <Plus size={13} weight="bold" />
                      Add Special Rule
                    </Button>
                  )}
                </div>

                {specialRulesDraft.length === 0 ? (
                  <div className="p-6 text-center text-xs text-[var(--rl-text-muted)]">
                    No special client overrides configured yet.
                  </div>
                ) : (
                  <div className="divide-y divide-[var(--rl-border)]">
                    {specialRulesDraft.map((rule) => (
                      <div key={rule.id} className="p-4 space-y-3">
                        <div className="grid gap-2.5 sm:grid-cols-12 items-end">
                          <div className="sm:col-span-4 space-y-1">
                            <label className="block text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                              Linked Company (Optional)
                            </label>
                            <select
                              disabled={!canEdit}
                              value={rule.customer_account_id || ""}
                              onChange={(e) => {
                                const cid = e.target.value || null;
                                const acc = (data.corporate_accounts || []).find(
                                  (a) => a.id === cid,
                                );
                                updateSpecialRule(rule.id, {
                                  customer_account_id: cid,
                                  customer_name_pattern:
                                    rule.customer_name_pattern || acc?.name || "",
                                });
                              }}
                              className="h-8 w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-xs font-medium text-[var(--rl-text-strong)]"
                            >
                              <option value="">Any matching name...</option>
                              {(data.corporate_accounts || []).map((acc) => (
                                <option key={acc.id} value={acc.id}>
                                  {acc.name}
                                </option>
                              ))}
                            </select>
                          </div>

                          <div className="sm:col-span-3 space-y-1">
                            <label className="block text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                              Name Match Keyword
                            </label>
                            <input
                              type="text"
                              disabled={!canEdit}
                              placeholder="e.g. CSH BAKERY"
                              value={rule.customer_name_pattern}
                              onChange={(e) =>
                                updateSpecialRule(rule.id, {
                                  customer_name_pattern: e.target.value,
                                })
                              }
                              className="h-8 w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2.5 text-xs font-semibold text-[var(--rl-text-strong)]"
                            />
                          </div>

                          <div className="sm:col-span-2 space-y-1">
                            <label className="block text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                              Vehicle Type
                            </label>
                            <select
                              disabled={!canEdit}
                              value={rule.vehicle_bucket}
                              onChange={(e) =>
                                updateSpecialRule(rule.id, {
                                  vehicle_bucket: e.target.value as QuoteSpecialRule["vehicle_bucket"],
                                })
                              }
                              className="h-8 w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-xs font-medium"
                            >
                              <option value="commercial">Commercial</option>
                              <option value="private_car">Private Car</option>
                              <option value="private_motor">Motorcycle</option>
                              <option value="all">All Vehicles</option>
                            </select>
                          </div>

                          <div className="sm:col-span-2 space-y-1">
                            <label className="block text-[10px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
                              Scenario / Window
                            </label>
                            <select
                              disabled={!canEdit}
                              value={rule.scenario}
                              onChange={(e) =>
                                updateSpecialRule(rule.id, {
                                  scenario: e.target.value as QuoteSpecialRule["scenario"],
                                })
                              }
                              className="h-8 w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-xs font-medium"
                            >
                              <option value="all">All (Renewal &amp; New)</option>
                              <option value="renewal">Renewal Only</option>
                              <option value="new">New Enquiry Only</option>
                            </select>
                          </div>

                          <div className="sm:col-span-1 flex items-center justify-end gap-1.5 h-8">
                            <input
                              type="checkbox"
                              disabled={!canEdit}
                              checked={rule.is_active}
                              onChange={(e) =>
                                updateSpecialRule(rule.id, { is_active: e.target.checked })
                              }
                              title="Rule active"
                              className="size-3.5 accent-[#1b1717] cursor-pointer"
                            />
                            {canEdit && (
                              <button
                                type="button"
                                onClick={() =>
                                  setSpecialRulesDraft((prev) =>
                                    prev.filter((r) => r.id !== rule.id),
                                  )
                                }
                                className="p-1.5 rounded text-neutral-400 hover:text-rose-600 hover:bg-rose-50 cursor-pointer"
                                title="Remove special rule"
                              >
                                <Trash size={13} weight="bold" />
                              </button>
                            )}
                          </div>
                        </div>

                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="text-[10.5px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)] mr-1">
                            Insurers:
                          </span>
                          {data.insurers.map((ins) => {
                            const isSel = rule.company_ids.includes(ins.id);
                            const ownerName =
                              data.staff.find((s) => s.id === staffMap[ins.id])?.name || null;
                            return (
                              <button
                                key={ins.id}
                                type="button"
                                disabled={!canEdit}
                                onClick={() => toggleCompanyInSpecialRule(rule.id, ins.id)}
                                className={`inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] border px-2 py-0.5 text-[11.5px] font-semibold transition-all cursor-pointer disabled:opacity-60 ${
                                  isSel
                                    ? "border-[#1b1717] bg-[#1b1717] text-white"
                                    : "border-[var(--rl-border)] bg-white text-[var(--rl-text)] hover:border-neutral-400"
                                }`}
                              >
                                {isSel && <Check size={10} weight="bold" />}
                                <span>{ins.compact_name}</span>
                                {ownerName && (
                                  <span
                                    className={`text-[9.5px] ${
                                      isSel ? "text-neutral-300" : "text-neutral-400"
                                    }`}
                                  >
                                    · {ownerName}
                                  </span>
                                )}
                              </button>
                            );
                          })}
                          <select
                            disabled={!canEdit}
                            value={rule.window_id || ""}
                            onChange={(e) =>
                              updateSpecialRule(rule.id, { window_id: e.target.value || null })
                            }
                            aria-label="Window scope"
                            className="ml-auto h-7 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-surface-subtle)] px-2 text-[11px] font-medium text-[var(--rl-text)]"
                          >
                            <option value="">All active date windows</option>
                            {windowsDraft.map((w) => (
                              <option key={w.id} value={w.id}>
                                Window: {w.name}
                              </option>
                            ))}
                          </select>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            </div>
          </div>
        ) : null}
      </section>
    </AppShell>
  );
}
