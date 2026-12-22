"use client";

import { useState } from "react";
import { Plus } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import type { StudioInsuranceClass } from "./types";

interface ClassListSidebarProps {
  classes: StudioInsuranceClass[];
  selectedClassId: string | null;
  busy: boolean;
  onSelectClass: (id: string) => void;
  onCreateClass: (payload: { name: string; category_group: string; description: string }) => Promise<void>;
}

export function ClassListSidebar({
  classes,
  selectedClassId,
  busy,
  onSelectClass,
  onCreateClass,
}: ClassListSidebarProps) {
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const [category, setCategory] = useState("commercial");
  const [description, setDescription] = useState("");

  async function submitCreate() {
    const clean = name.trim();
    if (!clean) return;
    await onCreateClass({ name: clean, category_group: category, description: description.trim() });
    setName("");
    setDescription("");
    setAdding(false);
  }

  return (
    <Card className="p-3 space-y-2.5 h-fit lg:sticky lg:top-4 lg:max-h-[calc(100dvh-96px)] lg:overflow-y-auto overscroll-contain">
      <div className="flex items-center justify-between px-1">
        <span className="text-[11px] font-bold uppercase tracking-[0.06em] text-[var(--rl-text-muted)]">
          Insurance Types ({classes.length})
        </span>
        <Button
          size="sm"
          variant="ghost"
          icon={<Plus size={12} weight="bold" />}
          onClick={() => setAdding((v) => !v)}
        >
          New
        </Button>
      </div>

      {adding && (
        <div className="rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-[#f8f9fa] p-2.5 space-y-2">
          <Input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Marine Cargo"
            className="h-8 text-[12px]"
          />
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="w-full h-8 rounded-[var(--rl-radius-sm)] border border-[var(--rl-border)] bg-white px-2 text-[12px]"
          >
            <option value="property">Property</option>
            <option value="engineering">Engineering</option>
            <option value="liability">Liability</option>
            <option value="crime">Crime & Fidelity</option>
            <option value="marine">Marine & Transit</option>
            <option value="people">People & Health</option>
            <option value="commercial">Commercial Other</option>
          </select>
          <Input
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Short description (optional)"
            className="h-8 text-[12px]"
          />
          <div className="flex items-center justify-end gap-1.5">
            <Button size="sm" variant="ghost" onClick={() => setAdding(false)}>Cancel</Button>
            <Button size="sm" variant="primary" loading={busy} disabled={!name.trim()} onClick={() => void submitCreate()}>
              Create Class
            </Button>
          </div>
        </div>
      )}

      <div className="space-y-1">
        {classes.map((cls) => {
          const active = cls.id === selectedClassId;
          const rowCount = cls.sections.reduce((acc, s) => acc + s.rows.filter((r) => r.is_active).length, 0);
          return (
            <button
              key={cls.id}
              type="button"
              onClick={() => onSelectClass(cls.id)}
              className={`w-full rounded-[var(--rl-radius-sm)] px-2.5 py-2 text-left transition-colors cursor-pointer ${
                active
                  ? "bg-[var(--rl-black)] text-white"
                  : "hover:bg-[#f4f5f7] text-[var(--rl-text-strong)]"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className={`text-[12.5px] font-semibold truncate ${!cls.is_active ? "line-through opacity-60" : ""}`}>
                  {cls.name}
                </span>
                <span
                  className={`font-mono text-[10px] tabular-nums shrink-0 ${
                    active ? "text-white/75" : "text-[var(--rl-text-muted)]"
                  }`}
                >
                  {rowCount} {rowCount === 1 ? "field" : "fields"}
                </span>
              </div>
              <div className={`text-[10.5px] truncate mt-0.5 ${active ? "text-white/70" : "text-[var(--rl-text-muted)]"}`}>
                {cls.sections.length} section{cls.sections.length === 1 ? "" : "s"} · {cls.category_group}
              </div>
            </button>
          );
        })}
      </div>
    </Card>
  );
}
