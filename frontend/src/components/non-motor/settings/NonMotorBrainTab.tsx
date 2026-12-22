"use client";

import { useState } from "react";
import { Trash } from "@phosphor-icons/react";
import { useNonMotorCopilot } from "@/components/non-motor/copilot/NonMotorCopilotProvider";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";

export function NonMotorBrainTab() {
  const { toast } = useToast();
  const { memories, skills, saveMemory, deleteMemory, saveSkill, deleteSkill } = useNonMotorCopilot();

  const [memTitle, setMemTitle] = useState("");
  const [memContent, setMemContent] = useState("");
  const [skillName, setSkillName] = useState("");
  const [skillDesc, setSkillDesc] = useState("");
  const [skillInstr, setSkillInstr] = useState("");
  const [savingMemory, setSavingMemory] = useState(false);
  const [savingSkill, setSavingSkill] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  async function handleSaveMemory() {
    if (!memTitle.trim() || !memContent.trim()) return;
    setSavingMemory(true);
    try {
      await saveMemory(memTitle.trim(), memContent.trim());
      setMemTitle("");
      setMemContent("");
      toast("Memory saved.", "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to save memory.", "error");
    } finally {
      setSavingMemory(false);
    }
  }

  async function handleDeleteMemory(id: string) {
    setDeletingId(id);
    try {
      await deleteMemory(id);
      toast("Memory deleted.", "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to delete memory.", "error");
    } finally {
      setDeletingId(null);
    }
  }

  async function handleSaveSkill() {
    if (!skillName.trim() || !skillInstr.trim()) return;
    setSavingSkill(true);
    try {
      await saveSkill(skillName.trim(), skillDesc.trim(), skillInstr.trim());
      setSkillName("");
      setSkillDesc("");
      setSkillInstr("");
      toast("Skill saved.", "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to save skill.", "error");
    } finally {
      setSavingSkill(false);
    }
  }

  async function handleDeleteSkill(id: string) {
    setDeletingId(id);
    try {
      await deleteSkill(id);
      toast("Skill deleted.", "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to delete skill.", "error");
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <Card className="p-4 space-y-3">
        <div className="text-[13.5px] font-bold">Saved Notes for AI Copilot ({memories.length})</div>
        <Input value={memTitle} onChange={(e) => setMemTitle(e.target.value)} placeholder="Short title" />
        <textarea
          rows={2}
          value={memContent}
          onChange={(e) => setMemContent(e.target.value)}
          placeholder="Write a standing rule for the Non-Motor AI assistant…"
          className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] p-2 text-[12px]"
        />
        <Button size="sm" variant="primary" loading={savingMemory} disabled={!memTitle.trim() || !memContent.trim()} onClick={() => void handleSaveMemory()}>
          Save Note
        </Button>
        <div className="space-y-2 pt-2">
          {memories.map((m) => (
            <div key={m.id} className="rounded border border-[var(--rl-border)] p-2.5 flex justify-between gap-2 text-[12px]">
              <div>
                <div className="font-bold">{m.title}</div>
                <div className="text-[var(--rl-text-muted)]">{m.content}</div>
              </div>
              <button type="button" disabled={deletingId === m.id} onClick={() => void handleDeleteMemory(m.id)} aria-label={`Delete memory ${m.title}`} className="text-[var(--rl-text-muted)] hover:text-[var(--rl-red)] cursor-pointer disabled:opacity-50">
                <Trash size={13} />
              </button>
            </div>
          ))}
        </div>
      </Card>

      <Card className="p-4 space-y-3">
        <div className="text-[13.5px] font-bold">Non-Motor Copilot Skills ({skills.length})</div>
        <Input value={skillName} onChange={(e) => setSkillName(e.target.value)} placeholder="Skill name" />
        <Input value={skillDesc} onChange={(e) => setSkillDesc(e.target.value)} placeholder="Short description" />
        <textarea
          rows={3}
          value={skillInstr}
          onChange={(e) => setSkillInstr(e.target.value)}
          placeholder="Markdown playbook instructions…"
          className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] p-2 text-[12px]"
        />
        <Button size="sm" variant="primary" loading={savingSkill} disabled={!skillName.trim() || !skillInstr.trim()} onClick={() => void handleSaveSkill()}>
          Save Skill
        </Button>
        <div className="space-y-2 pt-2">
          {skills.map((s) => (
            <div key={s.id} className="rounded border border-[var(--rl-border)] p-2.5 flex justify-between gap-2 text-[12px]">
              <div>
                <div className="font-bold">{s.name}</div>
                <div className="text-[var(--rl-text-muted)]">{s.description}</div>
              </div>
              <button type="button" disabled={deletingId === s.id} onClick={() => void handleDeleteSkill(s.id)} aria-label={`Delete skill ${s.name}`} className="text-[var(--rl-text-muted)] hover:text-[var(--rl-red)] cursor-pointer disabled:opacity-50">
                <Trash size={13} />
              </button>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
