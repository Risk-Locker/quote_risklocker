"use client";

import { useState } from "react";
import { Plus, Trash } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { LearnedRulesPanel } from "./LearnedRulesPanel";
import type {
  StudioInsuranceClass,
  StudioInsurerProfile,
  StudioLearnedPattern,
  StudioPatternStatus,
} from "./types";

interface InsurerProfilesTabProps {
  classes: StudioInsuranceClass[];
  profiles: StudioInsurerProfile[];
  patterns: StudioLearnedPattern[];
  busy: boolean;
  onSaveProfile: (payload: {
    name: string;
    aliases: string[];
    producer_hints: string[];
    layout_notes: string;
  }) => Promise<void>;
  onDeleteProfile: (id: string) => Promise<void>;
  onCoachNewPattern: (payload: {
    feedback: string;
    insurer_profile_id: string | null;
    class_id: string | null;
  }) => Promise<string | null>;
  onCoachExistingPattern: (patternId: string, feedback: string) => Promise<string | null>;
  onSetPatternStatus: (id: string, status: StudioPatternStatus) => Promise<void>;
  onDeletePattern: (id: string) => Promise<void>;
}

export function InsurerProfilesTab(props: InsurerProfilesTabProps) {
  const [insName, setInsName] = useState("");
  const [insAliases, setInsAliases] = useState("");
  const [insProducers, setInsProducers] = useState("");
  const [insNotes, setInsNotes] = useState("");

  async function submitProfile() {
    if (!insName.trim()) return;
    await props.onSaveProfile({
      name: insName.trim(),
      aliases: insAliases.split(",").map((s) => s.trim()).filter(Boolean),
      producer_hints: insProducers.split(",").map((s) => s.trim()).filter(Boolean),
      layout_notes: insNotes.trim(),
    });
    setInsName("");
    setInsAliases("");
    setInsProducers("");
    setInsNotes("");
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <div className="space-y-3">
        <Card className="p-4 space-y-2.5">
          <div className="text-[13.5px] font-bold text-[var(--rl-text-strong)]">Add / Update Insurer</div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <Input value={insName} onChange={(e) => setInsName(e.target.value)} placeholder="Insurer name" className="h-8 text-[12px]" />
            <Input value={insAliases} onChange={(e) => setInsAliases(e.target.value)} placeholder="Other names for this insurer (comma-separated)" className="h-8 text-[12px]" />
          </div>
          <Input value={insProducers} onChange={(e) => setInsProducers(e.target.value)} placeholder="Document style hints (optional — helps spot layout automatically)" className="h-8 text-[12px]" />
          <textarea
            rows={2}
            value={insNotes}
            onChange={(e) => setInsNotes(e.target.value)}
            placeholder="Helpful reading notes (e.g. where invoices sit, special checkbox tables)…"
            className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] p-2 text-[12px]"
          />
          <Button size="sm" variant="primary" loading={props.busy} disabled={!insName.trim()} icon={<Plus size={12} weight="bold" />} onClick={() => void submitProfile()}>
            Save Insurer
          </Button>
        </Card>

        <div className="space-y-2">
          {props.profiles.map((p) => (
            <Card key={p.id} className="p-3 space-y-1">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <span className="text-[13px] font-bold text-[var(--rl-text-strong)]">{p.name}</span>
                  {p.aliases.length > 0 && (
                    <span className="ml-2 text-[10.5px] text-[var(--rl-text-muted)]">Also: {p.aliases.join(", ")}</span>
                  )}
                </div>
                <button type="button" disabled={props.busy} onClick={() => void props.onDeleteProfile(p.id)} aria-label={`Delete profile ${p.name}`} className="p-1 text-[var(--rl-text-muted)] hover:text-[var(--rl-red)] cursor-pointer"><Trash size={12} /></button>
              </div>
              {p.layout_notes && <p className="text-[11.5px] text-[var(--rl-text-muted)] leading-relaxed">{p.layout_notes}</p>}
              <div className="flex flex-wrap gap-1 pt-0.5">
                {p.producer_hints.map((ph) => <Badge key={ph} variant="default">{ph}</Badge>)}
              </div>
            </Card>
          ))}
        </div>
      </div>

      <LearnedRulesPanel
        classes={props.classes}
        profiles={props.profiles}
        patterns={props.patterns}
        busy={props.busy}
        onCoachNew={props.onCoachNewPattern}
        onCoachExisting={props.onCoachExistingPattern}
        onSetPatternStatus={props.onSetPatternStatus}
        onDeletePattern={props.onDeletePattern}
      />
    </div>
  );
}
