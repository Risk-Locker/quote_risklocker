"use client";

import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { PageLoading } from "@/components/ui/page-loading";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api";
import { ClassListSidebar } from "./ClassListSidebar";
import { InsurerProfilesTab } from "./InsurerProfilesTab";
import { PerClassClausesTab } from "./PerClassClausesTab";
import { TemplateBuilderPane } from "./TemplateBuilderPane";
import type { StudioBootstrapPayload } from "./types";

type StudioTab = "templates" | "clauses" | "insurers";

function resolveStudioTab(raw: string | null): StudioTab {
  if (raw === "clauses" || raw === "insurers") return raw;
  return "templates";
}

export function NonMotorStudioShell() {
  const { toast } = useToast();
  const searchParams = useSearchParams();
  const [tab, setTab] = useState<StudioTab>(resolveStudioTab(searchParams.get("tab")));
  const [data, setData] = useState<StudioBootstrapPayload | null>(null);
  const [selectedClassId, setSelectedClassId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const payload = await api<StudioBootstrapPayload>("/non-motor/studio/bootstrap");
      setData(payload);
      setSelectedClassId((prev) =>
        prev && payload.classes.some((c) => c.id === prev) ? prev : payload.classes[0]?.id || null,
      );
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to load Non-Motor Studio.", "error");
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    void load();
  }, [load]);

  const mutate = useCallback(
    async (path: string, method: "POST" | "PUT" | "PATCH" | "DELETE", body?: unknown, successMsg = "Saved.") => {
      setBusy(true);
      try {
        const updated = await api<StudioBootstrapPayload>(path, {
          method,
          ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
        });
        setData(updated);
        setSelectedClassId((prev) =>
          prev && updated.classes.some((c) => c.id === prev) ? prev : updated.classes[0]?.id || null,
        );
        toast(successMsg, "success");
      } catch (err) {
        toast(err instanceof Error ? err.message : "Studio update failed.", "error");
      } finally {
        setBusy(false);
      }
    },
    [toast],
  );

  if (loading) return <PageLoading />;

  const classes = data?.classes || [];
  const selectedClass = classes.find((c) => c.id === selectedClassId) || classes[0] || null;

  return (
    <div className="space-y-5 pb-24">
      <div>
        <h1 className="text-[28px] font-semibold tracking-tight text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
          Non-Motor Studio
        </h1>
        <p className="mt-1 text-[13.5px] text-[var(--rl-text-muted)]">
          Set up checklists for each insurance type, manage paid perils and clauses, and teach the AI helpful insurer notes in plain English.
        </p>
      </div>

      <nav className="flex max-w-full gap-6 overflow-x-auto border-b border-[var(--rl-border)]" aria-label="Studio sections">
        {([
          { key: "templates", label: `Insurance Types & Checklists (${classes.length})` },
          { key: "clauses", label: `Perils & Clauses (${data?.clause_rules.length || 0})` },
          { key: "insurers", label: `Insurers & Learned Rules (${data?.insurer_profiles.length || 0})` },
        ] as const).map((item) => (
          <button
            key={item.key}
            type="button"
            onClick={() => setTab(item.key)}
            className={`border-b-2 py-3 text-[13px] font-semibold whitespace-nowrap shrink-0 transition-colors cursor-pointer ${
              tab === item.key
                ? "border-[var(--rl-red)] text-[var(--rl-text-strong)]"
                : "border-transparent text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
            }`}
          >
            {item.label}
          </button>
        ))}
      </nav>

      {tab === "templates" && classes.length === 0 && (
        <Card className="p-6 max-w-xl space-y-3">
          <div className="text-[15px] font-bold text-[var(--rl-text-strong)]">No insurance checklists set up yet</div>
          <p className="text-[13px] text-[var(--rl-text-muted)]">
            Load the 9 standard Malaysian commercial Non-Motor insurance types, ready-to-use checklists, insurer notes, and starter rules.
          </p>
          <div>
            <Button
              size="sm"
              variant="primary"
              loading={busy}
              onClick={() => void mutate("/non-motor/studio/seed", "POST", undefined, "Starter Non-Motor checklists loaded.")}
            >
              Load Starter Checklists
            </Button>
          </div>
        </Card>
      )}

      {tab === "templates" && classes.length > 0 && (
        <div className="grid grid-cols-1 lg:grid-cols-[216px_minmax(0,1fr)] xl:grid-cols-[240px_minmax(0,1fr)] gap-4">
          <ClassListSidebar
            classes={classes}
            selectedClassId={selectedClass?.id || null}
            busy={busy}
            onSelectClass={setSelectedClassId}
            onCreateClass={(p) => mutate("/non-motor/studio/classes", "POST", p, "Insurance class created.")}
          />
          <TemplateBuilderPane
            cls={selectedClass}
            busy={busy}
            onUpdateClass={(cid, patch) => mutate(`/non-motor/studio/classes/${encodeURIComponent(cid)}`, "PATCH", patch, "Class updated.")}
            onCreateSection={(cid, p) => mutate(`/non-motor/studio/classes/${encodeURIComponent(cid)}/sections`, "POST", p, "Section added.")}
            onUpdateSection={(sid, patch) => mutate(`/non-motor/studio/sections/${encodeURIComponent(sid)}`, "PATCH", patch, "Section updated.")}
            onDeleteSection={(sid) => mutate(`/non-motor/studio/sections/${encodeURIComponent(sid)}`, "DELETE", undefined, "Section deleted.")}
            onReorderSections={(cid, ids) => mutate(`/non-motor/studio/classes/${encodeURIComponent(cid)}/sections/reorder`, "POST", { ordered_ids: ids }, "Sections reordered.")}
            onCreateRow={(sid, p) => mutate(`/non-motor/studio/sections/${encodeURIComponent(sid)}/rows`, "POST", p, "Row added.")}
            onUpdateRow={(rid, patch) => mutate(`/non-motor/studio/rows/${encodeURIComponent(rid)}`, "PATCH", patch, "Row updated.")}
            onDeleteRow={(rid) => mutate(`/non-motor/studio/rows/${encodeURIComponent(rid)}`, "DELETE", undefined, "Row deleted.")}
            onReorderRows={(sid, ids) => mutate(`/non-motor/studio/sections/${encodeURIComponent(sid)}/rows/reorder`, "POST", { ordered_ids: ids }, "Rows reordered.")}
          />
        </div>
      )}

      {tab === "clauses" && (
        <PerClassClausesTab
          classes={classes}
          rules={data?.clause_rules || []}
          busy={busy}
          onSaveRule={(p) => mutate("/non-motor/studio/clause-rules", "POST", p, "Clause rule saved.")}
          onTogglePrefix={(r) =>
            mutate(
              `/non-motor/studio/clause-rules/${encodeURIComponent(r.id)}`,
              "PUT",
              {
                class_id: r.class_id,
                insurer_slug: r.insurer_slug,
                code: r.code,
                aliases: r.aliases,
                title: r.title,
                charge_type: r.charge_type,
                match_base_prefix: !r.match_base_prefix,
                notes: r.notes,
                is_active: r.is_active,
              },
              `${r.code} family match updated.`,
            )
          }
          onDeleteRule={(id) => mutate(`/non-motor/studio/clause-rules/${encodeURIComponent(id)}`, "DELETE", undefined, "Clause rule removed.")}
        />
      )}

      {tab === "insurers" && (
        <InsurerProfilesTab
          classes={classes}
          profiles={data?.insurer_profiles || []}
          patterns={data?.learned_patterns || []}
          busy={busy}
          onSaveProfile={(p) => mutate("/non-motor/studio/insurer-profiles", "POST", p, "Insurer profile saved.")}
          onDeleteProfile={(id) => mutate(`/non-motor/studio/insurer-profiles/${encodeURIComponent(id)}`, "DELETE", undefined, "Insurer profile removed.")}
          onCoachNewPattern={async (p) => {
            setBusy(true);
            try {
              const res = await api<{ ai_reply: string; studio: StudioBootstrapPayload }>(
                "/non-motor/studio/learned-patterns/coach-new",
                { method: "POST", body: JSON.stringify(p) },
              );
              setData(res.studio);
              toast(res.ai_reply || "AI rule saved.", "success");
              return res.ai_reply || "Rule saved.";
            } catch (err) {
              toast(err instanceof Error ? err.message : "Could not save AI rule.", "error");
              return null;
            } finally {
              setBusy(false);
            }
          }}
          onCoachExistingPattern={async (id, feedback) => {
            setBusy(true);
            try {
              const res = await api<{ ai_reply: string; studio: StudioBootstrapPayload }>(
                `/non-motor/studio/learned-patterns/${encodeURIComponent(id)}/coach`,
                { method: "POST", body: JSON.stringify({ feedback }) },
              );
              setData(res.studio);
              toast(res.ai_reply || "AI rule updated.", "success");
              return res.ai_reply || "Rule updated.";
            } catch (err) {
              toast(err instanceof Error ? err.message : "Could not update AI rule.", "error");
              return null;
            } finally {
              setBusy(false);
            }
          }}
          onSetPatternStatus={(id, status) => mutate(`/non-motor/studio/learned-patterns/${encodeURIComponent(id)}`, "PATCH", { status }, `Rule marked ${status === "approved" ? "Active" : status === "rejected" ? "Off" : status}.`)}
          onDeletePattern={(id) => mutate(`/non-motor/studio/learned-patterns/${encodeURIComponent(id)}`, "DELETE", undefined, "Rule removed.")}
        />
      )}
    </div>
  );
}
