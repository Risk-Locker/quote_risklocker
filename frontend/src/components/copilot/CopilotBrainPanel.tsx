"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  ArrowsClockwise,
  Brain,
  CaretDown,
  CaretRight,
  Lightning,
  Plus,
  Trash,
  WarningCircle,
} from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { apiErrorMessage } from "@/lib/errors";
import { formatMalaysiaDateTime } from "@/lib/date-format";
import type { CopilotMemoryItem, CopilotSkillItem } from "./types";

export type LegacyMemoryData = {
  total_memories: number;
  summary_by_field: Array<{ field: string; count: number }>;
  items: Array<{
    id: string;
    field_name: string;
    original_value: string;
    corrected_value: string;
    insurance_company: string;
    created_at: string | null;
  }>;
};

export function CopilotBrainPanel({
  canManageGlobal,
  legacyMemory,
  legacyLoading,
  onReloadLegacy,
}: {
  canManageGlobal: boolean;
  legacyMemory: LegacyMemoryData | null;
  legacyLoading: boolean;
  onReloadLegacy: () => void;
}) {
  const [memories, setMemories] = useState<CopilotMemoryItem[]>([]);
  const [skills, setSkills] = useState<CopilotSkillItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [showLegacy, setShowLegacy] = useState(false);

  // New Memory Form
  const [memTitle, setMemTitle] = useState("");
  const [memContent, setMemContent] = useState("");
  const [memCategory, setMemCategory] = useState("general");
  const [memScope, setMemScope] = useState<"user" | "global">("user");
  const [savingMem, setSavingMem] = useState(false);

  // New Skill Form
  const [skillName, setSkillName] = useState("");
  const [skillDesc, setSkillDesc] = useState("");
  const [skillHints, setSkillHints] = useState("");
  const [skillInst, setSkillInst] = useState("");
  const [skillScope, setSkillScope] = useState<"user" | "global">("user");
  const [savingSkill, setSavingSkill] = useState(false);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [mRes, sRes] = await Promise.all([
        api<{ items: CopilotMemoryItem[] }>("/copilot/memories"),
        api<{ items: CopilotSkillItem[] }>("/copilot/skills"),
      ]);
      setMemories(mRes.items || []);
      setSkills(sRes.items || []);
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleSaveMemory(e: React.FormEvent) {
    e.preventDefault();
    if (!memTitle.trim() || !memContent.trim()) return;
    setSavingMem(true);
    setError(null);
    try {
      await api("/copilot/memories", {
        method: "POST",
        body: JSON.stringify({
          title: memTitle.trim(),
          content: memContent.trim(),
          category: memCategory.trim() || "general",
          scope: canManageGlobal ? memScope : "user",
          tags: [],
        }),
      });
      setMemTitle("");
      setMemContent("");
      await loadAll();
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setSavingMem(false);
    }
  }

  async function handleDeleteMemory(id: string) {
    setError(null);
    try {
      await api(`/copilot/memories/${id}`, { method: "DELETE" });
      setMemories((prev) => prev.filter((m) => m.id !== id));
    } catch (err) {
      setError(apiErrorMessage(err));
    }
  }

  async function handleSaveSkill(e: React.FormEvent) {
    e.preventDefault();
    if (!skillName.trim() || !skillInst.trim()) return;
    setSavingSkill(true);
    setError(null);
    try {
      const hints = skillHints
        .split(",")
        .map((h) => h.trim())
        .filter(Boolean);
      await api("/copilot/skills", {
        method: "POST",
        body: JSON.stringify({
          name: skillName.trim(),
          description: skillDesc.trim(),
          instructions_markdown: skillInst.trim(),
          trigger_hints: hints,
          scope: canManageGlobal ? skillScope : "user",
        }),
      });
      setSkillName("");
      setSkillDesc("");
      setSkillHints("");
      setSkillInst("");
      await loadAll();
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setSavingSkill(false);
    }
  }

  async function handleDeleteSkill(id: string) {
    setError(null);
    try {
      await api(`/copilot/skills/${id}`, { method: "DELETE" });
      setSkills((prev) => prev.filter((s) => s.id !== id));
    } catch (err) {
      setError(apiErrorMessage(err));
    }
  }

  const q = search.trim().toLowerCase();
  const filteredMemories = memories.filter(
    (m) =>
      !q ||
      m.title.toLowerCase().includes(q) ||
      m.content.toLowerCase().includes(q) ||
      m.category.toLowerCase().includes(q)
  );
  const filteredSkills = skills.filter(
    (s) =>
      !q ||
      s.name.toLowerCase().includes(q) ||
      s.slug.toLowerCase().includes(q) ||
      s.description.toLowerCase().includes(q) ||
      s.instructions_markdown.toLowerCase().includes(q)
  );

  return (
    <div className="grid gap-5">
      {error && (
        <div role="alert" className="flex items-center gap-2 rounded-[var(--rl-radius-sm)] border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-700">
          <WarningCircle size={15} weight="fill" className="shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Summary & Search Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-white p-4 shadow-xs">
        <div className="flex items-center gap-3">
          <span className="grid size-9 place-items-center rounded-[var(--rl-radius-sm)] bg-[var(--rl-black)] text-white">
            <Brain size={18} weight="fill" />
          </span>
          <div>
            <div className="text-sm font-bold text-[var(--rl-text-strong)]">
              Live Copilot Brain ({memories.length} Memories · {skills.length} Skills)
            </div>
            <p className="text-xs text-[var(--rl-text-muted)]">
              Automatically loaded into every Copilot thread across the platform (also manageable directly via chat).
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter memories & skills..."
            className="text-xs w-56"
          />
          <Button variant="secondary" size="sm" onClick={loadAll} disabled={loading} className="text-xs gap-1">
            <ArrowsClockwise size={13} className={loading ? "animate-spin" : ""} />
            Refresh
          </Button>
        </div>
      </div>

      {/* Memories + Skills Two-Column Grid */}
      <div className="grid gap-5 lg:grid-cols-2">
        {/* Persistent Memories */}
        <Card className="p-4 border border-[var(--rl-border)] bg-white shadow-xs flex flex-col gap-4">
          <div className="flex items-center justify-between border-b border-[var(--rl-border)] pb-2">
            <div className="text-sm font-bold text-[var(--rl-text-strong)]">Persistent Memories</div>
            <Badge variant="default" className="text-[10px]">{filteredMemories.length}</Badge>
          </div>

          <form onSubmit={handleSaveMemory} className="grid gap-2 rounded-[var(--rl-radius-sm)] bg-neutral-50 border border-[var(--rl-border)] p-3">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <Input
                value={memTitle}
                onChange={(e) => setMemTitle(e.target.value)}
                placeholder="Memory title (e.g. CV Rule)"
                className="text-xs sm:col-span-2"
              />
              <Input
                value={memCategory}
                onChange={(e) => setMemCategory(e.target.value)}
                placeholder="Category"
                className="text-xs"
              />
            </div>
            <textarea
              value={memContent}
              onChange={(e) => setMemContent(e.target.value)}
              rows={2}
              placeholder="Fact, rule, or context Copilot should always remember..."
              className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-2 text-xs text-[var(--rl-text-strong)] focus:outline-none focus:border-[var(--rl-black)]"
            />
            <div className="flex items-center justify-between gap-2">
              {canManageGlobal ? (
                <select
                  value={memScope}
                  onChange={(e) => setMemScope(e.target.value as "user" | "global")}
                  className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 py-1 text-xs"
                >
                  <option value="user">Personal (Only Me)</option>
                  <option value="global">Global (All Staff)</option>
                </select>
              ) : (
                <span className="text-[11px] text-[var(--rl-text-muted)]">Scope: Personal</span>
              )}
              <Button type="submit" size="sm" loading={savingMem} disabled={!memTitle.trim() || !memContent.trim()} icon={<Plus size={12} weight="bold" />} className="h-7 text-xs">
                Save Memory
              </Button>
            </div>
          </form>

          <div className="flex flex-col gap-2 max-h-[380px] overflow-y-auto">
            {filteredMemories.length === 0 ? (
              <p className="text-xs text-[var(--rl-text-muted)] py-4 text-center">
                No persistent memories saved yet. Ask Copilot to remember something or add one above.
              </p>
            ) : (
              filteredMemories.map((m) => (
                <div key={m.id} className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] p-3 flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-xs font-bold text-[var(--rl-text-strong)]">{m.title}</span>
                      <Badge variant={m.scope === "global" ? "success" : "default"} className="text-[10px]">
                        {m.scope}
                      </Badge>
                      <span className="text-[10px] font-mono text-[var(--rl-text-muted)]">{m.category}</span>
                    </div>
                    <p className="text-xs text-[var(--rl-text)] mt-1 whitespace-pre-wrap">{m.content}</p>
                  </div>
                  {(m.scope !== "global" || canManageGlobal) && (
                    <button
                      type="button"
                      onClick={() => handleDeleteMemory(m.id)}
                      className="p-1 text-neutral-400 hover:text-rose-600 cursor-pointer shrink-0"
                      title="Delete memory"
                    >
                      <Trash size={14} />
                    </button>
                  )}
                </div>
              ))
            )}
          </div>
        </Card>

        {/* Learned Skills */}
        <Card className="p-4 border border-[var(--rl-border)] bg-white shadow-xs flex flex-col gap-4">
          <div className="flex items-center justify-between border-b border-[var(--rl-border)] pb-2">
            <div className="text-sm font-bold text-[var(--rl-text-strong)] flex items-center gap-1.5">
              <Lightning size={15} weight="fill" className="text-amber-500" />
              <span>Reusable Copilot Skills</span>
            </div>
            <Badge variant="default" className="text-[10px]">{filteredSkills.length}</Badge>
          </div>

          <form onSubmit={handleSaveSkill} className="grid gap-2 rounded-[var(--rl-radius-sm)] bg-neutral-50 border border-[var(--rl-border)] p-3">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <Input
                value={skillName}
                onChange={(e) => setSkillName(e.target.value)}
                placeholder="Skill name (e.g. BRN Audit)"
                className="text-xs"
              />
              <Input
                value={skillHints}
                onChange={(e) => setSkillHints(e.target.value)}
                placeholder="Trigger keywords (comma-separated)"
                className="text-xs"
              />
            </div>
            <Input
              value={skillDesc}
              onChange={(e) => setSkillDesc(e.target.value)}
              placeholder="Short 1-line description of when to activate"
              className="text-xs"
            />
            <textarea
              value={skillInst}
              onChange={(e) => setSkillInst(e.target.value)}
              rows={3}
              placeholder="Step-by-step skill instructions (markdown)..."
              className="w-full rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white p-2 text-xs font-mono text-[var(--rl-text-strong)] focus:outline-none focus:border-[var(--rl-black)]"
            />
            <div className="flex items-center justify-between gap-2">
              {canManageGlobal ? (
                <select
                  value={skillScope}
                  onChange={(e) => setSkillScope(e.target.value as "user" | "global")}
                  className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 py-1 text-xs"
                >
                  <option value="user">Personal (Only Me)</option>
                  <option value="global">Global (All Staff)</option>
                </select>
              ) : (
                <span className="text-[11px] text-[var(--rl-text-muted)]">Scope: Personal</span>
              )}
              <Button type="submit" size="sm" loading={savingSkill} disabled={!skillName.trim() || !skillInst.trim()} icon={<Plus size={12} weight="bold" />} className="h-7 text-xs">
                Save Skill
              </Button>
            </div>
          </form>

          <div className="flex flex-col gap-2 max-h-[380px] overflow-y-auto">
            {filteredSkills.length === 0 ? (
              <p className="text-xs text-[var(--rl-text-muted)] py-4 text-center">
                No Copilot skills created yet. Ask Copilot to learn/create a skill or add one above.
              </p>
            ) : (
              filteredSkills.map((s) => (
                <div key={s.id} className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] p-3 flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-xs font-bold text-[var(--rl-text-strong)]">{s.name}</span>
                      <code className="text-[10px] rounded bg-neutral-100 px-1.5 py-0.5">{s.slug}</code>
                      <Badge variant={s.scope === "global" ? "success" : "default"} className="text-[10px]">
                        {s.scope}
                      </Badge>
                    </div>
                    {s.description && <p className="text-[11px] text-[var(--rl-text-muted)] mt-0.5">{s.description}</p>}
                    <pre className="mt-1.5 rounded bg-neutral-50 border border-neutral-200 p-2 font-mono text-[10px] text-[var(--rl-text)] whitespace-pre-wrap max-h-24 overflow-y-auto">
                      {s.instructions_markdown}
                    </pre>
                  </div>
                  {(s.scope !== "global" || canManageGlobal) && (
                    <button
                      type="button"
                      onClick={() => handleDeleteSkill(s.id)}
                      className="p-1 text-neutral-400 hover:text-rose-600 cursor-pointer shrink-0"
                      title="Delete skill"
                    >
                      <Trash size={14} />
                    </button>
                  )}
                </div>
              ))
            )}
          </div>
        </Card>
      </div>

      {/* Honest Collapsible Archived Legacy Extraction Log */}
      <Card className="p-3 border border-[var(--rl-border)] bg-neutral-50/60 shadow-xs">
        <button
          type="button"
          onClick={() => setShowLegacy((v) => !v)}
          className="w-full flex items-center justify-between text-xs font-semibold text-[var(--rl-text-muted)] hover:text-[var(--rl-text-strong)] cursor-pointer"
        >
          <span className="flex items-center gap-1.5">
            {showLegacy ? <CaretDown size={13} /> : <CaretRight size={13} />}
            Archived Legacy Extraction Correction Log ({legacyMemory?.total_memories ?? 0} historical rows — inactive / not injected into prompts)
          </span>
          <span className="text-[10px] font-mono">Read-only archive</span>
        </button>
        {showLegacy && (
          <div className="mt-3 flex flex-col gap-2">
            <div className="flex justify-end">
              <Button variant="secondary" size="sm" onClick={onReloadLegacy} disabled={legacyLoading} className="h-7 text-xs">
                Reload Archive
              </Button>
            </div>
            <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white overflow-x-auto max-h-64">
              <table className="w-full text-left text-xs min-w-[600px]">
                <thead className="bg-gray-50 border-b border-[var(--rl-border)] text-[var(--rl-text-muted)] uppercase text-[10px]">
                  <tr>
                    <th className="p-2.5">Field</th>
                    <th className="p-2.5">Original</th>
                    <th className="p-2.5">Corrected</th>
                    <th className="p-2.5">Insurer</th>
                    <th className="p-2.5">Date</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--rl-border)]">
                  {(legacyMemory?.items || []).slice(0, 50).map((item) => (
                    <tr key={item.id}>
                      <td className="p-2.5 font-mono text-[11px]">{item.field_name}</td>
                      <td className="p-2.5 text-rose-600 line-through">{item.original_value}</td>
                      <td className="p-2.5 text-emerald-700 font-semibold">{item.corrected_value}</td>
                      <td className="p-2.5 text-[var(--rl-text-muted)]">{item.insurance_company}</td>
                      <td className="p-2.5 text-[var(--rl-text-muted)] font-mono text-[11px]">
                        {item.created_at ? formatMalaysiaDateTime(item.created_at) : "—"}
                      </td>
                    </tr>
                  ))}
                  {(!legacyMemory?.items || legacyMemory.items.length === 0) && (
                    <tr>
                      <td colSpan={5} className="p-4 text-center text-xs text-[var(--rl-text-muted)]">
                        No archived correction records.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}
