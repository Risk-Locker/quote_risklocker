"use client";

import Link from "next/link";
import type { Route } from "next";
import {
  ArrowRight,
  Buildings,
  CalendarBlank,
  Columns,
  FilePlus,
  HardHat,
  Package,
  UsersThree,
  WarningCircle,
} from "@phosphor-icons/react";
import { AppShell } from "@/components/app-shell";
import { NonMotorBlueprintBanner } from "@/components/non-motor/NonMotorBlueprintBanner";
import {
  BLUEPRINT_CASES,
  RISK_DOMAIN_META,
  type RiskDomainKey,
} from "@/components/non-motor/non-motor-blueprint-data";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

const DOMAIN_ICONS: Record<RiskDomainKey, typeof Buildings> = {
  property: Buildings,
  people: UsersThree,
  projects: HardHat,
  operations: Package,
};

export default function NonMotorOverviewPage() {
  const totalFlags = BLUEPRINT_CASES.reduce((acc, c) => acc + c.flaggedCount, 0);
  const totalYears = BLUEPRINT_CASES.reduce((acc, c) => acc + c.years.length, 0);

  return (
    <AppShell>
      <section className="grid gap-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-[28px] font-bold text-[var(--rl-text-strong)] font-[var(--font-manrope)]">
              Non-Motor Portal Overview
            </h1>
            <p className="text-[14px] text-[var(--rl-text-muted)]">
              Multi-year client policy ledgers, 30+ page schedule reading, and crucial variance comparison across any non-motor risk domain.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link href={"/non-motor/intake" as Route}>
              <Button variant="secondary" icon={<FilePlus size={16} weight="bold" />}>
                Document Intake
              </Button>
            </Link>
            <Link href={"/non-motor/compare" as Route}>
              <Button variant="primary" icon={<Columns size={16} weight="bold" />}>
                Open Comparison Workbench
              </Button>
            </Link>
          </div>
        </div>

        <NonMotorBlueprintBanner />

        {/* Summary KPI Strip */}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Card className="p-4 space-y-1">
            <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              Client Ledgers
            </div>
            <div className="text-[26px] font-bold font-mono text-[var(--rl-text-strong)]">
              {BLUEPRINT_CASES.length}
            </div>
            <div className="text-[12px] text-[var(--rl-text-muted)]">Active sample accounts</div>
          </Card>
          <Card className="p-4 space-y-1">
            <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              Multi-Year Policies
            </div>
            <div className="text-[26px] font-bold font-mono text-[var(--rl-text-strong)]">
              {totalYears}
            </div>
            <div className="text-[12px] text-[var(--rl-text-muted)]">3-year history + current cycle</div>
          </Card>
          <Card className="p-4 space-y-1">
            <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              Flagged Differences
            </div>
            <div className="text-[26px] font-bold font-mono text-[var(--rl-red)]">
              {totalFlags}
            </div>
            <div className="text-[12px] text-[var(--rl-text-muted)]">Excess, warranty &amp; limit alerts</div>
          </Card>
          <Card className="p-4 space-y-1">
            <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              Flexible Risk Domains
            </div>
            <div className="text-[26px] font-bold font-mono text-[var(--rl-text-strong)]">
              4+
            </div>
            <div className="text-[12px] text-[var(--rl-text-muted)]">Buildings, people, projects, operations</div>
          </Card>
        </div>

        {/* Flexible Domain-Agnostic Coverage Buckets */}
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-[13px] font-bold uppercase tracking-wider text-[var(--rl-text-muted)]">
              Flexible Risk Domains (Expandable Structure)
            </h2>
            <Link
              href={"/non-motor/ledger" as Route}
              className="text-[13px] font-semibold text-[var(--rl-text-strong)] hover:underline"
            >
              View all client ledgers →
            </Link>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {(Object.keys(RISK_DOMAIN_META) as RiskDomainKey[]).map((key) => {
              const meta = RISK_DOMAIN_META[key];
              const Icon = DOMAIN_ICONS[key];
              const count = BLUEPRINT_CASES.filter((c) => c.domain === key).length;
              return (
                <Link key={key} href={`/non-motor/ledger?domain=${key}` as Route}>
                  <Card className="p-4 h-full flex flex-col justify-between gap-3 hover:border-[var(--rl-black)] transition-colors cursor-pointer">
                    <div className="space-y-2">
                      <div className="flex items-center justify-between">
                        <div className="grid size-9 place-items-center rounded-[var(--rl-radius-sm)] bg-[var(--rl-bg)] border border-[var(--rl-border)] text-[var(--rl-text-strong)]">
                          <Icon size={18} weight="bold" />
                        </div>
                        <Badge variant="default">{count} Ledger</Badge>
                      </div>
                      <h3 className="text-[15px] font-bold text-[var(--rl-text-strong)]">{meta.label}</h3>
                      <p className="text-[12.5px] text-[var(--rl-text-muted)] leading-snug">{meta.description}</p>
                    </div>
                    <div className="pt-2 border-t border-[var(--rl-border)] text-[11.5px] text-[var(--rl-text-muted)]">
                      {meta.examples}
                    </div>
                  </Card>
                </Link>
              );
            })}
          </div>
        </div>

        {/* Active Accounts Ready for Comparison */}
        <Card className="p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-[16px] font-bold text-[var(--rl-text-strong)]">
                Active Renewal &amp; Multi-Year Comparison Queue
              </h2>
              <p className="text-[12.5px] text-[var(--rl-text-muted)]">
                Open any client account to review its 3-year policy history side-by-side against current insurer quotes.
              </p>
            </div>
            <Link href={"/non-motor/ledger" as Route}>
              <Button variant="secondary" size="sm" icon={<CalendarBlank size={15} weight="bold" />}>
                Full Ledger View
              </Button>
            </Link>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px]">
              <thead>
                <tr>
                  <th className="px-3 py-2 text-left text-[12px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Client Account</th>
                  <th className="px-3 py-2 text-left text-[12px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Risk Domain &amp; Line</th>
                  <th className="px-3 py-2 text-left text-[12px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">History Span</th>
                  <th className="px-3 py-2 text-left text-[12px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Crucial Alerts</th>
                  <th className="px-3 py-2 text-right text-[12px] font-semibold uppercase tracking-wider text-[var(--rl-text-muted)]">Action</th>
                </tr>
              </thead>
              <tbody>
                {BLUEPRINT_CASES.map((item) => (
                  <tr key={item.id} className="border-t border-[var(--rl-border)]">
                    <td className="px-3 py-3">
                      <div className="font-semibold text-[13.5px] text-[var(--rl-text-strong)]">{item.accountName}</div>
                      <div className="font-mono text-[11.5px] text-[var(--rl-text-muted)]">{item.accountCode} · {item.subjectSummary}</div>
                    </td>
                    <td className="px-3 py-3 text-[13px]">
                      <div className="font-medium text-[var(--rl-text-strong)]">{item.domainLabel}</div>
                      <div className="text-[12px] text-[var(--rl-text-muted)]">{item.policyLineLabel}</div>
                    </td>
                    <td className="px-3 py-3 font-mono text-[12.5px] text-[var(--rl-text-strong)]">
                      2023 – 2026 ({item.years.length} terms)
                    </td>
                    <td className="px-3 py-3">
                      <span className="inline-flex items-center gap-1 rounded-[var(--rl-radius-sm)] bg-[var(--rl-red-light)] px-2 py-0.5 text-[12px] font-semibold text-[var(--rl-red)]">
                        <WarningCircle size={13} weight="fill" />
                        {item.flaggedCount} flagged
                      </span>
                    </td>
                    <td className="px-3 py-3 text-right">
                      <Link href={`/non-motor/compare?case=${item.id}` as Route}>
                        <Button variant="secondary" size="sm" icon={<ArrowRight size={14} weight="bold" />}>
                          Compare
                        </Button>
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </section>
    </AppShell>
  );
}
