"use client";

import React, { useState } from "react";
import { Trash } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

export interface SharedBrainMemory {
  id: string;
  scope: string;
  category: string;
  title: string;
  content: string;
}

export interface SharedBrainSkill {
  id: string;
  slug: string;
  name: string;
  description: string;
  instructions_markdown: string;
  scope: string;
}

export function CopilotBrainPanel({
  portalLabel = "Non-Motor",
  memories,
  skills,
  onSaveMemory,
  onDeleteMemory,
  onSaveSkill,
  onDeleteSkill,
}: {
  portalLabel?: string;
  memories: SharedBrainMemory[];
  skills: SharedBrainSkill[];
  onSaveMemory: (title: string, content: string) => Promise<void>;
  onDeleteMemory: (id: string) => Promise<void>;
  onSaveSkill?: (name: string, description: string, instructions: string) => Promise<void>;
  onDeleteSkill?: (id: string) => Promise<void>;
}) {
  const [subTab, setSubTab] = useState<"memories" | "skills">("memories");
  const [memTitle, setMemTitle] = useState("");
  const [memContent, setMemContent] = useState("");
  const [skName, setSkName] = useState("");
  const [skDesc, setSkDesc] = useState("");
  const [skInst, setSkInst] = useState("");
  const [busy, setBusy] = useState(false);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  async function runAction(fn: () => Promise<void>) {
    setBusy(true);
    setErrMsg(null);
    try {
      await fn();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Action failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex-1 overflow-y-auto p-4 flex flex-col gap-4">
      <div className="flex items-center justify-between gap-2">
        <div className="inline-flex rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-0.5 text-[11px]">
          <button type="button" onClick={() => setSubTab("memories")} className={`px-2.5 py-1 rounded-[4px] font-semibold cursor-pointer ${subTab === "memories" ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)]"}`}>
            Memories ({memories.length})
          </button>
          <button type="button" onClick={() => setSubTab("skills")} className={`px-2.5 py-1 rounded-[4px] font-semibold cursor-pointer ${subTab === "skills" ? "bg-[var(--rl-black)] text-white" : "text-[var(--rl-text-muted)]"}`}>
            Skills ({skills.length})
          </button>
        </div>
        <span className="text-[11px] text-[var(--rl-text-muted)]">{portalLabel} Persistent Brain</span>
      </div>

      {errMsg && (
        <div role="alert" className="rounded border border-[var(--rl-red)]/40 bg-[var(--rl-red-light)] px-3 py-2 text-[12px] text-[var(--rl-red)]">
          {errMsg}
        </div>
      )}

      {subTab === "memories" ? (
        <>
          <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-3 flex flex-col gap-2">
            <div className="text-[12px] font-bold text-[var(--rl-text-strong)]">Add {portalLabel} Memory</div>
            <input value={memTitle} onChange={(e) => setMemTitle(e.target.value)} placeholder="Rule or preference title (e.g. Always verify FP012B Flood on Johor risks)" className="w-full rounded border border-[var(--rl-border)] bg-white px-2.5 py-1.5 text-[12px]" />
            <textarea rows={2} value={memContent} onChange={(e) => setMemContent(e.target.value)} placeholder="Exact instruction applied across future sessions…" className="w-full rounded border border-[var(--rl-border)] bg-white px-2.5 py-1.5 text-[12px]" />
            <Button size="sm" variant="primary" loading={busy} disabled={!memTitle.trim() || !memContent.trim()} className="w-fit" onClick={() => void runAction(async () => { await onSaveMemory(memTitle.trim(), memContent.trim()); setMemTitle(""); setMemContent(""); })}>
              Save Memory
            </Button>
          </div>
          <div className="flex flex-col gap-2">
            {memories.length === 0 && <div className="text-xs text-[var(--rl-text-muted)]">No saved memories yet.</div>}
            {memories.map((m) => (
              <div key={m.id} className="rounded border border-[var(--rl-border)] p-3 flex items-start justify-between gap-2 text-[12px]">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span className="font-bold text-[var(--rl-text-strong)]">{m.title}</span>
                    <Badge variant="default" className="text-[10px]">{m.scope}</Badge>
                  </div>
                  <p className="text-[var(--rl-text-muted)] mt-0.5 whitespace-pre-wrap">{m.content}</p>
                </div>
                <button type="button" disabled={busy} aria-label="Delete memory" onClick={() => void runAction(() => onDeleteMemory(m.id))} className="p-1 text-[var(--rl-text-muted)] hover:text-[var(--rl-red)] cursor-pointer disabled:opacity-40">
                  <Trash size={13} weight="bold" />
                </button>
              </div>
            ))}
          </div>
        </>
      ) : (
        <>
          {onSaveSkill && (
            <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[var(--rl-bg)]/50 p-3 flex flex-col gap-2">
              <div className="text-[12px] font-bold text-[var(--rl-text-strong)]">Add {portalLabel} Skill</div>
              <input value={skName} onChange={(e) => setSkName(e.target.value)} placeholder="Skill name (e.g. Commercial Fire Peril Audit)" className="w-full rounded border border-[var(--rl-border)] bg-white px-2.5 py-1.5 text-[12px]" />
              <input value={skDesc} onChange={(e) => setSkDesc(e.target.value)} placeholder="Short description of when to apply" className="w-full rounded border border-[var(--rl-border)] bg-white px-2.5 py-1.5 text-[12px]" />
              <textarea rows={3} value={skInst} onChange={(e) => setSkInst(e.target.value)} placeholder="Markdown instructions…" className="w-full rounded border border-[var(--rl-border)] bg-white px-2.5 py-1.5 text-[12px]" />
              <Button size="sm" variant="primary" loading={busy} disabled={!skName.trim() || !skInst.trim()} className="w-fit" onClick={() => void runAction(async () => { await onSaveSkill(skName.trim(), skDesc.trim(), skInst.trim()); setSkName(""); setSkDesc(""); setSkInst(""); })}>
                Save Skill
              </Button>
            </div>
          )}
          <div className="flex flex-col gap-2">
            {skills.length === 0 && <div className="text-xs text-[var(--rl-text-muted)]">No reusable skills yet.</div>}
            {skills.map((s) => (
              <div key={s.id} className="rounded border border-[var(--rl-border)] p-3 flex items-start justify-between gap-2 text-[12px]">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span className="font-bold text-[var(--rl-text-strong)]">{s.name}</span>
                    <span className="font-mono text-[10px] text-[var(--rl-text-muted)]">{s.slug}</span>
                  </div>
                  {s.description && <div className="text-[var(--rl-text-muted)] mt-0.5">{s.description}</div>}
                </div>
                {onDeleteSkill && (
                  <button type="button" disabled={busy} aria-label="Delete skill" onClick={() => void runAction(() => onDeleteSkill(s.id))} className="p-1 text-[var(--rl-text-muted)] hover:text-[var(--rl-red)] cursor-pointer disabled:opacity-40">
                    <Trash size={13} weight="bold" />
                  </button>
                )}
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
