"use client";

import Link from "next/link";
import type { Route } from "next";

const SHORTCUTS = [
  { href: "/settings/ai-engine", title: "AI Engine & Dedicated Keys", desc: "Manage non_motor_only API keys, RPD/TPM headroom, and model fleet." },
  { href: "/settings/users", title: "Users & Portal Access", desc: "Manage shared staff accounts and per-portal Motor / Non-Motor roles." },
  { href: "/settings/backups", title: "Backups & Staging", desc: "Inspect automated dual-DB (Motor + Non-Motor) OneDrive backups." },
  { href: "/settings/system-checks", title: "System Health Checks", desc: "Verify database, storage bucket, and worker readiness." },
];

export function PlatformShortcutsTab() {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 max-w-3xl">
      {SHORTCUTS.map((item) => (
        <Link
          key={item.href}
          href={item.href as Route}
          className="rounded-[var(--rl-radius)] border border-[var(--rl-border)] bg-[var(--rl-surface)] p-4 hover:border-[var(--rl-black)] transition-colors space-y-1"
        >
          <div className="font-bold text-[14px] text-[var(--rl-text-strong)]">{item.title}</div>
          <p className="text-[12px] text-[var(--rl-text-muted)]">{item.desc}</p>
        </Link>
      ))}
    </div>
  );
}
