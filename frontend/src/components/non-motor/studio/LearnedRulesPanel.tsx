"use client";

import { useMemo, useState } from "react";
import { CaretDown, CaretRight, ChatCircleText, Check, Sparkle, Trash, X } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { PATTERN_TYPE_LABELS } from "./studio-labels";
import type { StudioInsuranceClass, StudioInsurerProfile, StudioLearnedPattern, StudioPatternStatus } from "./types";

type RuleFilter = "all" | "active" | "auto" | "disabled";

interface RevisionEntry {
  title?: string;
  instruction?: string;
  status?: string;
  feedback?: string;
  revised_by?: string | null;
  revised_at?: string | null;
}

interface LearnedRulesPanelProps {
  classes: StudioInsuranceClass[];
  profiles: StudioInsurerProfile[];
  patterns: StudioLearnedPattern[];
  busy: boolean;
  onCoachNew: (payload: {
    feedback: string;
    insurer_profile_id: string | null;
    class_id: string | null;
  }) => Promise<string | null>;
  onCoachExisting: (patternId: string, feedback: string) => Promise<string | null>;
  onSetPatternStatus: (id: string, status: StudioPatternStatus) => Promise<void>;
  onDeletePattern: (id: string) => Promise<void>;
}

export function LearnedRulesPanel(props: LearnedRulesPanelProps) {
  const [filter, setFilter] = useState<RuleFilter>("all");
  const [newInsId, setNewInsId] = useState("");
  const [newClsId, setNewClsId] = useState("");
  const [newFeedback, setNewFeedback] = useState("");
  const [newReply, setNewReply] = useState<string | null>(null);

  const [coachingId, setCoachingId] = useState<string | null>(null);
  const [coachDraft, setCoachDraft] = useState("");
  const [coachReplies, setCoachReplies] = useState<Record<string, string>>({});
  const [expandedHistory, setExpandedHistory] = useState<Record<string, boolean>>({});

  const filtered = useMemo(() => {
    return props.patterns.filter((pt) => {
      const ev = pt.sample_evidence || {};
      if (filter === "active") return pt.status === "approved";
      if (filter === "auto") return Boolean(ev.auto_learned);
      if (filter === "disabled") return pt.status === "rejected";
      return true;
    });
  }, [props.patterns, filter]);

  async function submitTeachNew() {
    if (!newFeedback.trim()) return;
    const reply = await props.onCoachNew({
      feedback: newFeedback.trim(),
      insurer_profile_id: newInsId || null,
      class_id: newClsId || null,
    });
    if (reply) {
      setNewReply(reply);
      setNewFeedback("");
    }
  }

  async function submitCoachExisting(patternId: string) {
    if (!coachDraft.trim()) return;
    const reply = await props.onCoachExisting(patternId, coachDraft.trim());
    if (reply) {
      setCoachReplies((prev) => ({ ...prev, [patternId]: reply }));
      setCoachDraft("");
      setCoachingId(null);
    }
  }

  return (
    <div className="space-y-3">
      <Card className="p-4 space-y-2.5 border-[var(--rl-border)]">
        <div className="flex items-center gap-1.5 text-[13.5px] font-bold text-[var(--rl-text-strong)]">
          <Sparkle size={15} weight="fill" className="text-[var(--rl-red)]" />
          Teach AI a Rule in Plain English
        </div>
        <p className="text-[11.5px] text-[var(--rl-text-muted)] leading-snug">
          Write it just like explaining to a teammate — no technical terms needed. It activates right away and you can change or turn it off anytime.
        </p>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <select
            value={newInsId}
            onChange={(e) => setNewInsId(e.target.value)}
            className="h-8 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-[12px]"
          >
            <option value="">All Insurers</option>
            {props.profiles.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <select
            value={newClsId}
            onChange={(e) => setNewClsId(e.target.value)}
            className="h-8 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-[12px]"
          >
            <option value="">All Classes</option>
            {props.classes.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </div>
        <textarea
          rows={2}
          value={newFeedback}
          onChange={(e) => setNewFeedback(e.target.value)}
          placeholder='Example: "When Liberty sends a CAR PDF, always read Total Due from the Tax Invoice on the last page, not the RM 0.00 cover endorsement."'
          className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] p-2 text-[12px]"
        />
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Button
            size="sm"
            variant="primary"
            loading={props.busy}
            disabled={!newFeedback.trim()}
            icon={<Sparkle size={12} weight="bold" />}
            onClick={() => void submitTeachNew()}
          >
            Teach AI
          </Button>
          {newReply && (
            <span className="text-[11.5px] font-medium text-[#15803d] bg-[#ecfdf5] border border-[#a7f3d0] rounded px-2 py-1">
              {newReply}
            </span>
          )}
        </div>
      </Card>

      <div className="flex flex-wrap items-center gap-1.5">
        {([
          { key: "all", label: `All (${props.patterns.length})` },
          { key: "active", label: "Active" },
          { key: "auto", label: "Auto-Learned" },
          { key: "disabled", label: "Trimmed / Off" },
        ] as const).map((item) => (
          <button
            key={item.key}
            type="button"
            onClick={() => setFilter(item.key)}
            className={`rounded-full border px-2.5 py-1 text-[11px] font-semibold cursor-pointer transition-colors ${
              filter === item.key
                ? "border-[var(--rl-black)] bg-[var(--rl-black)] text-white"
                : "border-[var(--rl-border)] bg-white text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)]"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>

      <div className="space-y-2">
        {filtered.length === 0 && (
          <Card className="p-4 text-[12px] text-[var(--rl-text-muted)]">
            No learned rules match this filter yet. Fix or Keep rows in any comparison, or teach the AI above.
          </Card>
        )}
        {filtered.map((pt) => {
          const ev = pt.sample_evidence || {};
          const isAuto = Boolean(ev.auto_learned);
          const hitCount = Number(ev.hit_count || 0);
          const history = Array.isArray(ev.revision_history) ? (ev.revision_history as RevisionEntry[]) : [];
          const reply = coachReplies[pt.id] || (typeof ev.last_coach_reply === "string" ? ev.last_coach_reply : "");
          const isOpenCoach = coachingId === pt.id;
          const isHistOpen = Boolean(expandedHistory[pt.id]);
          const aiBefore = typeof ev.ai_before === "string" ? ev.ai_before : null;
          const humanAfter = typeof ev.human_after === "string" ? ev.human_after : null;
          const leftRaw = typeof ev.left_raw === "string" ? ev.left_raw : null;
          const rightRaw = typeof ev.right_raw === "string" ? ev.right_raw : null;

          return (
            <Card key={pt.id} className="p-3 space-y-2">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-[12.5px] font-bold text-[var(--rl-text-strong)]">{pt.title}</span>
                    {isAuto && <Badge variant="info">Auto-Learned</Badge>}
                    {hitCount > 0 && <span className="font-mono text-[10px] text-[var(--rl-text-muted)]">Used {hitCount}x</span>}
                  </div>
                  <div className="text-[10.5px] text-[var(--rl-text-muted)]">{pt.insurer_name} · {pt.class_name} · {PATTERN_TYPE_LABELS[pt.pattern_type] || "Saved Rule"}</div>
                </div>
                <div className="flex items-center gap-1 shrink-0">
                  <Badge variant={pt.status === "approved" ? "success" : pt.status === "rejected" ? "danger" : "default"}>
                    {pt.status === "approved" ? "Active" : pt.status === "rejected" ? "Off" : "Pending"}
                  </Badge>
                  {pt.status !== "approved" && (
                    <button type="button" disabled={props.busy} onClick={() => void props.onSetPatternStatus(pt.id, "approved")} title="Turn rule ON" aria-label={`Enable ${pt.title}`} className="p-1 text-emerald-700 hover:bg-[var(--rl-success-light)] rounded cursor-pointer"><Check size={12} weight="bold" /></button>
                  )}
                  {pt.status !== "rejected" && (
                    <button type="button" disabled={props.busy} onClick={() => void props.onSetPatternStatus(pt.id, "rejected")} title="Turn rule OFF (trim)" aria-label={`Disable ${pt.title}`} className="p-1 text-amber-700 hover:bg-[#fffbeb] rounded cursor-pointer"><X size={12} weight="bold" /></button>
                  )}
                  <button type="button" disabled={props.busy} onClick={() => void props.onDeletePattern(pt.id)} aria-label={`Delete pattern ${pt.title}`} className="p-1 text-[var(--rl-text-muted)] hover:text-[var(--rl-red)] cursor-pointer"><Trash size={12} /></button>
                </div>
              </div>

              {(humanAfter || (leftRaw && rightRaw)) && (
                <div className="rounded bg-[#f8f9fa] border border-[var(--rl-border)] px-2.5 py-1.5 font-mono text-[10.5px] text-[var(--rl-text-strong)]">
                  {humanAfter ? (
                    <>AI read: <span className="text-[#b91c1c]">{aiBefore || "(empty)"}</span> → Fixed to: <span className="text-[#15803d] font-semibold">{humanAfter}</span></>
                  ) : (
                    <>Same meaning: <span className="font-semibold">&quot;{leftRaw}&quot;</span> = <span className="font-semibold">&quot;{rightRaw}&quot;</span></>
                  )}
                </div>
              )}

              <p className="text-[11.5px] text-[var(--rl-text)] leading-relaxed">{pt.instruction}</p>

              {reply && !isOpenCoach && (
                <div className="text-[11px] text-[#166534] bg-[#ecfdf5] border border-[#a7f3d0] rounded px-2 py-1">
                  AI Coach: {reply}
                </div>
              )}

              <div className="flex flex-wrap items-center gap-3 pt-0.5">
                <button
                  type="button"
                  onClick={() => {
                    if (isOpenCoach) {
                      setCoachingId(null);
                    } else {
                      setCoachingId(pt.id);
                      setCoachDraft("");
                    }
                  }}
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-[var(--rl-text-strong)] hover:text-[var(--rl-red)] cursor-pointer"
                >
                  <ChatCircleText size={13} weight="bold" />
                  {isOpenCoach ? "Close Coach" : "Explain / Fix Rule"}
                </button>
                {history.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setExpandedHistory((prev) => ({ ...prev, [pt.id]: !isHistOpen }))}
                    className="inline-flex items-center gap-1 text-[11px] text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer"
                  >
                    {isHistOpen ? <CaretDown size={11} weight="bold" /> : <CaretRight size={11} weight="bold" />}
                    Revision history ({history.length})
                  </button>
                )}
              </div>

              {isOpenCoach && (
                <div className="rounded border border-[var(--rl-border)] bg-[#fafafa] p-2.5 space-y-2">
                  <textarea
                    rows={2}
                    value={coachDraft}
                    onChange={(e) => setCoachDraft(e.target.value)}
                    placeholder='Tell the AI in plain English what is wrong (e.g. "This rule is wrong, stop using it" or "Only apply this for page 2, not the invoice").'
                    className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-2 text-[12px]"
                  />
                  <div className="flex items-center justify-end gap-1.5">
                    <Button size="sm" variant="secondary" disabled={props.busy} onClick={() => setCoachingId(null)}>Cancel</Button>
                    <Button size="sm" variant="primary" loading={props.busy} disabled={!coachDraft.trim()} onClick={() => void submitCoachExisting(pt.id)}>
                      Fix Rule
                    </Button>
                  </div>
                </div>
              )}

              {isHistOpen && history.length > 0 && (
                <div className="space-y-1 border-t border-[var(--rl-border)] pt-2">
                  {history.map((h, i) => (
                    <div key={`${pt.id}-h-${i}`} className="text-[10.5px] text-[var(--rl-text-muted)] leading-snug">
                      <span className="font-semibold text-[var(--rl-text-strong)]">{h.revised_by || "Admin"}:</span>{" "}
                      {h.feedback ? `"${h.feedback}"` : h.instruction}
                    </div>
                  ))}
                </div>
              )}
            </Card>
          );
        })}
      </div>
    </div>
  );
}
